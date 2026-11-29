#!/usr/bin/env python3
"""The adopter documents stay a contract a consumer can follow, and stay able to go red."""

from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
DOCS = HOSTOBS / "docs"
README = HOSTOBS / "README.md"
CONSUMERS = DOCS / "CONSUMERS.md"
DESIGN = DOCS / "DESIGN-GUIDE.md"
CONFIG = HOSTOBS / "deploy" / "hostobsd.toml"

#: Rule 2a, verbatim from the M3 carve (`PLAN-M3-carve` §A3, assay §2.3). One literal, so an
#: editor cannot soften the amendment into something weaker; comparison is on the paragraph
#: with runs of whitespace collapsed, never on the line wrapping.
RULE_2A = (
    "assay and run-gate may import `hostobs_client` for read verbs (`current`, `subscribe`, `events`) behind an "
    "optional resource source whose default is off. The import is lazy and its absence changes no verdict. Spans "
    "are still written as raw lines (rule 2)."
)

#: Rule 2's own sentence, which rule 2a refines rather than replaces.
RULE_2_SENTENCE = "they write that line themselves"

#: Every value a consumer must type, in the documents' own spelling. Presence is the assertion;
#: a token that disappears from all three documents fails here.
VOCABULARY = {
    "annotate kinds": ("begin", "end", "point"),
    "outcomes": ("ok", "fail", "error", "skipped", "cancelled", "timeout", "abandoned"),
    "ctx keys": ("run", "lane", "candidate", "txn", "session"),
    "reserved attrs keys": ("uid", "gid", "pid", "comm", "peer", "issuer"),
    "events args": ("from_real_ns", "to_real_ns", "names", "limit", "cursor"),
    "rule 2a read verbs": ("current", "subscribe", "events"),
}

#: A markdown link target: `[text](target)` and `![alt](target)`.
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]*)\)")
#: An ATX heading, the only heading form these documents use.
HEADING = re.compile(r"^(#{1,6})\s+([^\n]+)$", re.MULTILINE)
#: An absolute URI rather than a path.
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:")

#: Link targets that are legitimately not a file in this checkout. Each entry names its reason;
#: there are none today, and adding one needs a reason a reader can check.
EXTERNAL_ALLOWLIST: tuple[str, ...] = ()


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def collapse(text: str) -> str:
    """One paragraph: runs of whitespace (including the markdown wrapping) become one space."""
    return " ".join(text.split())


def token(pattern: str, text: str) -> bool:
    """A token present on a word boundary, anywhere in the document text."""
    return re.search(rf"\b{re.escape(pattern)}\b", text) is not None


def slug(heading: str) -> str:
    """GitHub's heading anchor: lowercase, punctuation dropped, spaces to hyphens."""
    text = heading.strip().lower()
    kept = "".join(character for character in text if character.isalnum() or character in " -_")
    return re.sub(" +", "-", kept.strip())


def anchors(text: str) -> set[str]:
    return {slug(match.group(2)) for match in HEADING.finditer(text)}


def paragraphs(text: str) -> list[str]:
    """Blank-line separated blocks, each with its internal wrapping collapsed."""
    return [collapse(block) for block in re.split(r"\n\s*\n", text) if block.strip()]


class ConsumerVocabulary(unittest.TestCase):
    """A consumer must be able to find every value it has to type."""

    def test_consumer_vocabulary_is_documented(self):
        corpus = "\n".join(read(path) for path in (README, CONSUMERS, DESIGN))
        missing = [
            f"{group}: {name}"
            for group, names in VOCABULARY.items()
            for name in names
            if not token(name, corpus)
        ]
        self.assertEqual(missing, [], f"undocumented consumer vocabulary: {missing}")


class BoundariesRule(unittest.TestCase):
    """Rule 2a is the amendment assay and run-gate adopt; it may not drift."""

    def test_rule_2a_paragraph_is_verbatim(self):
        text = read(CONSUMERS)
        self.assertIn(RULE_2_SENTENCE, text, "rule 2's own sentence was removed")
        # The drift check is the DOCUMENT side: a paraphrase, a softened amendment or a
        # dropped sentence in CONSUMERS.md must fail here. Comparing the literal to itself
        # would only detect a change in the literal's own formatting, never in the document.
        found = any(collapse(RULE_2A) == paragraph for paragraph in paragraphs(text))
        self.assertTrue(found, "rule 2a's paragraph in CONSUMERS.md is not byte for byte RULE_2A")
        self.assertEqual(collapse(RULE_2A).replace(" ", ""),
                         RULE_2A.replace(" ", "").replace("\n", ""),
                         "RULE_2A literal gained or lost characters (a formatting guard, not a drift check)")


class DocumentLinks(unittest.TestCase):
    """Every link a reader may click resolves inside this checkout."""

    def test_document_anchors_resolve(self):
        problems = []
        for path in (README, CONSUMERS, DESIGN):
            text = read(path)
            local = anchors(text)
            for target in LINK.findall(text):
                if not target or target in EXTERNAL_ALLOWLIST or SCHEME.match(target):
                    continue
                location, _, fragment = target.partition("#")
                if not location:
                    if fragment not in local:
                        problems.append(f"{path.name}: no heading for #{fragment}")
                    continue
                resolved = (path.parent / location).resolve()
                if not resolved.exists():
                    problems.append(f"{path.name}: {target} does not exist")
                if not fragment:
                    continue
                if resolved.suffix != ".md":
                    problems.append(f"{path.name}: {target} asks for an anchor in a non-document")
                elif fragment not in anchors(read(resolved)):
                    problems.append(f"{path.name}: {target}: no heading for #{fragment}")
        self.assertEqual(problems, [], f"unresolved document links: {problems}")


class DeployedConfig(unittest.TestCase):
    """The shipped configuration carries the keys the documents tell a consumer to set."""

    def test_deployed_config_example_still_parses(self):
        data = tomllib.loads(read(CONFIG))
        self.assertIn("limits", data, "deploy/hostobsd.toml lost its [limits] table")
        self.assertIn("store", data, "deploy/hostobsd.toml lost its [store] table")
        for key in ("annotate_rate_per_s", "annotate_burst"):
            self.assertIn(key, data["limits"], f"[limits] lost {key}")
        self.assertIn("events_ring_bytes", data["store"], "[store] lost events_ring_bytes")


if __name__ == "__main__":
    unittest.main()
