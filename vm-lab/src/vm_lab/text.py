"""Read the guest screen as text and wait for text on it (`console text`, `console wait-for-text`, `console mark`).

Three engines read one screen, strictly one after the other (QMP serves one client at a
time, so no connection is held while a subprocess that also uses QMP runs). ``auto`` tries them
in this order:

* ``serial``: exact text the guest printed to its serial console, read from ``<state>/serial.log``
  by ``vmscreen text --source serial``. This is the exact-text source of UEFI guests (their
  display is a graphical framebuffer). QEMU writes that log for EVERY guest, so its existence says
  nothing: ``auto`` uses ``serial`` only when ``runner.json`` records that the guest was started with
  ``--serial-console`` and the log has text (after the mark, if any). ``--engine serial`` is an
  explicit choice that works for any guest whose log exists.
  ``console mark`` prints a mark of the log's current end; a read with a mark sees only what was
  written after it.
* ``vmscreen``: exact text from the VGA text buffer, run as a subprocess: the ``vmscreen``
  executable on PATH, then ``python -m vmscreen`` if that probe fails. It must be installed (it
  does not run from a bare source tree) and is probed once per run. Applies only while the guest is
  in a VGA text mode.
* ``ocr``: a PNG screendump taken through the launcher's own QMP path, recognised by
  ``pwmcp ocr`` (needs pwmcp's OCR sidecar). Works for graphical screens.

Every external effect (subprocess runner, QMP call, clock, sleep, ``which``) is injected, so the
poll loop is testable without processes or time. ``vm_lab`` supplies the real ones.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .console import TOLERATED_CALL_ERRORS, ConsoleCallError, ConsoleError

EXIT_MATCHED = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_TIMEOUT = 3
EXIT_FAIL_PATTERN = 4
EXIT_BOOT_LOOP = 5

EXIT_CODES_HELP = (
    "exit codes: 0 matched, 1 error, 2 usage, 3 timeout, "
    "4 a --fail-pattern matched, 5 boot loop detected"
)
TEXT_EXIT_CODES_HELP = "exit codes: 0 ok, 1 error (no engine could read the screen), 2 usage"
MARK_EXIT_CODES_HELP = "exit codes: 0 ok (the token is the only line on stdout), 1 error (no serial log), 2 usage"
SINCE_MARK_HELP = (
    "serial engine only: read only the text written after this mark (from `console mark`); "
    "the other engines ignore it with one stderr note"
)

ENGINES = ("auto", "serial", "vmscreen", "ocr")
SERIAL_LOG_FILENAME = "serial.log"
FIRST_BOOT_ROOT_PASSWORD_SENTENCE = (
    "This is the root password of the installed system (generated on the first boot):"
)
FIRST_BOOT_ROOT_PASSWORD_CHARACTERS = 12
FIRST_BOOT_ROOT_PASSWORD_SHAPE = rf"[A-Z0-9]{{{FIRST_BOOT_ROOT_PASSWORD_CHARACTERS}}}"
FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER = "[redacted: first-boot root password]"
MIN_REPRINTED_PASSWORD_EVIDENCE = 2
_FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE = re.compile(
    rf"(?:(?<=\n)|(?<=\r)|\A){re.escape(FIRST_BOOT_ROOT_PASSWORD_SENTENCE)}"
    rf"(?P<residue>[^\r\n]*)(?P<newline>\r\n|\r|\n)"
    rf"(?P<password>{FIRST_BOOT_ROOT_PASSWORD_SHAPE})(?=\r\n|\r|\n|\Z)"
)
_FIRST_BOOT_ROOT_PASSWORD_BLOCK_BYTES_RE = re.compile(
    rb"(?:(?<=\n)|(?<=\r)|\A)"
    + re.escape(FIRST_BOOT_ROOT_PASSWORD_SENTENCE.encode("utf-8"))
    + rb"(?P<newline>\r\n|\r|\n)(?P<password>[A-Z0-9]{"
    + str(FIRST_BOOT_ROOT_PASSWORD_CHARACTERS).encode("ascii")
    + rb"})(?=\r\n|\r|\n|\Z)"
)
MARKED_SERIAL_HEAD_CONTEXT_BYTES = 8192
# _safe_render_start examines 64 bytes either side of a candidate start. Read those bytes before
# the head-context window too, so a bounded window without the look-behind cannot begin mid-escape.
MARKED_SERIAL_RENDER_LOOKBEHIND_BYTES = 64
# A complete block can have the fixed 80-byte sentence and its 13-byte password line after a mark
# inside that sentence. Read 128 bytes past the mark as ample seam cover while keeping the whole
# window bounded.
MARKED_SERIAL_SEAM_SLACK_BYTES = 128
MARKED_SERIAL_CONTEXT_READ_BYTES = (
    MARKED_SERIAL_HEAD_CONTEXT_BYTES
    + MARKED_SERIAL_RENDER_LOOKBEHIND_BYTES
    + MARKED_SERIAL_SEAM_SLACK_BYTES
)
VBPUB_SERIAL_SEAM_SENTINEL = b"\x01VBPUB-SEAM"
VBPUB_SERIAL_SEAM_TEXT = "VBPUB-SEAM"
# A renderer drops an incomplete escape at the end of its input, including the appended sentinel.
# These harmless terminators are tried in order to represent the visible prefix at the mark:
# BEL closes OSC, ``m`` closes CSI as a no-op SGR, ``B`` closes a charset, ``\\`` closes ST.
VBPUB_SERIAL_SEAM_BRIDGES = (b"", b"\n", b"\x07", b"m", b"B", b"=", b"\\")
VBPUB_SERIAL_SEAM_ERASE_REST = b"\x1b[K"
_TRAILING_OSC = re.compile(rb"\x1b\][^\x07\x1b]*\x1b?\Z")
_TRAILING_CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*\Z")
_TRAILING_CHARSET = re.compile(rb"\x1b[()#]\Z")
# One complete producer block renders as the fixed 80-character sentence, one LF, and its
# password. If the bounded render has fewer rendered characters after the seam,
# controls before the window end may still be hiding the rest of a block that straddles it.
MARKED_SERIAL_BLOCK_RENDER_CHARS = (
    len(FIRST_BOOT_ROOT_PASSWORD_SENTENCE) + 1 + FIRST_BOOT_ROOT_PASSWORD_CHARACTERS
)
_PARTIAL_FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE = re.compile(
    rf"(?:(?<=\n)|(?<=\r)|\A){re.escape(FIRST_BOOT_ROOT_PASSWORD_SENTENCE)}"
    rf"(?P<newline>\r\n|\r|\n)(?P<password>[A-Z0-9]{{1,{FIRST_BOOT_ROOT_PASSWORD_CHARACTERS - 1}}})\Z"
)
_SERIAL_CONTEXT_ESCAPE_BYTES = re.compile(
    rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
    rb"|\x1b\[[0-?]*[ -/]*[@-~]"
    rb"|\x1b[()#][0-9A-Za-z]"
    rb"|\x1b[=>78DEHMNOc]"
)
# A vmscreen mark: OFFSET.INODE.HEADLEN.HEADHASH.TAILLEN.TAILHASH (decimal numbers and hex hashes,
# as `vmscreen mark` prints it; vmscreen rejects any other shape with exit 2).
MARK_TOKEN_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\.[0-9a-f]+\.[0-9]+\.[0-9a-f]+")
OCR_TEMP_FILENAME = ".vm-lab-console-text.png"
QEMU_STATE_DIR = "/state"
MAX_CONSECUTIVE_READ_FAILURES = 10
DEFAULT_INTERVAL_SECONDS = 2.0
DEFAULT_LOOP_COUNT = 3
MIN_LOOP_COUNT = 2
VMSCREEN_TIMEOUT_SECONDS = 90.0
PWMCP_TIMEOUT_SECONDS = 120.0
QMP_TIMEOUT_SECONDS = 30.0
VMSCREEN_PROBE_TIMEOUT_SECONDS = 30.0
MIN_CALL_TIMEOUT_SECONDS = 1.0
# The option the VM tool passes that older vmscreen copies lack (added by VML-03a).
VMSCREEN_REQUIRED_OPTION = "--qemu-dump-dir"

OCR_HINT = "the OCR sidecar must be enabled (`pwmcp.ocr.enabled = true` in the pwmcp stack) and reachable"


def render_serial(raw: bytes) -> str:
    """Render a serial byte window through vmscreen only when that context is needed."""
    from vmscreen.serialtext import render

    return render(raw)


def redact_first_boot_root_password(text: str) -> str:
    """Replace the generated first-boot root-password line while preserving every other byte.

    The fixed sentence is anchored at a line start and must be followed by the producer's
    12-character ``A-Z0-9`` password line. Serial renderers can leave residue from the overwritten
    line after the sentence, so that residue is retained rather than treated as text. Bare lines
    of that shape and the sentence alone are left untouched. ``re.sub`` handles agetty reprinting
    the block, and the marker makes a second pass idempotent.
    """
    return _FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE.sub(
        lambda match: (
            FIRST_BOOT_ROOT_PASSWORD_SENTENCE
            + match.group("residue")
            + match.group("newline")
            + FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER
        ),
        text,
    )


def _safe_render_start(raw: bytes, start: int) -> int:
    """Move a window start out of an escape sequence or UTF-8 character."""
    lo = max(0, start - 64)
    for match in _SERIAL_CONTEXT_ESCAPE_BYTES.finditer(raw, lo, min(len(raw), start + 64)):
        if match.start() < start < match.end():
            start = match.end()
    while start < len(raw) and 0x80 <= raw[start] < 0xC0:
        start += 1
    return start


def _read_marked_serial_window(
    serial_log: Path,
    offset: int,
    *,
    to_eof: bool = False,
    from_start: bool = False,
) -> tuple[bytes, int, int, int] | None:
    """Read the bounded proof window, or deliberately widen it from the chosen start."""
    context_start = max(0, offset - MARKED_SERIAL_HEAD_CONTEXT_BYTES)
    read_start = (
        0
        if from_start
        else max(0, context_start - MARKED_SERIAL_RENDER_LOOKBEHIND_BYTES)
    )
    try:
        with Path(serial_log).open("rb") as serial:
            size = os.fstat(serial.fileno()).st_size
            if offset < 0 or offset > size:
                return None
            read_end = size if to_eof else min(size, offset + MARKED_SERIAL_SEAM_SLACK_BYTES)
            read_size = read_end - read_start
            if not to_eof and not from_start:
                read_size = min(MARKED_SERIAL_CONTEXT_READ_BYTES, read_size)
            serial.seek(read_start)
            return serial.read(read_size), read_start, read_end, size
    except OSError:
        return None


def _render_sentinel_prefix(raw_prefix: bytes) -> tuple[str, int] | None:
    """Return rendered text through the mark and its exact sentinel boundary.

    The appended sentinel must be the bytes at the end of the render. A guest can print the same
    text, so ``endswith`` is the proof that the appended sentinel survived. Erasing the rest of
    that line leaves only content the stream had written before the cursor reached the mark; a
    CR may have left older characters farther right, and those are not pre-mark content. A bare
    CR is followed by a synthetic LF because the real suffix's next LF belongs to that line
    boundary. When an unfinished escape swallows direct appends, harmless terminators close that
    escape without emitting text.
    """
    if raw_prefix.endswith(b"\r"):
        bridges = (b"\n",)
    elif _TRAILING_OSC.search(raw_prefix):
        bridges = (b"\\" if raw_prefix.endswith(b"\x1b") else b"\x07", *VBPUB_SERIAL_SEAM_BRIDGES)
    elif _TRAILING_CSI.search(raw_prefix):
        bridges = (b"m", *VBPUB_SERIAL_SEAM_BRIDGES)
    elif _TRAILING_CHARSET.search(raw_prefix):
        bridges = (b"B", *VBPUB_SERIAL_SEAM_BRIDGES)
    elif raw_prefix.endswith(b"\x1b"):
        bridges = (b"=", *VBPUB_SERIAL_SEAM_BRIDGES)
    else:
        bridges = VBPUB_SERIAL_SEAM_BRIDGES
    for bridge in bridges:
        candidate = render_serial(
            raw_prefix
            + bridge
            + VBPUB_SERIAL_SEAM_SENTINEL
            + VBPUB_SERIAL_SEAM_ERASE_REST
        )
        if not candidate.endswith(VBPUB_SERIAL_SEAM_TEXT):
            continue
        seam = len(candidate) - len(VBPUB_SERIAL_SEAM_TEXT)
        rendered_through_mark = candidate[:seam]
        if bridge == b"\n" and rendered_through_mark.endswith("\n"):
            rendered_through_mark = rendered_through_mark[:-1]
            seam -= 1
        return rendered_through_mark, seam
    return None


def _render_marked_window(
    raw_window: bytes, read_start: int, start: int, cut: int, read_end: int
) -> tuple[str, int, int] | None:
    """Render one evidence stream and prove the mark's rendered boundary independently."""
    prefix_start = start - read_start
    cut_start = cut - read_start
    read_stop = read_end - read_start
    sentinel_prefix = _render_sentinel_prefix(raw_window[prefix_start:cut_start])
    if sentinel_prefix is None:
        return None
    rendered_through_mark, seam = sentinel_prefix
    rendered = render_serial(raw_window[prefix_start:read_stop])
    if not rendered.startswith(rendered_through_mark):
        return None
    return rendered, seam, start


