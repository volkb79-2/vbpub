"""Render the session-family usage schema's enum inventory in its README."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

ENUM_BLOCK_START = "<!-- BEGIN GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->"
ENUM_BLOCK_END = "<!-- END GENERATED SESSION-FAMILY-USAGE-V1 ENUMS -->"

SESSION_EXTRACT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_README = SESSION_EXTRACT_DIR / "README.md"
DEFAULT_SCHEMA = (
    SESSION_EXTRACT_DIR.parent
    / "schemas"
    / "session-family-usage-v1.schema.json"
)


def _json_pointer_escape(segment: str | int) -> str:
    return str(segment).replace("~", "~0").replace("/", "~1")


def schema_string_enums(
    node: object, pointer: str = ""
) -> Iterator[tuple[str, tuple[str, ...]]]:
    """Yield every string enum with its schema JSON Pointer location."""
    if isinstance(node, dict):
        if "enum" in node:
            enum_values = node["enum"]
            if not isinstance(enum_values, list):
                raise ValueError(f"enum at {pointer or '/'} must be an array")
            for index, value in enumerate(enum_values):
                if not isinstance(value, str):
                    raise ValueError(
                        f"enum at {pointer}/enum contains a non-string value "
                        f"at index {index}"
                    )
            yield pointer + "/enum", tuple(enum_values)
        for key, child in node.items():
            yield from schema_string_enums(
                child, pointer + "/" + _json_pointer_escape(key)
            )
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from schema_string_enums(child, pointer + "/" + str(index))


def render_enum_block(schema: object) -> str:
    """Render the marked enum block in stable pointer order."""
    lines = [ENUM_BLOCK_START]
    for location, values in sorted(schema_string_enums(schema)):
        lines.append(f"- `{location}`")
        lines.extend(f"  - `{value}`" for value in values)
    lines.append(ENUM_BLOCK_END)
    return "\n".join(lines)


def replace_enum_block(readme: str, block: str) -> str:
    """Replace one ordered, line-delimited enum block in README text."""
    if readme.count(ENUM_BLOCK_START) != 1:
        raise ValueError("README must contain exactly one enum start marker")
    if readme.count(ENUM_BLOCK_END) != 1:
        raise ValueError("README must contain exactly one enum end marker")

    start = readme.index(ENUM_BLOCK_START)
    end = readme.index(ENUM_BLOCK_END)
    if start >= end:
        raise ValueError("README enum start marker must precede its end marker")
    if start and readme[start - 1] not in "\r\n":
        raise ValueError("README enum start marker must occupy its own line")
    start_after_marker = start + len(ENUM_BLOCK_START)
    line_end = len(readme)
    for newline_marker in ("\r", "\n"):
        candidate = readme.find(newline_marker, start_after_marker)
        if candidate >= 0:
            line_end = min(line_end, candidate)
    if any(
        character not in " \t"
        for character in readme[start_after_marker:line_end]
    ):
        raise ValueError("README enum start marker must occupy its own line")
    if end and readme[end - 1] not in "\r\n":
        raise ValueError("README enum end marker must start on its own line")

    end_after_marker = end + len(ENUM_BLOCK_END)
    if end_after_marker < len(readme) and readme[end_after_marker] not in "\r\n":
        raise ValueError("README enum end marker must occupy its own line")

    newline = "\r\n" if "\r\n" in readme else "\r" if "\r" in readme else "\n"
    return (
        readme[:start]
        + block.replace("\n", newline)
        + readme[end_after_marker:]
    )


def update_readme(readme: str, schema: object) -> str:
    return replace_enum_block(readme, render_enum_block(schema))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render or update the session-family usage README enum block."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="write the README")
    mode.add_argument(
        "--check",
        action="store_true",
        help="check whether the README enum block is current without writing",
    )
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--readme", type=Path, default=DEFAULT_README)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        schema = json.loads(args.schema.read_text(encoding="utf-8"))
        readme = args.readme.read_bytes().decode("utf-8")
        updated = update_readme(readme, schema)
        if args.check:
            if updated == readme:
                print("enum_docs: README enum block is current", file=sys.stderr)
                return 0
            print(
                "enum_docs: README enum block is stale; run with --write to update it",
                file=sys.stderr,
            )
            return 1
        if args.write:
            args.readme.write_bytes(updated.encode("utf-8"))
        else:
            sys.stdout.write(updated)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"enum_docs: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
