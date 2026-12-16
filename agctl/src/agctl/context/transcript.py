"""Shared JSONL transcript reading and the one ``AGCTL_STATE`` marker vocabulary.

Pi and Claude Code both write line-delimited JSON, and both adapters must refuse
a bad line with the same file/line wording and accept exactly the same marker
vocabulary. This module owns those two facts so the readers share a contract
instead of importing each other's private helpers. It also owns the streaming
parser: a Pi session is about 1 MB while a Claude transcript reaches hundreds of
megabytes, where materialising every entry costs hundreds of MiB for no decision.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator

MARKER_PATTERNS = (
    (re.compile(r"AGCTL_STATE v1 orientation_read"), "orientation_read"),
    (re.compile(r"AGCTL_STATE v1 ready"), "ready"),
    (re.compile(r"AGCTL_STATE v1 subtask_start id=\S+"), "subtask_start"),
    (re.compile(r"AGCTL_STATE v1 semantic_boundary id=\S+ next=\S+"), "semantic_boundary"),
    (re.compile(r"AGCTL_STATE v1 preparing_handoff"), "preparing_handoff"),
    (re.compile(r"AGCTL_STATE v1 handoff_complete"), "handoff_complete"),
)


def fail(path: Path, line: int, message: str) -> ValueError:
    """Return the one refusal shape both transcript readers raise."""

    return ValueError(f"{path}:line {line}: {message}")


def iter_records(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield ``(1-based line number, object)`` one transcript line at a time."""

    with path.expanduser().open("rb") as source:
        for line_number, raw_line in enumerate(source, 1):
            try:
                line = raw_line.decode("utf-8")
            except UnicodeDecodeError as error:
                raise fail(path, line_number, "line is not valid UTF-8") from error
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise fail(path, line_number, f"malformed JSON: {error.msg}") from error
            if not isinstance(value, dict):
                raise fail(path, line_number, "entry must be a JSON object")
            yield line_number, value


def marker_tag(path: Path, line_number: int, text: str) -> str | None:
    """Map one exact ``AGCTL_STATE v1`` marker line to its tag."""

    if not text.startswith("AGCTL_STATE"):
        return None
    for pattern, tag in MARKER_PATTERNS:
        if pattern.fullmatch(text):
            return tag
    raise fail(path, line_number, f"malformed AGCTL_STATE marker line {text!r}")