def _render_marked_window_from_log_start(
    serial_log: Path, offset: int
) -> tuple[tuple[str, int, int], bytes, int, int, int, int] | None:
    """Render the whole log once and prove the cut as a boundary in that same stream."""
    window = _read_marked_serial_window(serial_log, offset, to_eof=True, from_start=True)
    if window is None:
        return None
    raw_window, read_start, read_end, size = window
    try:
        start = read_start + _safe_render_start(raw_window, 0)
        cut = read_start + _safe_render_start(raw_window, offset - read_start)
        marked_window = _render_marked_window(raw_window, read_start, start, cut, read_end)
    except (ImportError, UnicodeError, ValueError):
        return None
    if marked_window is None:
        return None
    return marked_window, raw_window, read_start, read_end, size, cut


def _prefix_ends_inside_escape(raw_prefix: bytes) -> bool:
    """Whether the cut is inside an unfinished escape that can suppress following text."""
    return bool(
        _TRAILING_OSC.search(raw_prefix)
        or _TRAILING_CSI.search(raw_prefix)
        or _TRAILING_CHARSET.search(raw_prefix)
        or raw_prefix.endswith(b"\x1b")
    )


def _marked_text_exposes_password(text: str) -> bool:
    """Whether the rendered marked text contains a password-shaped line or fragment."""
    return any(
        re.search(
            rf"[A-Z0-9]{{2,{FIRST_BOOT_ROOT_PASSWORD_CHARACTERS}}}",
            line,
        )
        for line in text.splitlines()
    )


