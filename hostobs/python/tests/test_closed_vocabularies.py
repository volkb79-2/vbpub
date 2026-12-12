#!/usr/bin/env python3
"""Every copy of a closed vocabulary is compared to its source, and the comparison can go red.

Three lists have a copy that nobody compares, and a copy nobody compares drifts:
``fake_probe.ERROR_CODES`` was missing ``data-gap`` and ``unit-not-running`` while
``test_client_conn.test_every_error_code_raises_server_error`` asserted it held every code; the
kernel's ``FACT_STATES`` had no counterpart on the serving side to be compared with at all; and
WIRE section 10's prose list, the copy ``Code::ALL``'s own doc comment says it follows, was
compared with nothing.
The crates do not depend on one another (``serve`` is ``proto``-only, ``kernel`` is
``model``-only), so no Rust test can see both sides of either Rust list; these read the Rust
sources and ``docs/WIRE.md`` as text and state the one thing each holds equal. For the two
fact-state lists that one thing is the identifiers and their order, never the wire spellings:
those are pinned on the serving side by its own reply-bytes tests. Every comparison asserts its
own anchor first and its count second, so a moved, renamed or shortened list fails here instead
of passing on an empty match.

    python3 -I -m unittest discover -s python/tests -p 'test_closed_vocabularies.py' -v
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
CODES = HOSTOBS / "crates" / "serve" / "src" / "codes.rs"
SERVE_LIMITS = HOSTOBS / "crates" / "serve" / "src" / "resource_limits.rs"
KERNEL_LIMITS = HOSTOBS / "crates" / "kernel" / "src" / "resource_limits.rs"
WIRE = HOSTOBS / "docs" / "WIRE.md"

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_probe import ERROR_CODES  # noqa: E402

#: The `Code::X => "x-y"` arms of `Code::name`: the wire spelling of every code, in the order
#: `Code::ALL` declares (the Rust-side comparison of those two is `crates/client/tests/error_codes.rs`).
NAME_ARM = re.compile(r'Code::(\w+)\s*=>\s*"(\w[\w-]*)"')
#: The declared length of `Code::ALL`, so an arm and the enum's count cannot disagree quietly.
CODE_COUNT = re.compile(r"pub const ALL: \[Code; (\d+)\]")
#: `FactState::X`, the identifier half of a fact-state list.
FACT_STATE = re.compile(r"FactState::(\w+)")
#: The `FactState::X => "x-y"` arms of the serving side's `FactState::name`: one arm per variant
#: that can reach the wire, in the enum's own order.
STATE_ARM = re.compile(r'FactState::(\w+)\s*=>\s*"(\w[\w-]*)"')
#: The declared lengths of the two fact-state lists.
KERNEL_COUNT = re.compile(r"pub const FACT_STATES: \[FactState; (\d+)\]")
SERVE_COUNT = re.compile(r"pub const ALL: \[FactState; (\d+)\]")
#: WIRE section 10's list, delimited by its own heading and by the phrase inside the parenthetical
#: that names the `resource-limits/1` refusals. The phrase is what stays contiguous across the
#: document's line wrapping; the sentence around it is not. Both anchors are asserted, so a
#: rewritten heading or a reworded closing sentence fails here loudly instead of comparing a
#: shorter list.
SECTION_10 = "## 10. Wire error codes"
#: The window ends where the list's own parenthetical begins. **The window must contain the list
#: only**: a backticked token added between the heading and this anchor (a note naming a code, or a
#: sentence moved up) is read as a list element, and the order check then reports a defect where
#: the order is right. The guard below fails loudly, but the fix is to keep the window clean.
SECTION_10_END = "request refusals of"
#: A wire code as section 10 spells it: lower case and hyphens only, so an explanation, a path or
#: a `detail` key added to the sentence is not read as a code.
SECTION_10_CODE = re.compile(r"`([a-z][a-z0-9-]*)`")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def between(text: str, start: str, end: str, path: Path) -> str:
    """`text` after `start` up to the next `end`; a missing anchor is a failure, not an empty match."""
    at = text.find(start)
    if at < 0:
        raise AssertionError(f"{path}: no `{start}`; the list is not where this pin reads it")
    stop = text.find(end, at + len(start))
    if stop < 0:
        raise AssertionError(f"{path}: no `{end}` after `{start}`")
    return text[at + len(start) : stop]


def declared(text: str, pattern: re.Pattern[str], path: Path) -> int:
    match = pattern.search(text)
    if match is None:
        raise AssertionError(f"{path}: no declaration matching `{pattern.pattern}`")
    return int(match.group(1))


def code_names() -> list[str]:
    text = read(CODES)
    body = between(text, "pub const fn name(", "pub fn from_name(", CODES)
    names = [match.group(2) for match in NAME_ARM.finditer(body)]
    if len(names) != declared(text, CODE_COUNT, CODES):
        raise AssertionError(
            f"{CODES}: `Code::name` spells {len(names)} codes, `Code::ALL` declares "
            f"{declared(text, CODE_COUNT, CODES)}"
        )
    return names


def fact_states(path: Path, marker: str, count: re.Pattern[str]) -> list[str]:
    text = read(path)
    body = between(text, marker, "];", path)
    states = FACT_STATE.findall(body)
    if len(states) != declared(text, count, path):
        raise AssertionError(
            f"{path}: the declaration says {declared(text, count, path)} states, `{marker}` "
            f"lists {len(states)}"
        )
    return states


def section_10_codes() -> list[str]:
    text = read(WIRE)
    body = between(text, SECTION_10, SECTION_10_END, WIRE)
    codes = [match.group(1) for match in SECTION_10_CODE.finditer(body)]
    if not codes:
        raise AssertionError(
            f"{WIRE}: no code between `{SECTION_10}` and `{SECTION_10_END}`; the list moved"
        )
    return codes


def served_state_names() -> list[str]:
    """The identifiers of the serving side's `FactState::name` arms, in the order they appear."""
    text = read(SERVE_LIMITS)
    body = between(text, "pub const fn name(", "\n    }", SERVE_LIMITS)
    names = [match.group(1) for match in STATE_ARM.finditer(body)]
    if not names:
        raise AssertionError(f"{SERVE_LIMITS}: `FactState::name` has no arms")
    return names


