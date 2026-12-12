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

import json
import re
import sys
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
CODES = HOSTOBS / "crates" / "serve" / "src" / "codes.rs"
SERVE_LIMITS = HOSTOBS / "crates" / "serve" / "src" / "resource_limits.rs"
KERNEL_LIMITS = HOSTOBS / "crates" / "kernel" / "src" / "resource_limits.rs"
WIRE = HOSTOBS / "docs" / "WIRE.md"
REGISTRY = HOSTOBS / "fixtures" / "registry" / "error-codes.json"
REGISTRY_FILE = "fixtures/registry/error-codes.json"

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
#: WIRE section 10's `detail` paragraph, delimited by its own opening phrase and by the sentence
#: that follows it. Every `` `code` → `{"key" `` pair it names is a per-code fact the registry
#: carries, and its closing clause (`` every other code `{}` ``) is asserted rather than read, so
#: a paragraph that dropped it fails here instead of leaving every other code unexplained.
DETAIL_KEYS = "`detail` keys: "
DETAIL_KEYS_END = "Mapping of local errors: "
DETAIL_KEY = re.compile(r'`([a-z][a-z0-9-]*)`\s*→\s*`\{"([a-z_]+)"')
DETAIL_EMPTY = re.compile(r"every other\s+code `\{\}`")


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


def section_10_details() -> dict[str, list[str]]:
    """The `detail` keys WIRE section 10 gives each code, keyed by the wire code."""
    body = between(read(WIRE), DETAIL_KEYS, DETAIL_KEYS_END, WIRE)
    details: dict[str, list[str]] = {}
    for match in DETAIL_KEY.finditer(body):
        code, key = match.group(1), match.group(2)
        if code in details:
            raise AssertionError(f"{WIRE}: `{code}` is given `detail` keys twice")
        details[code] = [key]
    if not details:
        raise AssertionError(f"{WIRE}: no `code` → `{{key}}` pair after `{DETAIL_KEYS}`")
    if DETAIL_EMPTY.search(body) is None:
        raise AssertionError(f"{WIRE}: the `detail` paragraph has no `every other code` clause")
    return details


def registry_entries() -> list[dict]:
    """The one registry every copy is compared to, with its own shape asserted first."""
    try:
        spec = json.loads(read(REGISTRY))
    except json.JSONDecodeError as error:
        raise AssertionError(f"{REGISTRY}: {error}") from None
    codes = spec.get("codes")
    if not isinstance(codes, list) or not codes:
        raise AssertionError(f"{REGISTRY}: no `codes` list")
    for entry in codes:
        for key in ("variant", "name", "message"):
            if not isinstance(entry.get(key), str) or not entry[key]:
                raise AssertionError(f"{REGISTRY}: an entry has no `{key}` string")
        if not isinstance(entry.get("detail"), list) or not all(
            isinstance(key, str) and key for key in entry["detail"]
        ):
            raise AssertionError(f"{REGISTRY}: an entry has no `detail` key list")
    for field in ("variant", "name"):
        values = [entry[field] for entry in codes]
        if len(set(values)) != len(values):
            raise AssertionError(f"{REGISTRY}: the `{field}` field repeats a value")
    return codes


def registry_names() -> list[str]:
    return [entry["name"] for entry in registry_entries()]


def compare_copy(copy: str, actual: list[str], expected: list[str]) -> None:
    """Fail naming the copy and the code: the counts, the first disagreement with both sides'
    text, and every name one side has and the other lacks. """
    if list(actual) == list(expected):
        return
    parts = [
        f"{copy} is not {REGISTRY_FILE}: the registry lists {len(expected)} codes, "
        f"{copy} lists {len(actual)}"
    ]
    first = next(
        (at for at, (want, got) in enumerate(zip(expected, actual)) if want != got), None
    )
    if first is not None:
        parts.append(
            f"first difference at position {first}: the registry has `{expected[first]}`, "
            f"{copy} has `{actual[first]}`"
        )
    missing = [name for name in expected if name not in actual]
    extra = [name for name in actual if name not in expected]
    parts.append(f"in the registry only: {quoted(missing)}")
    parts.append(f"in {copy} only: {quoted(extra)}")
    raise AssertionError("; ".join(parts))


def quoted(names: list[str]) -> str:
    return ", ".join(f"`{name}`" for name in names) or "(none)"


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

    def test_the_python_fixture_is_the_registrys_list(self) -> None:
        compare_copy("fake_probe.ERROR_CODES", list(ERROR_CODES), registry_names())

    def test_the_registry_is_a_non_empty_list_of_distinct_codes(self) -> None:
        # `registry_entries` asserts the distinctness; the count is the list's own guard against
        # a registry that shrank to one entry and would then agree with anything.
        self.assertGreater(len(registry_entries()), 1, "the registry is the closed list")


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

    def test_the_wire_list_is_the_registry_in_order(self) -> None:
        compare_copy("WIRE section 10", section_10_codes(), registry_names())

    def test_the_detail_keys_are_the_registrys(self) -> None:
        documented = section_10_details()
        entries = registry_entries()
        details = {entry["name"]: entry["detail"] for entry in entries}
        for code, keys in documented.items():
            if code not in details:
                raise AssertionError(
                    f"{WIRE}: the `detail` paragraph gives `{code}` the key(s) {keys}, but "
                    f"{REGISTRY_FILE} has no such code"
                )
            if details[code] != keys:
                raise AssertionError(
                    f"{WIRE} and {REGISTRY_FILE} disagree on `{code}`'s `detail` keys: the "
                    f"paragraph says {keys}, the registry says {details[code]}"
                )
        for code, keys in details.items():
            if keys and code not in documented:
                raise AssertionError(
                    f"{REGISTRY_FILE} gives `{code}` the `detail` key(s) {keys}, but {WIRE}'s "
                    f"`detail` paragraph does not name it"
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
