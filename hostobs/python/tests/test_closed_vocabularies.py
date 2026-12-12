#!/usr/bin/env python3
"""Every copy of a closed vocabulary is compared to its source, and the comparison can go red.

Two closed lists have more than one copy in this corpus, and a copy nobody compares drifts:
``fake_probe.ERROR_CODES`` was missing ``data-gap`` and ``unit-not-running`` while
``test_client_conn.test_every_error_code_raises_server_error`` asserted it held every code, and
the kernel's ``FACT_STATES`` had no counterpart on the serving side to be compared with at all.
The crates do not depend on one another (``serve`` is ``proto``-only, ``kernel`` is
``model``-only), so no Rust test can see both sides of either list; these read the Rust sources
as text and state the one thing each holds equal. Every comparison asserts its own anchor first
and its count second, so a moved, renamed or shortened list fails here instead of passing on an
empty match.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_probe import ERROR_CODES  # noqa: E402

#: The `Code::X => "x-y"` arms of `Code::name`: the wire spelling of every code, in the order
#: `Code::ALL` declares (the Rust-side comparison of those two is `crates/client/tests/error_codes.rs`).
NAME_ARM = re.compile(r'Code::(\w+)\s*=>\s*"(\w[\w-]*)"')
#: The declared length of `Code::ALL`, so an arm and the enum's count cannot disagree quietly.
CODE_COUNT = re.compile(r"pub const ALL: \[Code; (\d+)\]")
#: `FactState::X`, the identifier half of a fact-state list.
FACT_STATE = re.compile(r"FactState::(\w+)")
#: The declared lengths of the two fact-state lists.
KERNEL_COUNT = re.compile(r"pub const FACT_STATES: \[FactState; (\d+)\]")
SERVE_COUNT = re.compile(r"pub const ALL: \[FactState; (\d+)\]")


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


class ClosedErrorCodes(unittest.TestCase):
    def test_the_python_fixture_is_the_servers_list(self) -> None:
        self.assertEqual(
            list(ERROR_CODES),
            code_names(),
            "fake_probe.ERROR_CODES is not `Code::ALL` in order, so the exhaustive "
            "fixture test proves only the codes both lists happen to share",
        )


class ClosedFactStates(unittest.TestCase):
    def test_the_kernel_and_the_server_spell_one_vocabulary(self) -> None:
        self.assertEqual(
            fact_states(KERNEL_LIMITS, "pub const FACT_STATES: [FactState;", KERNEL_COUNT),
            fact_states(SERVE_LIMITS, "pub const ALL: [FactState;", SERVE_COUNT),
            "the kernel's `FACT_STATES` is not the serving side's `FactState` list, so a state "
            "gained on one side is orphaned on the other",
        )


if __name__ == "__main__":
    unittest.main()