class ClosedErrorCodes(unittest.TestCase):
    def test_the_python_fixture_is_the_servers_list(self) -> None:
        self.assertEqual(
            list(ERROR_CODES),
            code_names(),
            "fake_probe.ERROR_CODES is not `Code::ALL` in order, so the exhaustive "
            "fixture test proves only the codes both lists happen to share",
        )


class SectionTenOrder(unittest.TestCase):
    def test_the_wire_list_is_the_enum_in_order(self) -> None:
        self.assertEqual(
            section_10_codes(),
            code_names(),
            "WIRE section 10's list is not `Code::ALL` in order, although `Code::ALL`'s own "
            "comment says it follows that list and the client and the fixture both copy its "
            "order: a reader ordering the codes from the document orders them differently from "
            "every code copy in the tree (this document is one of the copies; the comparison "
            "covers the section-10 list only)",
        )


class ClosedFactStates(unittest.TestCase):
    def test_the_kernel_and_the_server_spell_one_vocabulary(self) -> None:
        kernel = fact_states(KERNEL_LIMITS, "pub const FACT_STATES: [FactState;", KERNEL_COUNT)
        self.assertEqual(
            kernel,
            fact_states(SERVE_LIMITS, "pub const ALL: [FactState;", SERVE_COUNT),
            "the kernel's `FACT_STATES` is not the serving side's `FactState` list, so a state "
            "gained on one side is orphaned on the other (identifiers and order only: the wire "
            "spellings are pinned on the serving side by its own reply-bytes tests)",
        )
        self.assertEqual(
            kernel,
            served_state_names(),
            "the serving side's `FactState::name` renders one state more or fewer than the "
            "kernel's `FACT_STATES`: a state added to `FactState` and to `name()` and left out of "
            "`FactState::ALL` compiles (that list's length is a literal), and the reply-byte tests "
            "only see states the enum can reach",
        )


if __name__ == "__main__":
    unittest.main()