def _plain_redaction_is_safe(text: str) -> bool:
    """Whether ordinary line redaction left no password-shaped text to shield."""
    return not _marked_text_exposes_password(text)


def _marked_window_needs_log_start(
    raw_window: bytes, read_start: int, cut: int, text: str
) -> bool:
    """Whether a bounded proof began after an escape opener it cannot reconstruct.

    A terminator inside the window with no matching opener is evidence that rendering from the
    bounded start treated escape payload as printable text. An unfinished escape at the mark has
    the same problem for the display from which the redaction result is built. Retry once from the
    true log start only when the marked text also exposes password-shaped text or a fragment; a
    proof failure with no password remains on the bounded path.
    """
    prefix = raw_window[: cut - read_start]
    escape_problem = _prefix_ends_inside_escape(prefix) or any(
        terminator in prefix for terminator in (b"\x07", b"\x1b\\")
    )
    return escape_problem and _marked_text_exposes_password(text)


def _marked_block_crossing(
    rendered: str, boundary: int
) -> tuple[re.Match[str], bool] | None:
    """Return the complete block containing the rendered sentinel seam, if any."""
    for match in _FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE.finditer(rendered):
        # A block that starts exactly at the seam is entirely in the marked text, where the
        # ordinary line redactor handles it. Only bytes rendered before the seam make it a
        # straddling block that needs the cross-window shield.
        if match.start() < boundary < match.end():
            return match, boundary < match.start("password")
    return None


def _block_at_boundary_after_an_unfinished_escape(
    rendered: str, boundary: int
) -> tuple[re.Match[str], bool] | None:
    """Return a complete block beginning at the rendered boundary of an unfinished escape.

    vmscreen drops the unfinished escape and can therefore expose a line-anchored block exactly
    at the rendered boundary. DEC-009's strict crossing rule still applies to ordinary text; this
    helper is called only after a log-start proof found the mark inside an unfinished escape.
    """
    for match in _FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE.finditer(rendered):
        if match.start() == boundary:
            return match, False
    return None


def _partial_block_at_eof(
    rendered: str, boundary: int
) -> tuple[re.Match[str], bool] | None:
    """Return a line-start block whose password is still a strict prefix at the live EOF."""
    for match in _PARTIAL_FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE.finditer(rendered):
        if match.end() == len(rendered) and match.start() <= boundary < match.end():
            return match, boundary < match.start("password")
    return None


def _marker_after_marked_lines(text: str, line_count: int) -> str:
    """Replace the first marked lines with the marker and retain their final line ending."""
    lines = text.splitlines(keepends=True)
    if len(lines) <= line_count:
        return FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER
    last_secret_line = lines[line_count - 1]
    ending = last_secret_line[len(last_secret_line.rstrip("\r\n")) :]
    if not ending:
        return FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER
    tail = "".join(lines[line_count:])
    return (
        FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER
        + ending
        + redact_first_boot_root_password(tail)
    )


def _password_block_crossing_raw_mark(
    raw_window: bytes, cut: int
) -> tuple[re.Match[str], int] | None:
    """Return a producer block spanning the raw byte mark and its marked line count."""
    for match in _FIRST_BOOT_ROOT_PASSWORD_BLOCK_BYTES_RE.finditer(raw_window):
        if match.start() < cut < match.end():
            return match, 1 + raw_window[cut : match.end()].count(b"\n")
    return None


def _password_reprint_at_marked_line(
    raw_window: bytes,
    read_start: int,
    cut: int,
    text: str,
) -> bool:
    """Whether a complete line at the mark is an exact producer-password CR reprint.

    Comparing the whole rendered line is the restraint check: ``AB`` cannot borrow a producer
    block's ``AB...`` prefix while the line still visibly ends in ``cupied``. Once the line is
    provably only the producer password bytes, the marked line is dropped whether the CR landed
    before or after the mark and whether the writer reprinted two bytes or the full password.
    """
    first_line = text.partition("\n")[0]
    if len(first_line) < MIN_REPRINTED_PASSWORD_EVIDENCE:
        return False
    raw_prefix = raw_window[:cut]
    raw_suffix = raw_window[cut:]
    if not text.partition("\n")[1] and not (b"\n" in raw_suffix or b"\r" in raw_suffix):
        return False
    if read_start and b"\n" not in raw_prefix:
        return False
    prefix_line = raw_prefix.rsplit(b"\n", 1)[-1]
    current = prefix_line + raw_suffix.split(b"\n", 1)[0]
    if b"\r" not in current:
        return False
    try:
        current_line = render_serial(current).partition("\n")[0]
    except (ImportError, UnicodeError, ValueError):
        return False
    if len(current_line) < MIN_REPRINTED_PASSWORD_EVIDENCE:
        return False

    marker_column = len(prefix_line)
    last_cr = current.rfind(b"\r")
    if last_cr < marker_column:
        try:
            overwritten = current[last_cr + 1 : marker_column].decode("ascii")
        except UnicodeDecodeError:
            return False
    else:
        overwritten = ""

    for match in _FIRST_BOOT_ROOT_PASSWORD_BLOCK_BYTES_RE.finditer(raw_window):
        if match.end() > cut:
            continue
        password = match.group("password").decode("ascii")
        if not password.startswith(current_line):
            continue
        if overwritten and not password.startswith(overwritten):
            continue
        remaining = password[len(overwritten) :]
        if remaining.startswith(first_line):
            return True
    return False


def _password_mark_result(
    rendered: str,
    boundary: int | None,
    *,
    raw_window: bytes,
    read_start: int,
    cut: int,
    text: str,
    allow_block_at_boundary: bool = False,
) -> str | None:
    """Return the one shield outcome when a producer password reaches the marked render."""
    crossing = _password_block_crossing_raw_mark(raw_window, cut)
    if crossing is not None:
        _match, line_count = crossing
        return _marker_after_marked_lines(text, line_count)

    if boundary is not None:
        rendered_crossing = _marked_block_crossing(rendered, boundary)
        if rendered_crossing is None and allow_block_at_boundary:
            rendered_crossing = _block_at_boundary_after_an_unfinished_escape(
                rendered, boundary
            )
        if rendered_crossing is not None:
            match, _mark_before_password = rendered_crossing
            line_count = 1 + rendered[boundary : match.end()].count("\n")
            return _marker_after_marked_lines(text, line_count)
        if _partial_block_at_eof(rendered, boundary) is not None:
            return FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER

    if _password_reprint_at_marked_line(raw_window, read_start, cut, text):
        return _marker_after_marked_lines(text, 1)
    return None


def _bounded_marked_window_is_conclusive(
    rendered: str,
    boundary: int,
    *,
    read_end: int,
    size: int,
    minimum_chars: int = MARKED_SERIAL_BLOCK_RENDER_CHARS,
) -> bool:
    """Whether the bounded render proves no block can straddle the seam beyond its end.

    EOF is conclusive by definition. Otherwise the render must expose at least one complete
    block's remaining width after the seam; a shorter suffix can be all CR or an unfinished
    escape, which consumes raw bytes without producing the text that would expose a straddle.
    """
    if read_end >= size:
        return True
    return max(0, len(rendered) - boundary) >= minimum_chars


