#!/usr/bin/env python3
"""Every copy of the wire error-code list is compared to its one source, and the comparison can go red.

The wire error-code list exists as four copies: ``Code::ALL``'s order and ``Code::name``'s
spellings in ``crates/serve/src/codes.rs``, ``client::ERROR_CODES``, this suite's
``fake_probe.ERROR_CODES`` and WIRE section 10. They used to agree only through pairwise text
pins, and pairwise pins are how the drift survived: §10 was pinned only to the enum, pairwise —
a WIRE-side edit and an enum-side edit could agree while the published contract changed with no
third, independent copy to disagree — and the fixture was pinned to ``Code::name``'s arms,
never to §10. The fixture was missing two codes while a test asserted it held every code.
The one source is ``fixtures/registry/error-codes.json``, and every copy is
compared to it — one test per copy, each naming the copy and the code (the Rust copies are
compared by the Rust tests beside them; this file owns the fixture, section 10 and section 10's
``detail`` paragraph). The one pairwise pin left in this file is ``ClosedFactStates``: the
kernel's ``FACT_STATES``, the serving side's ``FactState::ALL`` and ``FactState::name``'s arms
still compare only to one another, because that vocabulary has no registry (it is HOB-129's, and
predates this package) and is out of scope here.
The crates do not depend on one another (``serve`` is ``proto``-only, ``kernel`` is
``model``-only), so these read the registry, the Rust sources and ``docs/WIRE.md`` as text and
state the one thing each holds equal. For the two fact-state lists that one thing is the
identifiers and their order, never the wire spellings: those are pinned on the serving side by
its own reply-bytes tests. Every comparison asserts its own anchor first and its count second,
so a moved, renamed or shortened list fails here instead of passing on an empty match.

    python3 -I -m unittest discover -s python/tests -p 'test_closed_vocabularies.py' -v
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
SERVE_LIMITS = HOSTOBS / "crates" / "serve" / "src" / "resource_limits.rs"
KERNEL_LIMITS = HOSTOBS / "crates" / "kernel" / "src" / "resource_limits.rs"
WIRE = HOSTOBS / "docs" / "WIRE.md"
REGISTRY = HOSTOBS / "fixtures" / "registry" / "error-codes.json"
RECIPE = HOSTOBS / "docs" / "ADDING-AN-ERROR-CODE.md"
REGISTRY_FILE = "fixtures/registry/error-codes.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_probe import ERROR_CODES  # noqa: E402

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


#: The fields an entry carries, and only these: a field no loader reads would be a claim
#: without a witness.
ENTRY_FIELDS = frozenset(("position", "variant", "name", "message", "detail"))
#: The file's top-level fields, likewise closed.
HEADER_FIELDS = frozenset(("version", "presented_in", "codes"))


def check_entry(entry: object, where: str, source: Path | str = REGISTRY) -> None:
    """One entry's shape: exactly ``ENTRY_FIELDS``, no empty field, and a ``detail`` key list
    whose every key is a non-empty string. The position's value is the entry's place in the
    file and is checked separately."""
    if not isinstance(entry, dict):
        raise AssertionError(f"{source}: {where} is not an object")
    if set(entry) != ENTRY_FIELDS:
        raise AssertionError(
            f"{source}: {where} has the fields {sorted(entry)}, not {sorted(ENTRY_FIELDS)}"
        )
    position = entry["position"]
    if isinstance(position, bool) or not isinstance(position, int):
        raise AssertionError(f"{source}: {where} has no `position` integer")
    for key in ("variant", "name", "message"):
        if not isinstance(entry[key], str) or not entry[key]:
            raise AssertionError(f"{source}: {where} has no `{key}` string")
    detail = entry["detail"]
    if not isinstance(detail, list):
        raise AssertionError(f"{source}: {where} has no `detail` key list")
    for key in detail:
        if not isinstance(key, str):
            raise AssertionError(f"{source}: {where} has a `detail` key that is not a string")
        if not key:
            raise AssertionError(f"{source}: {where} has an empty `detail` key")


def check_position(entry: dict, at: int, source: Path | str = REGISTRY) -> None:
    """The file's order and the number the entry states for itself must agree, so a reorder that
    leaves the numbers behind fails before any copy is compared."""
    if entry["position"] != at:
        raise AssertionError(
            f"{source}: entry {at} states position {entry['position']}, not {at}"
        )


def validate_registry(spec: object, source: Path | str = REGISTRY) -> list[dict]:
    """The registry's structure: the header (`version` 1, `presented_in` naming a section the
    document has, by number and title), the ``codes`` list, every entry's shape and position, and
    no repeated identifier or spelling. A test may hand this a spec and the source its failures
    name."""
    if not isinstance(spec, dict):
        raise AssertionError(f"{source}: not a JSON object")
    if set(spec) != HEADER_FIELDS:
        raise AssertionError(
            f"{source}: the file has the fields {sorted(spec)}, not {sorted(HEADER_FIELDS)}"
        )
    version = spec["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise AssertionError(f"{source}: `version` is {version!r}, not 1")
    presented_in = spec["presented_in"]
    shape = "`presented_in` is not `<path> section <n>: <title>`"
    if not isinstance(presented_in, str):
        raise AssertionError(f"{source}: {shape}")
    path, _, section = presented_in.rpartition(" section ")
    if Path(path).is_absolute():
        raise AssertionError(
            f"{source}: `presented_in` names the absolute path {path}; its path is repo-relative"
        )
    number, _, title = section.partition(": ")
    if not number or not title:
        raise AssertionError(f"{source}: {shape}")
    try:
        text = read(HOSTOBS / path)
    except OSError as error:
        raise AssertionError(f"{source}: `presented_in` names {path}: {error}") from None
    heading = f"## {number}. {title}"
    if not any(line.startswith(heading) for line in text.splitlines()):
        raise AssertionError(
            f"{source}: `presented_in` names section {section}, and {path} has no "
            f"`{heading}` heading"
        )
    codes = spec.get("codes")
    if not isinstance(codes, list) or not codes:
        raise AssertionError(f"{source}: no `codes` list")
    for at, entry in enumerate(codes, start=1):
        check_entry(entry, f"entry {at}", source)
        check_position(entry, at, source)
    for field in ("variant", "name"):
        values = [entry[field] for entry in codes]
        if len(set(values)) != len(values):
            raise AssertionError(f"{source}: the `{field}` field repeats a value")
    return codes


def registry_entries() -> list[dict]:
    """The one registry every copy is compared to, read from the committed file."""
    try:
        spec = json.loads(read(REGISTRY))
    except json.JSONDecodeError as error:
        raise AssertionError(f"{REGISTRY}: {error}") from None
    return validate_registry(spec)


def recipe_example() -> dict:
    """The recipe's one JSON example, parsed from its fenced block: the adopter document may not
    show an entry the loader would reject. It is an append, so its `position` is one past the
    last entry (asserted by the test, which keeps the number honest as the list grows)."""
    text = read(RECIPE)
    opening = "```json\n"
    at = text.find(opening)
    if at < 0:
        raise AssertionError(f"{RECIPE}: no ```json example")
    end = text.find("\n```", at + len(opening))
    if end < 0:
        raise AssertionError(f"{RECIPE}: the example block is not closed")
    try:
        example = json.loads(text[at + len(opening) : end])
    except json.JSONDecodeError as error:
        raise AssertionError(f"{RECIPE}: the example is not JSON: {error}") from None
    if not isinstance(example, dict):
        raise AssertionError(f"{RECIPE}: the example is not an object")
    return example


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
    def test_the_python_fixture_is_the_registrys_list(self) -> None:
        compare_copy("fake_probe.ERROR_CODES", list(ERROR_CODES), registry_names())

    def test_the_registry_is_a_non_empty_list_of_distinct_codes(self) -> None:
        entries = registry_entries()
        self.assertGreater(len(entries), 1, "the registry is the closed list, not one code")
        names = [entry["name"] for entry in entries]
        self.assertEqual(len(set(names)), len(names), f"{REGISTRY_FILE}: a code name repeats")


class RegistryShape(unittest.TestCase):
    """The loader's own refusals, with a spec the test owns: each check witnessed here must be
    able to fail, and its message names the source the test handed it."""

    def test_a_position_that_contradicts_the_file_order_is_rejected(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["codes"][1]["position"] = 1
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: entry 2 states position 1, not 2"
        ):
            validate_registry(spec, "the test's registry")

    def test_an_entry_with_an_extra_field_is_rejected(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["codes"][0]["note"] = "no loader reads this"
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: entry 1 has the fields"
        ):
            validate_registry(spec, "the test's registry")

    def test_a_header_with_an_extra_field_is_rejected(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["note"] = "no loader reads this"
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: the file has the fields"
        ):
            validate_registry(spec, "the test's registry")

    def test_a_version_that_is_not_one_is_rejected(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["version"] = 2
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: `version` is 2, not 1"
        ):
            validate_registry(spec, "the test's registry")

    def test_presented_in_must_name_a_section_the_document_has(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["presented_in"] = "docs/WIRE.md section 99: Wire error codes"
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: `presented_in` names section 99"
        ):
            validate_registry(spec, "the test's registry")

    def test_presented_in_must_name_the_sections_title(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["presented_in"] = "docs/WIRE.md section 10: Wire error code spellings"
        with self.assertRaisesRegex(
            AssertionError,
            "the test's registry: `presented_in` names section 10: Wire error code spellings",
        ):
            validate_registry(spec, "the test's registry")

    def test_presented_in_must_be_repo_relative(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["presented_in"] = "/tmp/WIRE.md section 10: Wire error codes"
        with self.assertRaisesRegex(
            AssertionError,
            "the test's registry: `presented_in` names the absolute path /tmp/WIRE.md",
        ):
            validate_registry(spec, "the test's registry")

    def test_an_empty_detail_key_is_rejected(self) -> None:
        spec = json.loads(read(REGISTRY))
        spec["codes"][9]["detail"] = [""]
        with self.assertRaisesRegex(
            AssertionError, "the test's registry: entry 10 has an empty `detail` key"
        ):
            validate_registry(spec, "the test's registry")


class RecipeExample(unittest.TestCase):
    def test_the_recipe_example_parses_with_the_loader(self) -> None:
        example = recipe_example()
        check_entry(example, "the example", RECIPE)
        self.assertEqual(
            example["position"],
            len(registry_entries()) + 1,
            "the recipe's example is an append, so its `position` is one past the last entry",
        )


class SectionTenOrder(unittest.TestCase):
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