def _whole_log_password_mark_result(
    serial_log: Path, offset: int, text: str
) -> str | None:
    """Derive a safe whole-log result; an unfinished escape uses redaction parity."""
    try:
        raw = Path(serial_log).read_bytes()
        rendered = render_serial(raw)
        raw_prefix = raw[:offset]
        if (
            _prefix_ends_inside_escape(raw_prefix)
            and _marked_text_exposes_password(text)
        ):
            whole = redact_first_boot_root_password(rendered)
            prefix = redact_first_boot_root_password(render_serial(raw_prefix))
            if whole.startswith(prefix):
                return whole[len(prefix) :]
            return ""
        rendered_prefix = render_serial(raw_prefix)
    except (ImportError, OSError, TypeError, UnicodeError, ValueError):
        return None
    boundary = len(rendered_prefix) if rendered.startswith(rendered_prefix) else None
    return _password_mark_result(
        rendered,
        boundary,
        raw_window=raw,
        read_start=0,
        cut=offset,
        text=text,
    )


@dataclass
class MarkedSerialRedactionCache:
    """One ScreenReader's last redaction, reusable only for an unchanged marked poll."""

    key: tuple[object, ...] | None = None
    result: str | None = None


def _marked_serial_cache_key(
    serial_log: Path, mark: str, text: str
) -> tuple[object, ...] | None:
    try:
        stat = serial_log.stat()
    except OSError:
        return None
    return (stat.st_dev, stat.st_ino, mark, text)


def _cache_marked_result(
    cache: MarkedSerialRedactionCache | None,
    key: tuple[object, ...] | None,
    result: str,
) -> str:
    if cache is not None and key is not None:
        cache.key = key
        cache.result = result
    return result


def redact_marked_serial_text(
    text: str,
    *,
    serial_log: Path,
    mark: str,
    cache: MarkedSerialRedactionCache | None = None,
) -> str:
    """Redact a password block when the mark splits any part of it.

    A mark is a byte offset into a live log; make_mark is EOF-anchored, but vmscreen also accepts
    --from-offset, so it can land anywhere in the producer's sentence-or-password block. One
    evidence render supplies the full stream; an independently rendered prefix ending in a
    sentinel proves where the mark landed in that same render. A live EOF with only a strict
    password-prefix shields that prefix too. When the bounded window cannot prove a block does
    not continue past it, widen to EOF once. The same shield predicate then decides whether a
    producer password reaches the mark: a crossing or exact CR reprint emits the marker and the
    marked tail, while every other case is plain redaction of the marked text without a marker.
    Missing context, an unavailable vmscreen import and a
    proof failure with no visible password fall back to plain redaction: secrecy handling never
    turns a readable marked log into a failed call. The optional cache reuses the result only while
    the log identity, mark and rendered poll text are unchanged, so an unfinished escape cannot
    force repeated proof-window reads. Before caching, fragments of a producer block found in
    the bounded render are excised from a result that still exposes them.
    """
    redacted_text = redact_first_boot_root_password(text)
    serial_path = Path(serial_log)
    try:
        if not isinstance(mark, str) or MARK_TOKEN_PATTERN.fullmatch(mark) is None:
            return redacted_text
        offset = int(mark.split(".", 1)[0])
    except (AttributeError, OSError, TypeError, ValueError):
        return redacted_text
    cache_key = _marked_serial_cache_key(serial_path, mark, text)
    if cache is not None and cache.key == cache_key and cache.result is not None:
        return cache.result
    window = _read_marked_serial_window(serial_path, offset)
    if window is None:
        return redacted_text
    raw_window, read_start, read_end, size = window

    try:
        # Render from the proof window's own boundary. Moving forward to the preferred head
        # context can begin inside a guest escape whose opener is already in the window but
        # farther back than the local safe-start scan; vmscreen would then print payload bytes
        # that the whole-log render suppresses.
        start = read_start + _safe_render_start(raw_window, 0)
        cut = read_start + _safe_render_start(raw_window, offset - read_start)
        marked_window = _render_marked_window(raw_window, read_start, start, cut, read_end)
    except (ImportError, UnicodeError, ValueError):
        return redacted_text

    used_log_start = False
    if marked_window is None:
        if _plain_redaction_is_safe(redacted_text):
            return _cache_marked_result(cache, cache_key, redacted_text)
        log_start = _render_marked_window_from_log_start(serial_path, offset)
        if log_start is None:
            result = _whole_log_password_mark_result(serial_path, offset, text)
            if result is None:
                return _cache_marked_result(cache, cache_key, redacted_text)
            return _cache_marked_result(cache, cache_key, result)
        marked_window, raw_window, read_start, read_end, size, cut = log_start
        used_log_start = True

    rendered, boundary, start = marked_window
    crossing = _marked_block_crossing(rendered, boundary)
    crossing_without_eof = crossing is not None and read_end < size
    if not used_log_start and (
        crossing_without_eof
        or (
            crossing is None
            and not _bounded_marked_window_is_conclusive(
                rendered,
                boundary,
                read_end=read_end,
                size=size,
            )
        )
    ):
        widened = _read_marked_serial_window(serial_path, offset, to_eof=True)
        if widened is None:
            result = _whole_log_password_mark_result(serial_path, offset, text)
            if result is None:
                return _cache_marked_result(cache, cache_key, redacted_text)
            return _cache_marked_result(cache, cache_key, result)
        raw_window, read_start, read_end, size = widened
        try:
            marked_window = _render_marked_window(
                raw_window, read_start, start, cut, read_end
            )
        except (ImportError, UnicodeError, ValueError):
            marked_window = None
        if marked_window is None:
            result = _whole_log_password_mark_result(serial_path, offset, text)
            if result is None:
                return _cache_marked_result(cache, cache_key, redacted_text)
            return _cache_marked_result(cache, cache_key, result)
        rendered, boundary, start = marked_window
        crossing = _marked_block_crossing(rendered, boundary)

    if (
        crossing is None
        and not used_log_start
        and _marked_window_needs_log_start(raw_window, read_start, cut, text)
    ):
        log_start = _render_marked_window_from_log_start(serial_path, offset)
        if log_start is None:
            result = _whole_log_password_mark_result(serial_path, offset, text)
            if result is None:
                return _cache_marked_result(cache, cache_key, redacted_text)
            return _cache_marked_result(cache, cache_key, result)
        marked_window, raw_window, read_start, read_end, size, cut = log_start
        used_log_start = True
        rendered, boundary, start = marked_window
        crossing = _marked_block_crossing(rendered, boundary)

    def finish(result: str) -> str:
        """Excise a surviving password block or use whole-log parity for unfinished escapes."""
        for match in _FIRST_BOOT_ROOT_PASSWORD_BLOCK_RE.finditer(rendered):
            password = match.group("password")
            if not (
                match.start() < boundary < match.end()
                or (match.end() == boundary and password in result)
            ):
                continue
            if password in result:
                result = result.replace(
                    password, FIRST_BOOT_ROOT_PASSWORD_REDACTION_MARKER
                )
        # An unterminated OSC can hide the sentence/password adjacency from the marked
        # window while leaving its visible payload in the result. Its residue is a cheap
        # signal to derive the marked suffix from the whole-log redaction, whose prefix
        # side is authoritative for the same rendered mark.
        raw_prefix = raw_window[: cut - read_start]
        if (
            _prefix_ends_inside_escape(raw_prefix)
            and _marked_text_exposes_password(result)
        ):
            parity = _whole_log_password_mark_result(serial_path, offset, result)
            if parity is not None:
                return _cache_marked_result(cache, cache_key, parity)
            osc = result.find("]0;")
            fallback = result[:osc] if osc >= 0 else ""
            return _cache_marked_result(cache, cache_key, fallback)
        return _cache_marked_result(cache, cache_key, result)

    result = _password_mark_result(
        rendered,
        boundary,
        raw_window=raw_window,
        read_start=read_start,
        cut=cut,
        text=text,
        allow_block_at_boundary=(
            used_log_start and _prefix_ends_inside_escape(raw_window[: cut - read_start])
        ),
    )
    if result is None:
        return finish(redacted_text)
    return finish(result)


class TextEngineError(ConsoleError):
    """A screen reader that cannot work at all (not a transient read failure)."""


class TextReadError(ConsoleCallError):
    """One failed read that a poll loop may skip."""


class TextNotApplicable(Exception):
    """The chosen engine does not apply to what the screen shows right now."""


class TextUsageError(ValueError):
    """Invalid command-line input, reported as exit 2 before anything connects."""


@dataclass(frozen=True)
class ScreenText:
    text: str
    engine: str
    exact: Any  # vmscreen: True or "partial"; ocr: None


@dataclass(frozen=True)
class RunResult:
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[[Sequence[str], Mapping[str, str], float], RunResult]


def bounded_timeout(default: float, budget: float | None) -> float:
    """``min(default, budget)``, but at least one second; ``budget=None`` means the default."""
    if budget is None:
        return default
    return max(MIN_CALL_TIMEOUT_SECONDS, min(default, budget))


def run_subprocess(argv: Sequence[str], env: Mapping[str, str], timeout: float) -> RunResult:
    """Run one command to completion; a timeout is a skippable read failure."""
    try:
        completed = subprocess.run(
            list(argv),
            env=dict(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TextReadError(f"{Path(str(argv[0])).name} timed out after {timeout:g}s") from exc
    return RunResult(completed.returncode, completed.stdout or "", completed.stderr or "")


def _short(message: str, limit: int = 800) -> str:
    message = " ".join(message.split())
    return message if len(message) <= limit else message[:limit] + "..."


def _stderr_note(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def validate_mark(token: str) -> str:
    """A mark is what ``console mark`` printed (six dot-separated fields); anything else is a usage error."""
    if not MARK_TOKEN_PATTERN.fullmatch(token):
        raise TextUsageError(
            f"--since-mark {token!r} is not a mark token; take one with `console mark` "
            "(OFFSET.INODE.HEADLEN.HEADHASH.TAILLEN.TAILHASH)"
        )
    return token


class ScreenReader:
    """Read the current screen text with the chosen engine; remembers what worked so far."""

    def __init__(
        self,
        *,
        state_dir: Path,
        vmscreen_qmp_path: Callable[[], Path],
        qmp_socket: Path,
        engine: str = "auto",
        qmp_call: Callable[..., Any],
        runner: Runner = run_subprocess,
        which: Callable[[str], str | None] = shutil.which,
        resolve_vmscreen: Callable[[], list[str]] | None = None,
        probe_vmscreen: Callable[[list[str], float], None] | None = None,
        environ: Mapping[str, str] | None = None,
        note: Callable[[str], None] = _stderr_note,
        qmp_timeout: float = QMP_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        since_mark: str | None = None,
        implicit_mark: bool = False,
    ) -> None:
        if engine not in ENGINES:
            raise TextUsageError(f"unknown engine {engine!r}")
        if since_mark is not None:
            validate_mark(since_mark)
        self.state_dir = Path(state_dir)
        self.vmscreen_qmp_path = vmscreen_qmp_path
        self.qmp_socket = Path(qmp_socket)
        self.engine = engine
        self.qmp_call = qmp_call
        self.runner = runner
        self.which = which
        self.resolve_vmscreen = resolve_vmscreen
        self.probe_vmscreen = probe_vmscreen or self._default_probe_vmscreen
        self.environ = os.environ if environ is None else environ
        self.note = note
        self.qmp_timeout = qmp_timeout
        self.clock = clock
        self._deadline: float | None = None
        self._worked: set[str] = set()
        self._vmscreen_unavailable: str | None = None
        self._vmscreen_command: list[str] | None = None
        # An explicit --since-mark applies to the serial engine only; the others say so once.
        self.since_mark = since_mark
        self._explicit_mark = since_mark is not None
        self._implicit_mark = implicit_mark
        self._mark_ignored_noted = False
        self._quiet_ocr_noted = False
        self._marked_serial_redaction_cache = MarkedSerialRedactionCache()

    @property
    def serial_log(self) -> Path:
        return self.state_dir / SERIAL_LOG_FILENAME

    # -- engine dispatch -------------------------------------------------

    def read(self, budget: float | None = None) -> ScreenText:
        """Return the screen text; raise TextNotApplicable only for a forced engine that does not apply.

        ``budget`` is the time left to a caller's deadline. It becomes a deadline for this one
        read, and every external call (probe, vmscreen, screendump, pwmcp) gets
        ``min(its default, time left to that deadline)`` computed just before the call, at
        least one second, so a slow first call shrinks the allowance of the next.
        ``None`` keeps the defaults.
        """
        self._deadline = None if budget is None else self.clock() + budget
        if self.engine == "serial":
            return self._serial(forced=True)
        if self.engine == "ocr":
            self._note_mark_ignored()
            return self._ocr()
        if self.engine == "vmscreen":
            self._note_mark_ignored()
            if self._vmscreen_unavailable is not None:
                raise TextEngineError(f"vmscreen is not available: {self._vmscreen_unavailable}")
            try:
                return self._vmscreen()
            except _VmscreenUnavailable as exc:
                self._vmscreen_unavailable = str(exc)
                raise TextEngineError(f"vmscreen is not available: {exc}") from None
        # auto: serial, then the VGA text buffer, then OCR.
        quiet_serial: ScreenText | None = None
        if self.serial_in_auto() and self._vmscreen_unavailable is None:
            try:
                return self._serial(forced=False)
            except TextNotApplicable:
                # The log has no text (after the mark) yet: not a failure, the next engine tries.
                quiet_serial = ScreenText("", "serial", "stream")
            except _VmscreenUnavailable as exc:
                self._vmscreen_unavailable = str(exc)
                self.note(f"vm-lab: vmscreen is not available: {exc}; using OCR only")
        if quiet_serial is None:
            # The serial engine did not run: an explicit mark has nothing to apply to. A merely quiet
            # serial log (quiet_serial set) is not that: the mark is in use.
            self._note_mark_ignored()
        if self._vmscreen_unavailable is None:
            try:
                return self._vmscreen()
            except TextNotApplicable:
                pass
            except _VmscreenUnavailable as exc:
                self._vmscreen_unavailable = str(exc)
                self.note(f"vm-lab: vmscreen is not available: {exc}; using OCR only")
        try:
            return self._ocr()
        except TextEngineError as exc:
            if quiet_serial is None:
                raise
            # Serial is the source and has nothing new yet; OCR cannot work. Report the empty
            # serial text (a wait keeps polling) instead of failing the read.
            if not self._quiet_ocr_noted:
                self._quiet_ocr_noted = True
                self.note(f"vm-lab: the serial log has no text yet and OCR is unavailable: {exc}")
            return quiet_serial

    def serial_in_auto(self) -> bool:
        """``auto`` uses the serial log only for a guest that was started with --serial-console."""
        return recorded_serial_console(self.state_dir) and self.serial_log.is_file()

    def _note_mark_ignored(self) -> None:
        """One stderr note when an explicit --since-mark meets an engine that cannot use it."""
        if self._explicit_mark and not self._mark_ignored_noted:
            self._mark_ignored_noted = True
            self.note("vm-lab: --since-mark applies to the serial engine only; this engine ignores it")

    def _remaining(self) -> float | None:
        """Seconds left to this read's deadline, or ``None`` when the read has no deadline."""
        return None if self._deadline is None else self._deadline - self.clock()

    # -- vmscreen --------------------------------------------------------

    def _vmscreen_candidates(self) -> list[list[str]]:
        """The commands that may run vmscreen, in order: the executable on PATH, then ``python -m vmscreen``."""
        if self.resolve_vmscreen is not None:
            return [list(self.resolve_vmscreen())]
        module = [sys.executable, "-m", "vmscreen"]
        found = self.which("vmscreen")
        return [[found], module] if found else [module]

    def _default_probe_vmscreen(self, command: list[str], timeout: float) -> None:
        """``<command> text --help`` must exit 0 and list --qemu-dump-dir; else raise _VmscreenUnavailable."""
        label = " ".join(command)
        try:
            result = self.runner([*command, "text", "--help"], self.environ, timeout)
        except OSError as exc:
            raise _VmscreenUnavailable(f"cannot run {label}: {exc}") from exc
        except TextReadError as exc:
            raise _VmscreenUnavailable(f"{label} did not answer `text --help`: {exc}") from exc
        if result.returncode != 0:
            detail = _short(_last_line(result.stderr) or _last_line(result.stdout) or "no output", 300)
            raise _VmscreenUnavailable(
                f"{label} is not installed or not runnable (`text --help` exit {result.returncode}): {detail}"
            )
        if VMSCREEN_REQUIRED_OPTION not in result.stdout + result.stderr:
            raise _VmscreenUnavailable(
                f"{label} is too old: `text --help` lacks {VMSCREEN_REQUIRED_OPTION}; install libraries/vmscreen"
            )

    def _resolved_vmscreen(self) -> list[str]:
        """Resolve and probe vmscreen once per run; a failure is remembered by the caller.

        Each candidate command is probed in order and the first that passes is kept, so a
        broken ``vmscreen`` on PATH falls through to ``python -m vmscreen``. Only when every
        candidate fails is vmscreen unavailable, with every failure named.
        """
        if self._vmscreen_command is None:
            failures: list[str] = []
            for command in self._vmscreen_candidates():
                try:
                    self.probe_vmscreen(command, bounded_timeout(VMSCREEN_PROBE_TIMEOUT_SECONDS, self._remaining()))
                except _VmscreenUnavailable as exc:
                    failures.append(str(exc))
                    continue
                self._vmscreen_command = command
                break
            else:
                raise _VmscreenUnavailable("; then ".join(failures))
        return self._vmscreen_command

    def vmscreen_argv(self, command: list[str]) -> list[str]:
        return [
            *command,
            "text",
            "--source",
            "vga",
            "--json",
            "--qmp",
            str(self.vmscreen_qmp_path()),
            "--dump-dir",
            str(self.state_dir),
            "--qemu-dump-dir",
            QEMU_STATE_DIR,
        ]

    def _vmscreen(self) -> ScreenText:
        command = self._resolved_vmscreen()
        try:
            result = self.runner(
                self.vmscreen_argv(command),
                self.environ,
                bounded_timeout(VMSCREEN_TIMEOUT_SECONDS, self._remaining()),
            )
        except OSError as exc:
            raise TextReadError(f"cannot run {' '.join(command)}: {exc}") from exc
        code = result.returncode
        if code == 0:
            try:
                data = json.loads(result.stdout)
            except ValueError as exc:
                raise TextReadError(f"vmscreen printed output that is not JSON: {exc}") from exc
            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise TextReadError("vmscreen JSON has no text field")
            self._worked.add("vmscreen")
            exact = data.get("exact")
            if exact is True or exact == "partial":
                return ScreenText(data["text"], "vmscreen", exact)
            reason = data.get("exact_reason") or "the text is not verified against the screendump"
            raise TextNotApplicable(f"vmscreen text is not verified (exact={exact!r}): {reason}")
        if code == 4:
            self._worked.add("vmscreen")
            raise TextNotApplicable("vmscreen: no exact-text source applies to the screen")
        detail = _short(_json_error(result.stdout) or result.stderr or result.stdout or "no output")
        if code == 5:
            raise TextReadError(f"vmscreen QMP problem: {detail}")
        if code == 3:
            raise TextReadError(f"vmscreen timed out: {detail}")
        if code == 2:
            raise TextEngineError(f"vmscreen rejected the arguments of the VM tool (exit 2): {detail}")
        if "vmscreen" not in self._worked:
            raise TextEngineError(f"vmscreen failed (exit {code}) before it ever worked: {detail}")
        raise TextReadError(f"vmscreen failed (exit {code}): {detail}")

    # -- serial log --------------------------------------------------------

    def _serial_command(self, forced: bool) -> list[str]:
        """The probed vmscreen command for the serial engine (vmscreen runs the serial source too)."""
        if forced and self._vmscreen_unavailable is not None:
            raise TextEngineError(f"vmscreen is not available: {self._vmscreen_unavailable}")
        try:
            return self._resolved_vmscreen()
        except _VmscreenUnavailable as exc:
            if not forced:
                raise
            self._vmscreen_unavailable = str(exc)
            raise TextEngineError(f"vmscreen is not available: {exc}") from None

    def take_mark(self, command: list[str] | None = None) -> str:
        """Print-ready mark token of the serial log's current end (``vmscreen mark``)."""
        log = self.serial_log
        if not log.is_file():
            raise TextEngineError(f"no serial log at {log}; the guest has not been started in this state directory")
        command = self._serial_command(True) if command is None else command
        try:
            result = self.runner(
                [*command, "mark", "--serial-log", str(log), "--json"],
                self.environ,
                bounded_timeout(VMSCREEN_TIMEOUT_SECONDS, self._remaining()),
            )
        except (OSError, TextReadError) as exc:
            raise TextEngineError(f"cannot run `vmscreen mark`: {exc}") from exc
        if result.returncode != 0:
            detail = _short(_json_error(result.stdout) or result.stderr or result.stdout or "no output")
            raise TextEngineError(f"vmscreen mark failed (exit {result.returncode}): {detail}")
        try:
            data = json.loads(result.stdout)
        except ValueError as exc:
            raise TextEngineError(f"vmscreen mark printed output that is not JSON: {exc}") from exc
        token = data.get("mark") if isinstance(data, dict) else None
        if not isinstance(token, str) or not MARK_TOKEN_PATTERN.fullmatch(token):
            raise TextEngineError("vmscreen mark JSON has no usable mark field")
        return token

    def serial_argv(self, command: list[str], mark: str | None) -> list[str]:
        argv = [
            *command,
            "text",
            "--source",
            "serial",
            "--serial-log",
            str(self.serial_log),
            "--json",
            "--qmp",
            str(self.vmscreen_qmp_path()),
        ]
        if mark is not None:
            argv += ["--mark", mark]
        return argv

    def _serial(self, *, forced: bool) -> ScreenText:
        """Read the serial log. Forced: always a result (empty text is a quiet log). Auto: empty is "not yet"."""
        log = self.serial_log
        if not log.is_file():
            raise TextEngineError(f"no serial log at {log}; the guest has not been started in this state directory")
        command = self._serial_command(forced)
        if self.since_mark is None and self._implicit_mark:
            # A wait sees only text written after it began: the mark is taken once, before the first read.
            self.since_mark = self.take_mark(command)
        try:
            result = self.runner(
                self.serial_argv(command, self.since_mark),
                self.environ,
                bounded_timeout(VMSCREEN_TIMEOUT_SECONDS, self._remaining()),
            )
        except OSError as exc:
            raise TextReadError(f"cannot run {' '.join(command)}: {exc}") from exc
        code = result.returncode
        if code == 0:
            try:
                data = json.loads(result.stdout)
            except ValueError as exc:
                raise TextReadError(f"vmscreen printed output that is not JSON: {exc}") from exc
            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise TextReadError("vmscreen JSON has no text field")
            self._worked.add("serial")
            text = (
                redact_marked_serial_text(
                    data["text"],
                    serial_log=log,
                    mark=self.since_mark,
                    cache=self._marked_serial_redaction_cache,
                )
                if self.since_mark is not None
                else redact_first_boot_root_password(data["text"])
            )
            shot = ScreenText(text, "serial", data.get("exact", "stream"))
            if not shot.text.strip() and not forced:
                raise TextNotApplicable("the serial log has no text yet")
            return shot
        detail = _short(_json_error(result.stdout) or result.stderr or result.stdout or "no output")
        if code == 4:
            if self.since_mark is not None and _stale_mark(result.stdout, result.stderr):
                # A mark that can never apply again: fail closed, never "does not apply".
                raise TextEngineError(STALE_MARK_MESSAGE)
            self._worked.add("serial")
            raise TextNotApplicable("vmscreen: the serial source does not apply")
        if code == 5:
            raise TextReadError(f"vmscreen QMP problem: {detail}")
        if code == 3:
            raise TextReadError(f"vmscreen timed out: {detail}")
        if code == 2:
            raise TextEngineError(f"vmscreen rejected the arguments of the VM tool (exit 2): {detail}")
        if "serial" not in self._worked:
            raise TextEngineError(f"vmscreen serial read failed (exit {code}) before it ever worked: {detail}")
        raise TextReadError(f"vmscreen serial read failed (exit {code}): {detail}")

    # -- OCR ---------------------------------------------------------------

    def _ocr(self) -> ScreenText:
        if self.which("pwmcp") is None:
            raise TextEngineError(f"OCR needs the pwmcp command, which is not on PATH; {OCR_HINT}")
        png = self.state_dir / OCR_TEMP_FILENAME
        if png.exists() or png.is_symlink():
            raise TextReadError(
                f"refusing to overwrite existing OCR screendump {png}; another reader may be "
                f"running on this guest, and if none is running the file is stale and may be deleted: {png}"
            )
        try:
            self.qmp_call(
                self.qmp_socket,
                "screendump",
                {"filename": f"{QEMU_STATE_DIR}/{OCR_TEMP_FILENAME}", "format": "png"},
                bounded_timeout(self.qmp_timeout, self._remaining()),
            )
            try:
                size = png.stat().st_size
            except OSError as exc:
                raise TextReadError(f"QEMU did not create the OCR screendump {png}: {exc}") from exc
            if size == 0:
                raise TextReadError(f"the OCR screendump {png} is empty")
            try:
                result = self.runner(
                    ["pwmcp", "ocr", "--image", str(png), "--json"],
                    self.environ,
                    bounded_timeout(PWMCP_TIMEOUT_SECONDS, self._remaining()),
                )
            except OSError as exc:
                raise TextEngineError(f"cannot run pwmcp: {exc}; {OCR_HINT}") from exc
        finally:
            png.unlink(missing_ok=True)
        if result.returncode != 0:
            message = _short(result.stderr or result.stdout or "no output")
            text = f"pwmcp ocr failed (exit {result.returncode}): {message}; {OCR_HINT}"
            if result.returncode == 2 or "ocr" not in self._worked:
                raise TextEngineError(text)
            raise TextReadError(text)
        try:
            data = json.loads(result.stdout)
        except ValueError as exc:
            raise TextReadError(f"pwmcp ocr printed output that is not JSON: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("text"), str):
            raise TextReadError("pwmcp ocr JSON has no text field")
        self._worked.add("ocr")
        return ScreenText(data["text"], "ocr", None)


class _VmscreenUnavailable(Exception):
    """vmscreen cannot be started at all (internal; becomes a note in auto, an error otherwise)."""


STALE_MARK_MESSAGE = (
    "the serial log was truncated or replaced since the mark was taken; the mark no longer applies "
    "(take a new one with `console mark`)"
)


def recorded_serial_console(state_dir: Path) -> bool:
    """Whether ``runner.json`` records that the guest was started with ``--serial-console``.

    No file, unreadable JSON, a missing key or anything but ``true`` means no: ``auto`` then never
    uses the serial log (QEMU writes it for every guest, so its existence proves nothing).
    """
    try:
        data = json.loads((Path(state_dir) / "runner.json").read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("serial_console") is True


def _stale_mark(stdout: str, stderr: str) -> bool:
    """Does vmscreen's exit-4 output say the log was truncated or replaced since the mark?"""
    text = stdout + "\n" + stderr
    return "truncated or replaced" in text or "truncated or rotated" in text


def _json_error(stdout: str) -> str:
    try:
        data = json.loads(stdout)
    except ValueError:
        return ""
    if isinstance(data, dict) and isinstance(data.get("error"), str):
        return data["error"]
    return ""


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def format_exact(exact: Any) -> str:
    if exact is None:
        return "n/a"
    if exact is True:
        return "true"
    return str(exact)


def report_error(message: str, *, as_json: bool) -> int:
    """One `vm-lab:` line on stderr (and with --json one error object on stdout); returns exit 1."""
    print(f"vm-lab: {message}", file=sys.stderr, flush=True)
    if as_json:
        print(json.dumps({"result": "error", "error": message}, ensure_ascii=False), flush=True)
    return EXIT_ERROR


# -- console mark ----------------------------------------------------------


def run_mark(reader: ScreenReader) -> int:
    """Print the mark token of the serial log's current end (one line, nothing else on stdout)."""
    print(reader.take_mark(), flush=True)
    return EXIT_MATCHED


# -- console text ----------------------------------------------------------


def run_text(reader: ScreenReader, *, as_json: bool) -> int:
    """Print the current screen text once."""
    try:
        shot = reader.read()
    except TextNotApplicable as exc:
        raise TextEngineError(str(exc)) from None
    if as_json:
        print(json.dumps({"text": shot.text, "engine": shot.engine, "exact": shot.exact}, ensure_ascii=False), flush=True)
    else:
        sys.stdout.write(shot.text if shot.text.endswith("\n") else shot.text + "\n")
        sys.stdout.flush()
        print(f"vm-lab: engine={shot.engine} exact={format_exact(shot.exact)}", file=sys.stderr, flush=True)
    return EXIT_MATCHED


# -- console wait-for-text -----------------------------------------------------


def loop_count_argument(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be an integer >= {MIN_LOOP_COUNT}") from None
    if number < MIN_LOOP_COUNT:
        raise argparse.ArgumentTypeError(f"must be an integer >= {MIN_LOOP_COUNT}")
    return number


@dataclass(frozen=True)
class WaitSpec:
    pattern: re.Pattern[str]
    pattern_text: str
    fail_patterns: tuple[re.Pattern[str], ...]
    loop_pattern: re.Pattern[str] | None
    loop_count: int
    timeout: float
    interval: float
    as_json: bool


def _compile(text: str, what: str, *, literal: bool = False) -> re.Pattern[str]:
    if text == "":
        raise TextUsageError(f"{what} must not be empty")
    try:
        return re.compile(re.escape(text) if literal else text, re.MULTILINE)
    except re.error as exc:
        raise TextUsageError(f"{what} is not a valid regular expression: {exc}") from exc


def _positive_finite(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise TextUsageError(f"{what} must be a finite number greater than zero")
    return float(value)


def wait_spec(args: Any) -> WaitSpec:
    """Validate the wait-for-text arguments; nothing connects before this passes."""
    pattern = _compile(args.pattern, "PATTERN", literal=bool(args.literal))
    fail_patterns = tuple(_compile(item, "--fail-pattern") for item in (args.fail_pattern or ()))
    loop_pattern = None
    if args.loop_pattern is not None:
        loop_pattern = _compile(args.loop_pattern, "--loop-pattern")
    if args.loop_count is not None and loop_pattern is None:
        raise TextUsageError("--loop-count needs --loop-pattern")
    loop_count = DEFAULT_LOOP_COUNT if args.loop_count is None else args.loop_count
    if isinstance(loop_count, bool) or not isinstance(loop_count, int) or loop_count < MIN_LOOP_COUNT:
        raise TextUsageError(f"--loop-count must be an integer >= {MIN_LOOP_COUNT}")
    return WaitSpec(
        pattern=pattern,
        pattern_text=args.pattern,
        fail_patterns=fail_patterns,
        loop_pattern=loop_pattern,
        loop_count=loop_count,
        timeout=_positive_finite(args.timeout, "--timeout"),
        interval=_positive_finite(args.interval, "--interval"),
        as_json=bool(args.json),
    )


def matching_lines(text: str, match: re.Match[str]) -> str:
    """The whole line(s) of ``text`` that the match touches."""
    start = text.rfind("\n", 0, match.start()) + 1
    last = max(match.end() - 1, match.start())
    end = text.find("\n", last)
    return text[start : len(text) if end == -1 else end]


@dataclass
class WaitOutcome:
    result: str  # matched | timeout | failed | boot-loop | error
    exit_code: int
    pattern: str
    matched_text: str | None
    loop_count: int
    last_text: str
    elapsed_s: float
    engine: str | None
    exact: Any
    error: str | None = None


def wait_loop(
    spec: WaitSpec,
    read: Callable[[float], ScreenText],
    *,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> WaitOutcome:
    """Poll the screen. Per poll: read, PATTERN, fail patterns, loop counter, timeout, sleep.

    ``read(budget)`` gets the seconds left to the deadline.

    ``clock`` and ``sleep`` default to ``time.monotonic`` and ``time.sleep``, resolved at call time.
    """
    clock = time.monotonic if clock is None else clock
    sleep = time.sleep if sleep is None else sleep
    start = clock()
    loops = 0
    loop_visible = False
    failures = 0
    last_text = ""
    last_engine: str | None = None
    last_exact: Any = None
    last_error = ""

    def outcome(result: str, code: int, pattern: str, matched: str | None, error: str | None = None) -> WaitOutcome:
        return WaitOutcome(
            result=result,
            exit_code=code,
            pattern=pattern,
            matched_text=matched,
            loop_count=loops,
            last_text=last_text,
            elapsed_s=round(clock() - start, 3),
            engine=last_engine,
            exact=last_exact,
            error=error,
        )

    while True:
        shot: ScreenText | None = None
        try:
            # Every external call of this read is bounded by the time left to the deadline.
            shot = read(spec.timeout - (clock() - start))
        except TextNotApplicable as exc:
            # A forced vmscreen on a screen it cannot read: no text, keep polling (not a failure).
            # Only a successfully read screen moves the loop state, so it stays as it was.
            last_error, failures = str(exc), 0
        except TOLERATED_CALL_ERRORS as exc:
            failures += 1
            last_error = str(exc) or type(exc).__name__
            if failures >= MAX_CONSECUTIVE_READ_FAILURES:
                return outcome(
                    "error",
                    EXIT_ERROR,
                    spec.pattern_text,
                    None,
                    f"{MAX_CONSECUTIVE_READ_FAILURES} consecutive screen reads failed: {last_error}",
                )
        else:
            failures, last_error = 0, ""
            last_text, last_engine, last_exact = shot.text, shot.engine, shot.exact

        if shot is not None:
            text = shot.text
            found = spec.pattern.search(text)
            if found:
                return outcome("matched", EXIT_MATCHED, spec.pattern_text, matching_lines(text, found))
            for fail in spec.fail_patterns:
                hit = fail.search(text)
                if hit:
                    return outcome("failed", EXIT_FAIL_PATTERN, fail.pattern, matching_lines(text, hit))
            if spec.loop_pattern is not None:
                seen = spec.loop_pattern.search(text)
                if seen and not loop_visible:
                    loops += 1
                loop_visible = bool(seen)
                if seen and loops >= spec.loop_count:
                    return outcome("boot-loop", EXIT_BOOT_LOOP, spec.loop_pattern.pattern, matching_lines(text, seen))

        remaining = spec.timeout - (clock() - start)
        if remaining <= 0:
            return outcome("timeout", EXIT_TIMEOUT, spec.pattern_text, None, last_error or None)
        sleep(min(spec.interval, remaining))


def report_outcome(spec: WaitSpec, out: WaitOutcome) -> int:
    """Print the outcome in the documented form and return its exit code."""
    if out.result == "error":
        return report_error(out.error or "error", as_json=spec.as_json)
    if spec.as_json:
        print(
            json.dumps(
                {
                    "result": out.result,
                    "engine": out.engine,
                    "exact": out.exact,
                    "elapsed_s": out.elapsed_s,
                    "pattern": out.pattern,
                    "matched_text": out.matched_text,
                    "loop_count": out.loop_count,
                    "last_text": out.last_text,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    elif out.result == "matched":
        print(out.matched_text, flush=True)
    if out.result == "matched":
        return out.exit_code
    reason = {
        "timeout": f"timeout after {out.elapsed_s:g}s: no screen matched {out.pattern!r}",
        "failed": f"fail pattern {out.pattern!r} matched after {out.elapsed_s:g}s",
        "boot-loop": f"boot loop: {out.pattern!r} appeared {out.loop_count} times in {out.elapsed_s:g}s",
    }[out.result]
    if out.result == "timeout" and out.error:
        reason += f" (last note: {out.error})"
    print(f"vm-lab: {reason}", file=sys.stderr, flush=True)
    if not spec.as_json:
        print(out.last_text, file=sys.stderr, flush=True)
    return out.exit_code


def run_wait(
    spec: WaitSpec,
    reader: ScreenReader,
    *,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    return report_outcome(spec, wait_loop(spec, reader.read, clock=clock, sleep=sleep))
