#!/usr/bin/env python3
"""``ctl decisions`` — the decision file's lifecycle, EXECUTED at the controller's request (AGC-60).

WHY THIS EXISTS. `ctl compact` rotates STATE.md losslessly by whole section and REFUSES to rotate a
section that declares a decision, sending it to DECISIONS.md first. That is the right call — a
decision outlives STATE — and it left a hole nobody designed: the one file the tool deliberately
makes non-rotatable was the one file with no lifecycle at all. resume-read.sh prints it whole in
HEAD mode, so a file past its cap silently loses the OLDEST entry's tail (measured on ciu:
DEC-001 cut to 129 B of 2,664), and the only remedy the tree offered was hygiene D1's prose
"move entries with implemented-in/revoked to DECISIONS-archive.md" — a file nothing read.

WHAT THE OPERATOR ASKED FOR (verbatim, 2026-12-16):

  "controller persistence files need to be archived or pruned, but in smart way through the
   controller itself ... deciding on its content needs to be done by controller ... let agctl make
   suggestions and review the process instructions and the corresponding mechanical support."

  "... and the right time to do controller-based archiving/pruning/moving things from persistence
   files is pre-compaction, the most information is present to decide how to treat/handle what is
   in the files. limits are advisory of course, a controller might really need to keep more. only
   mechanical smart support, e.g. via linting, maybe agctl would provide verbs/options to modify
   the files on behalf of the agent."

THE FOUR CONSTRAINTS THIS CODE OBEYS, each a consequence of those two messages:

  1. NO SIZE-TRIGGERED PRUNER. This module never acts on a byte count. The trigger is the
     pre-compaction boundary, where `ctl compact` calls `report()` in its PLANNING half, and the
     controller's own judgement decides what moves. Size is reported as a symptom, never a reason.
  2. THE CAP IS ADVISORY. `RESUME_READ_CAP_DECISION_FILE` is read from `.env.controller` and
     reported; it is never a refusal and never a reason to drop an entry ("a controller might
     really need to keep more").
  3. THE CONTROLLER DECIDES, THE VERB EXECUTES. `archive <ID>` performs exactly one disposition
     for exactly one entry the controller named. There is no bulk form and no `--retired` mode:
     a verb that picks its own entrants is a pruner wearing a verb's clothes.
  4. THE ARCHIVE IS NOT ON THE RESUME PATH. resume-read.sh does not print DECISIONS-archive.md and
     gains no reader here: a successor pays for closed decisions forever if it does. The live
     entry keeps the rule and a pointer for the fold case; readers follow the pointer by hand.

THE FOUR DISPOSITIONS, classified only from facts the file already carries:

  retire          the entry retired ITSELF: an `implemented-in:` / `revoked:` / `superseded-by:`
                  LINE, or a `status:` of revoked / superseded-by / implemented-in / implemented /
                  done. `archive <ID>` rotates it whole.
  fold-candidate  the body names a TRACKED path that exists, so the durable knowledge may already
                  live in a product doc. `fold <ID> --rule-file PATH` replaces the live entry with
                  the controller-supplied shortened rule plus a pointer, archiving the exact
                  original entry text in DECISIONS-archive.md. Only the CONTROLLER decides: the
                  verb never writes the rule text itself.
  folded          an entry that ALREADY carries a fold pointer: the shortened rule is live and the
                  exact original text is in the archive the pointer names. Folding is not retiring,
                  so `archive` does not rotate it.
  keep            everything else, INCLUDING every entry that is merely old. Age is never a
                  disposition (DEC-001 §3.2): a still-binding entry stays where it is.

Exit codes: 0 the report was printed / the entry was rotated or folded · 2 a refusal (bad arguments,
a name that leaves the state dir, an unknown or ambiguous id, an entry that is not the required
class, the last entry, a missing or empty rule file) — and a refusal touches nothing, both files
byte-identical.

Usage:
    ctl decisions [--state-dir DIR] [--decisions NAME] [--archive NAME] [--repo DIR] [--defaults PATH]
    ctl decisions archive <ID> --state-dir DIR [...]
    ctl decisions fold <ID> --state-dir DIR --rule-file PATH [...]
    ctl decisions declare --state-dir DIR [--decisions NAME] [--order ascending|descending]
                              [--remove-front-matter]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
VERB = "ctl decisions"

# The live names. Overridable by the caller (`--decisions`, `--archive`) because a test's subject
# must be a SEAM: a witness that hard-codes the real file judges that file, and its mutant survives
# while the test stays green.
DECISION_FILE = "DECISIONS.md"
DECISION_ARCHIVE = "DECISIONS-archive.md"

# THE ENTRY PARSER IS ctl-hygiene.sh's, character for character (its Python block at `:186-225`):
# `decision_entry`, `STATUS_LINE`, `KEY_LINE`, `ENTRY_DATE` and the retired-status vocabulary.
# Two parsers that disagree about what an entry is would report different files as over-share,
# and tests/test-ctl-decisions.py asserts these literals still match the shell file's.
ENTRY_HEADING = re.compile(r"^## ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\b", re.MULTILINE)
STATUS_LINE = re.compile(r"^\s*(?:\*\*)?status(?:\*\*)?\s*[:=]\s*(?:\*\*)?\[?([A-Za-z-]+)\]?")
KEY_LINE = re.compile(r"^\s*(?:\*\*)?(implemented[- ]in|revoked|superseded[- ]by)(?:\*\*)?\s*[:=]\s*(\S)", re.I)
ENTRY_DATE = re.compile(r"\b(20[0-9]{2}-[01][0-9]-[0-3][0-9])\b")
# `status:` and the retire KEY LINE are SEPARATE facts on purpose (ctl-hygiene.sh:196-204):
# `status: binding` beside `implemented-in: X` is the commonest real shape, and one field cannot
# hold both. This tuple is D2's vocabulary, not a second opinion.
RETIRED_STATUSES = ("revoked", "superseded-by", "implemented-in", "implemented", "done")

# A path-ish token: at least one `/`. Trailing punctuation is trimmed, absolute paths, `..`,
# and tokens immediately preceded by `://` (a URL is not a repository path) are skipped.
PATH_TOKEN = re.compile(r"[A-Za-z0-9_.+-]*(?:/[A-Za-z0-9_.+-]+)+")

# THE POINTER LINE. One line at the very top of the live file, mirroring STATE rotation's pointer
# (`ctl-compact.py` append_state_section): it says what moved, where it went, when, and — because
# the question came up — that the archive is not printed on the resume path. It is re-WRITTEN on
# every rotation and accumulates the ids, so the live file carries one line, not a growing stack.
POINTER_TEMPLATE = (
    "# Decisions above this line were rotated to {archive} by {verb} at {at} "
    "(exact text, in order; resume-read.sh does not print the archive). Moved: {ids}.\n"
)
POINTER_RE = re.compile(
    r"^# Decisions above this line were rotated to [^ ]+ by ctl decisions at [^ ]+ "
    r"\([^\n]*\)\. Moved: (?P<ids>[^\n]*?)\.\n"
)

# THE FOLD POINTER LINE. It sits INSIDE the folded entry (after the heading, metadata and the
# controller-supplied rule) and names where the exact original text went. It is NOT the rotation
# pointer above: rotation REMOVES a retired entry whole from the live file, while folding REPLACES
# a fold-candidate entry with the rule the controller wrote and keeps it live. `classify()`
# recognises this line so a folded entry is reported `folded` and never as a fold-candidate again.
FOLD_POINTER_TEMPLATE = (
    "Pointer: folded to {archive} by {verb} at {at} "
    "(the exact original entry text is in {archive}; resume-read.sh does not print the archive).\n"
)
FOLD_POINTER_RE = re.compile(
    r"^Pointer: folded to .+? by ctl decisions at \S+ "
    r"\(the exact original entry text is in .+?; resume-read\.sh does not print the archive\)\.\r?\n",
    re.MULTILINE,
)

# ── the sibling module this verb OWES its primitives to ──────────────────────────────────────────
# Refusal / write_atomic / now_utc are ctl-compact.py's, not copies: a second definition of
# "atomic write" or of the refusal contract would drift, and `ctl compact`'s `except Refusal` in
# main() would stop catching a decision refusal if the two classes were different objects. The
# registry key is how ONE object serves both loads: ctl-compact.py registers the executing module
# under this name at its own import, so a load from either side finds it instead of re-executing
# the file (a second copy would define a second `Refusal`).
SHARED_MODULE_NAME = "ctl_compact_helpers"


def _load(name: str, filename: str) -> Any:
    """Load a sibling by PATH: the controller's verbs are hyphenated, not importable names."""
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise SystemExit(f"{VERB}: cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    # REGISTERED BEFORE EXECUTION, which is what the import machinery itself does. A loaded file
    # needs its own `sys.modules[__name__]` while it executes: ctl-compact.py publishes itself
    # under SHARED_MODULE_NAME at import time so the two directions of this load meet at ONE
    # object, and without this line that lookup raises KeyError and the verb dies before main().
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # A load that failed is not a module: leaving the half-initialised object registered
        # would hand the next caller a module missing every name defined after the failure.
        sys.modules.pop(name, None)
        raise
    return module


def _compact() -> Any:
    registered = sys.modules.get(SHARED_MODULE_NAME)
    if registered is not None:
        return registered
    module = _load(SHARED_MODULE_NAME, "ctl-compact.py")
    sys.modules[SHARED_MODULE_NAME] = module
    return module


_ctl_compact = _compact()
Refusal = _ctl_compact.Refusal
write_atomic = _ctl_compact.write_atomic
now_utc = _ctl_compact.now_utc

# DEC-018 / DECISION-state-front-matter-20261225: the DECISIONS front-matter WRITER (CTL-233). The
# block renderer/parser live ONCE in ctl-compact.py beside the STATE block; this verb is the
# decision file's lifecycle owner, so `declare` is its home (`ctl state edit` stays STATE-only).
render_decisions_front_matter = _ctl_compact.render_decisions_front_matter
parse_front_matter = _ctl_compact.parse_front_matter
body_without_front_matter = _ctl_compact.body_without_front_matter
compose_with_front_matter = _ctl_compact.compose_with_front_matter
FRONT_MATTER_KEY_RE = _ctl_compact.FRONT_MATTER_KEY_RE
FRONT_MATTER_LIMIT = _ctl_compact.FRONT_MATTER_LIMIT
# The ONLY two values `decisions-order` may declare (the reader refuses any other).
DECISIONS_ORDER_VALUES = ("ascending", "descending")
DECISIONS_ORDER_VALUES_TEXT = ("ascending (newest decision LAST) or descending (newest decision FIRST)")


def decisions_front_matter(text: str, where: Any) -> dict[str, Any]:
    """Validated DECISIONS front-matter for a WRITER (raises Refusal naming the file on a bad block).

    A block that is absent is returned as-is (`present: False`); a block that is present must be a
    DECISIONS block, closed, within the 2 KB limit, and declare one of the two valid orders.
    """
    fm = parse_front_matter(text)
    if not fm["present"]:
        return fm
    if fm["title"] != "DECISIONS":
        raise Refusal(f"{where}: the block at the top is a {fm['title']} front-matter, not a "
                      "DECISIONS front-matter")
    if fm["unclosed"]:
        raise Refusal(f"{where}: the DECISIONS front-matter block has no closing '# ──…' rule line")
    if fm["too_long"]:
        raise Refusal(f"{where}: the DECISIONS front-matter block must fit the first "
                      f"{FRONT_MATTER_LIMIT} bytes")
    order = fm["order_raw"]
    if not fm["has_order_key"] or order not in DECISIONS_ORDER_VALUES:
        raise Refusal(f"{where}: decisions-order {order!r} is not valid; the only valid values are "
                      f"{DECISIONS_ORDER_VALUES_TEXT}")
    return fm


def declare_front_matter(decisions: Path, order: str | None = None, *,
                         remove: bool = False) -> dict[str, Any]:
    """Declare (or re-declare, or roll back) the DECISIONS front-matter block (CTL-233, DEC-018).

    - add: a blockless file gets `render_decisions_front_matter(order)` at offset 0, composed the
      STATE way (block + one blank line + original body), so `--remove-front-matter` returns the
      original bytes exactly.
    - re-declare: a block present with a different order has ONLY its `decisions-order` line
      rewritten; every other byte of the block (header, terminator, padding) stays identical.
    - remove: the block and the one blank line it owns are dropped; content bytes stay untouched.
    Writes atomically and returns a receipt; every refusal happens before the write.
    """
    if order is not None and remove:
        raise Refusal("--order and --remove-front-matter are two different declarations; name only one")
    if order is not None and order not in DECISIONS_ORDER_VALUES:
        raise Refusal(f"--order {order!r} is not one of the two valid values: "
                      f"{DECISIONS_ORDER_VALUES_TEXT}")
    try:
        text = decisions.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Refusal(f"there is no decision file at {decisions}; nothing to declare") from None
    except OSError as error:
        raise Refusal(f"cannot read {decisions}: {error}") from error
    fm = decisions_front_matter(text, decisions)
    if remove:
        if not fm["present"]:
            raise Refusal(f"{decisions} has no front-matter block to remove")
        declared_order = fm["order_raw"]
        new_text = body_without_front_matter(text, fm)
        write_atomic(decisions, new_text)
        return {"schema": "agctl-decisions-declare/1", "action": "removed",
                "decisions_path": str(decisions), "order": declared_order,
                "removed_block": fm["block"],
                "receipt": f"front-matter: removed (decisions-order: {declared_order})"}
    if order is None:
        raise Refusal(f"declare needs --order {DECISIONS_ORDER_VALUES_TEXT} or "
                      "--remove-front-matter")
    if not fm["present"]:
        block = render_decisions_front_matter(order)
        new_text = compose_with_front_matter(block, text)
        write_atomic(decisions, new_text)
        return {"schema": "agctl-decisions-declare/1", "action": "added",
                "decisions_path": str(decisions), "order": order, "block": block,
                "receipt": block.rstrip("\n")}
    if fm["order_raw"] == order:
        raise Refusal(f"{decisions} already declares decisions-order: {order}; nothing to do")
    block_lines = fm["block"].splitlines(keepends=True)
    canonical = render_decisions_front_matter(order).splitlines()[1]
    replaced = False
    for index, raw_line in enumerate(block_lines):
        line = raw_line.rstrip("\r\n")
        found = FRONT_MATTER_KEY_RE.match(line)
        if found and found.group(1) == "decisions-order":
            ending = raw_line[len(line):]
            block_lines[index] = canonical + ending
            replaced = True
            break
    if not replaced:
        raise Refusal(f"{decisions}: the DECISIONS front-matter block carries no decisions-order "
                      "line to rewrite")
    new_text = "".join(block_lines) + text[fm["end"]:]
    recheck = decisions_front_matter(new_text, decisions)
    new_block = recheck["block"]
    write_atomic(decisions, new_text)
    return {"schema": "agctl-decisions-declare/1", "action": "redeclared",
            "decisions_path": str(decisions), "order": order, "block": new_block,
            "receipt": new_block.rstrip("\n")}

# The reader's cap, and the ONLY place this key is read. It is not folded into ctl-compact.py's
# read_caps(): that function is the compact verb's own required set, and a key added there would
# make every relaunch and every compact REFUSE when the file lacks it — which for an advisory cap
# is exactly the hard boundary the operator forbade.
DECISION_CAP_KEY = "RESUME_READ_CAP_DECISION_FILE"


class Entry:
    """One `## <ID>` entry, its exact byte span and the facts its own lines carry."""

    def __init__(self, entry_id: str, line: int, start: int, end: int, text: str,
                 status: str, retire_key: str, date: str | None) -> None:
        self.id = entry_id
        self.line = line
        self.start = start
        self.end = end
        self.text = text
        self.status = status
        self.retire_key = retire_key
        self.date = date

    @property
    def size(self) -> int:
        return len(self.text.encode())

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "line": self.line, "bytes": self.size,
                "status": self.status or None, "retire_key": self.retire_key or None,
                "date": self.date}


def parse_entries(text: str) -> list[Entry]:
    """Every `## <ID>` entry, whole: from its heading to the line before the NEXT entry heading.

    The span rule is ctl-hygiene.sh's: a `## Something` line that carries no id does NOT start an
    entry, so it stays inside the entry above it (that is how the shell parser attributes bytes,
    and two parsers disagreeing about an entry's extent is how one tool rotates text the other
    calls part of a neighbour). Newest-first is the file's convention; this parser indexes by
    regex order and never assumes a direction.
    """
    starts: list[tuple[str, int, int]] = []
    offset = 0
    for number, raw in enumerate(text.splitlines(keepends=True), start=1):
        found = ENTRY_HEADING.match(raw)
        if found:
            starts.append((found.group(1), offset, number))
        offset += len(raw)
    entries: list[Entry] = []
    for index, (entry_id, start, number) in enumerate(starts):
        end = starts[index + 1][1] if index + 1 < len(starts) else len(text)
        body = text[start:end]
        status, retire_key, date = "", "", None
        for line in body.splitlines(keepends=True):
            found = STATUS_LINE.match(line)
            if found and not status:
                status = found.group(1).lower()
            found = KEY_LINE.match(line)
            if found and not retire_key:
                retire_key = found.group(1).lower().replace(" ", "-")
            found = ENTRY_DATE.search(line)
            if found and date is None:
                date = found.group(1)
        entries.append(Entry(entry_id, number, start, end, body, status, retire_key, date))
    return entries


def named_paths(text: str) -> list[str]:
    """The repository-path-shaped tokens in an entry body, deduplicated and in order."""
    found: list[str] = []
    for match in PATH_TOKEN.finditer(text):
        token = match.group(0).rstrip(".,;:)`")
        if not token or token.startswith("/") or ".." in token or token in found:
            continue
        if text[max(0, match.start() - 3):match.start()].endswith("://"):
            continue
        found.append(token)
    return found


def tracked_checker(repo: Path | None) -> tuple[Callable[[str], bool], str]:
    """(predicate over the repository's TRACKED files, the source that predicate came from).

    The absence is NOT reported as emptiness: the second element names either the `git ls-files`
    root that was read or the reason no list could be had, and `report()` carries it as
    `fold_source`. A decision file outside a repository therefore reports every entry `keep`
    beside a fold_source that says fold detection was UNAVAILABLE — never "the body names no
    tracked path", which is a different and false claim.
    """
    if repo is None:
        return (lambda path: False), "unavailable: no git repository was derived for this file"
    try:
        completed = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"],
                                   capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as error:
        return (lambda path: False), f"unavailable: `git ls-files` could not run at {repo}: {error}"
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip() or "no output"
        return (lambda path: False), f"unavailable: `git ls-files` failed at {repo}: {detail}"
    tracked = {name for name in completed.stdout.split("\0") if name}

    def is_tracked(path: str) -> bool:
        candidate = path[2:] if path.startswith("./") else path
        return candidate in tracked

    return is_tracked, f"git ls-files at {repo}"


def git_root(start: Path) -> Path | None:
    """The repository containing `start`, from git itself; None when there is none."""
    try:
        completed = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"],
                                   capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    top = completed.stdout.strip()
    return Path(top) if top else None


def classify(entry: Entry, tracked: Callable[[str], bool]) -> tuple[str, str]:
    """(disposition, reason) from the entry's OWN lines — never from age, never from the cap."""
    if entry.retire_key or entry.status in RETIRED_STATUSES:
        which = entry.retire_key or f"status: {entry.status}"
        return "retire", (
            f"{which} — the entry retired itself, so `{VERB} archive {entry.id}` may rotate it "
            f"whole into {DECISION_ARCHIVE} (the archive is not printed on the resume path)")
    if FOLD_POINTER_RE.search(entry.text):
        return "folded", (
            "the entry carries a fold pointer: the shortened rule is live and the exact original "
            "text is in the archive the pointer names; folding is not retiring, so `archive` does "
            "not rotate it")
    path = next((named for named in named_paths(entry.text) if tracked(named)), None)
    if path is not None:
        return "fold-candidate", (
            f"the body names the TRACKED path {path}; the durable knowledge may already live there "
            f"— `{VERB} fold {entry.id} --state-dir DIR --rule-file PATH` is the verb that shrinks "
            "it to the controller-supplied rule plus a pointer (exact original text archived); "
            "this report does not do it")
    return "keep", (
        "no implemented-in/revoked/superseded-by line and no tracked path in the body; the live "
        "entry stays where it is, and age alone is never a reason")


def read_decision_cap(config: Path) -> int:
    """`RESUME_READ_CAP_DECISION_FILE`, read from the committed defaults (or a controller.toml
    through the typed controller snapshot) ; never guessed."""
    if _ctl_compact._uses_snapshot(config):
        snap = _ctl_compact._snapshot(config)
        value = _ctl_compact._snapshot_value(snap, _ctl_compact.CAP_TOML[DECISION_CAP_KEY])
        if value is None:
            raise Refusal(f"{config} does not define {DECISION_CAP_KEY}; the decision cap cannot be guessed")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise Refusal(f"{config}: {DECISION_CAP_KEY} must be a non-negative integer (got {value!r})")
        return value
    try:
        lines = config.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise Refusal(f"cannot read the controller defaults {config}: {error}") from error
    for line in lines:
        match = re.match(r"^([A-Z_]+)=(\d+)$", line.strip())
        if match and match.group(1) == DECISION_CAP_KEY:
            return int(match.group(2))
    raise Refusal(f"{config} does not define {DECISION_CAP_KEY}; the decision cap cannot be guessed")


def report(decisions: Path, cap: int | None = None, *, repo: Path | None = None,
           archive: Path | None = None,
           tracked: Callable[[str], bool] | None = None,
           cap_note: str | None = None) -> dict[str, Any]:
    """The disposition report for ONE live decision file. READS ONLY — it never refuses, never writes.

    This is the shape `ctl compact` puts in its receipt (in the PLANNING half, before a byte
    changes) and the shape `ctl decisions` prints. Advisory by construction: `cap`, `bytes` and
    `within_cap` are measurements beside the dispositions, not thresholds that decide anything.
    `archive` is the rotation target the CALLER resolved (`--archive NAME`); absent, the shipped
    name is derived from the live file's directory and reported, never acted on here.
    """
    archive_target = archive if archive is not None else decisions.parent / DECISION_ARCHIVE
    text: str | None
    error: str | None = None
    try:
        text = decisions.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = None
    except OSError as failure:
        text, error = None, str(failure)
    if text is None:
        # No live file means no entry to classify: the fold source is NOT a failed `git` read, and
        # saying so keeps "nothing to fold" from reading as "no repository to check against".
        tracked, fold_source = (lambda path: False), "not evaluated: there is no live decision file"
    elif tracked is None:
        root = repo if repo is not None else git_root(decisions.parent)
        tracked, fold_source = tracked_checker(root)
        if root is None:
            fold_source = (f"unavailable: no git repository contains {decisions.parent}, so a "
                           "tracked path in an entry body cannot be verified here")
    else:
        fold_source = "injected predicate (the caller supplied the tracked-path test)"
    entries = parse_entries(text) if text is not None else []
    rows: list[dict[str, Any]] = []
    counts = {"retire": 0, "fold-candidate": 0, "folded": 0, "keep": 0}
    folded_ids: list[str] = []
    for entry in entries:
        disposition, reason = classify(entry, tracked)
        counts[disposition] += 1
        if disposition == "folded":
            folded_ids.append(entry.id)
        row = entry.as_dict()
        row["disposition"] = disposition
        row["reason"] = reason
        rows.append(row)
    size = len(text.encode()) if text is not None else 0
    return {
        "schema": "agctl-decisions/1",
        "decisions_path": str(decisions),
        "archive_path": str(archive_target),
        "present": text is not None,
        "error": error,
        "bytes": size,
        "cap": cap,
        "cap_note": cap_note,
        "within_cap": (size <= cap) if cap is not None else None,
        "advisory": (
            "the cap is a SYMPTOM, not a trigger: nothing here rotates on a byte count, a "
            "successor read has to fit, and a controller that needs to keep more may"),
        "fold_source": fold_source,
        "entries": rows,
        "counts": counts,
        "retire_ids": [row["id"] for row in rows if row["disposition"] == "retire"],
        "folded_ids": folded_ids,
    }


def archive_header(decisions: Path, at: str) -> str:
    """The archive's header, mirroring STATE rotation's (`ctl compact` append_state_section)."""
    return (
        f"\n\n# Rotated out of {decisions.name} by {VERB} at {at} "
        f"(the exact removed text follows, in order; resume-read.sh does not print this archive).\n\n"
    )


def plan_archive_entries(decisions: Path, archive: Path, entry_ids: list[str], *,
                         tracked: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Validate and simulate rotating `entry_ids` (in order) out of one read; WRITE NOTHING.

    Every refusal is decided here, BEFORE the first write, across ALL ids: if any id is unknown,
    ambiguous, not retire-class, or would leave the live file empty, the plan refuses and both
    files are byte-identical. Applying the plan (archives first, then live) is then a pure write.
    A single id is the `archive_entry` one-entry case; `ctl compact`'s `=== DECISIONS ===` section
    uses the same function for several ids, all-or-nothing.
    """
    try:
        text = decisions.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Refusal(f"there is no decision file at {decisions}; nothing to archive") from None
    except OSError as error:
        raise Refusal(f"cannot read {decisions}: {error}") from error
    if tracked is None:
        tracked, _ = tracked_checker(git_root(decisions.parent))
    # DEC-018 / CTL-233: a present front-matter block is the FILE'S first bytes and stays there
    # across every rotation; entry matching and the pointer operate on the BODY after the block,
    # and the archive never receives a block byte. A malformed block refuses naming the defect.
    decisions_front_matter(text, decisions)
    live_text = text
    archive_text: str | None = None
    steps: list[dict[str, Any]] = []
    for entry_id in entry_ids:
        fm = parse_front_matter(live_text)
        live_body = body_without_front_matter(live_text, fm)
        block = ""
        if fm["present"]:
            block = fm["block"]
            # `parse_front_matter`'s `end` consumes ONE blank line after the block when present;
            # compose emits block + one blank line (or CRLF), so the first bytes stay exact.
            if not block.endswith(("\n\n", "\r\n\r\n")):
                block += "\r\n" if block.endswith("\r\n") else "\n"
        entries = parse_entries(live_body)
        matches = [entry for entry in entries if entry.id == entry_id]
        if not matches:
            held = ", ".join(entry.id for entry in entries) or "no ids at all"
            raise Refusal(
                f"no entry {entry_id} in {decisions} (it holds: {held}); the id must be one the live "
                "file carries, and a verb that guesses which entry to rotate is a pruner")
        if len(matches) > 1:
            raise Refusal(
                f"{entry_id} appears {len(matches)} times in {decisions}; rotating one of two entries "
                "with the same id would leave the other looking like the record")
        entry = matches[0]
        disposition, reason = classify(entry, tracked)
        if disposition != "retire":
            raise Refusal(
                f"{entry_id} is not retire-class (disposition: {disposition} — {reason}). Only an entry "
                "that RETIRED ITSELF (an implemented-in:/revoked:/superseded-by: line, or a retired "
                "status) rotates, and nothing here rotates on a byte count: a still-binding decision "
                "stays live (DEC-001)")
        if len(entries) == 1:
            raise Refusal(
                f"{entry_id} is the only entry in {decisions}; rotating it would leave the live file "
                "with no decision in it, which a successor reads as 'none were ever made'")
        at = now_utc()
        remainder = live_body[:entry.start] + live_body[entry.end:]
        # CHRONOLOGICAL, and that is the point: the archive appends (`current + header + entry.text`),
        # so it is OLDEST FIRST, and the pointer says "exact text, in order" about the document it
        # names. Listing the ids in the order they were moved lets a reader match the line against the
        # archive without opening it; prepending the newest id instead put the pointer and its target
        # in opposite orders. Carried ids therefore come first, the entry being moved goes last.
        moved: list[str] = []
        previous = POINTER_RE.match(remainder)
        if previous is not None:
            # The pointer already there is REPLACED, not stacked: its ids are carried forward so the
            # live file keeps one line that names every entry this archive has taken.
            for carried in previous.group("ids").split(","):
                if carried.strip() and carried.strip() not in moved:
                    moved.append(carried.strip())
            remainder = remainder[previous.end():]
            while remainder.startswith("\n"):
                remainder = remainder[1:]
        if entry.id not in moved:
            moved.append(entry.id)
        # The remainder must stay a valid file: the entry text ends at the next entry's heading, so
        # nothing of a neighbour is cut, and the last entry's removal leaves a single trailing newline.
        body = remainder.rstrip("\n") + "\n" if remainder.strip() else ""
        pointer = POINTER_TEMPLATE.format(archive=archive.name, verb=VERB, at=at,
                                          ids=", ".join(moved))
        live_new = block + pointer + "\n" + body
        if archive_text is None:
            try:
                archive_text = archive.read_text(encoding="utf-8") if archive.exists() else ""
            except OSError as error:
                raise Refusal(f"cannot read the archive {archive}: {error}") from error
        archive_new = archive_text + archive_header(decisions, at) + entry.text
        steps.append({
            "schema": "agctl-decisions-archive/1",
            "at": at,
            "entry": entry.id,
            "disposition": disposition,
            "bytes": entry.size,
            "decisions_path": str(decisions),
            "decisions_bytes_before": len(live_text.encode()),
            "decisions_bytes": len(live_new.encode()),
            "archive_path": str(archive),
            "archive_bytes": len(archive_new.encode()),
            "pointer": pointer.rstrip("\n"),
            "moved": moved,
            "live_after": live_new,
        })
        live_text = live_new
        archive_text = archive_new
    return {
        "schema": "agctl-decisions-archive-plan/1",
        "decisions_path": str(decisions),
        "archive_path": str(archive),
        "steps": steps,
        "archive_text": archive_text if archive_text is not None else "",
        "live_text": live_text,
    }


def apply_archive_entries(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Write a plan from `plan_archive_entries`: archive first, then the live file."""
    steps = plan["steps"]
    if not steps:
        return []
    state = Path(plan["decisions_path"])
    archive = Path(plan["archive_path"])
    write_atomic(archive, plan["archive_text"])
    write_atomic(state, plan["live_text"])
    return [{key: value for key, value in step.items() if key != "live_after"} for step in steps]


def archive_entry(decisions: Path, archive: Path, entry_id: str, *,
                  tracked: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Rotate EXACTLY ONE named entry, whole, into the archive; leave a pointer in the live file.

    Every refusal is decided from a read, before the first write, so a refusal leaves BOTH files
    byte-identical (the guarantee the tests hold to a hash). The write order is the archive first,
    then the live file: if the second write fails, the live file still holds the entry and the
    archive holds a copy — a loud duplicate, never a silent loss.
    """
    plan = plan_archive_entries(decisions, archive, [entry_id], tracked=tracked)
    return apply_archive_entries(plan)[0]


# The metadata lines a fold keeps from the original entry: a `status:` line in the plain or the
# `- **status:** … · **date:** …` markdown shape real DECISIONS files use, and a bare date line.
# The controller supplies the RULE, not a re-authored decision header; copying these keeps the
# file's shape and the hygiene D2 date so a folded entry is not reported as undated.
FOLD_META_BOLD_STATUS = re.compile(r"^\s*(?:[-*]\s+)?\*\*status:?\*\*(?:\s|:|=|\(|$)", re.I)
FOLD_META_DATE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?date(?:\*\*)?\s*[:=]\s*\S", re.I)


def _fold_meta_lines(entry_text: str) -> str:
    """The entry heading plus its leading status/date metadata lines, copied verbatim."""
    lines = entry_text.splitlines(keepends=True)
    heading = lines[0] if lines else ""
    if heading and not heading.endswith(("\n", "\r\n")):
        heading += "\n"
    meta: list[str] = []
    seen_meta = False
    for line in lines[1:]:
        if KEY_LINE.match(line):
            break
        stripped = line.strip()
        is_meta = (STATUS_LINE.match(line) or FOLD_META_BOLD_STATUS.match(line)
                   or FOLD_META_DATE.match(line)
                   or (ENTRY_DATE.search(line)
                       and ENTRY_DATE.sub("", stripped).strip() in ("", "·")))
        if not stripped and not seen_meta:
            continue          # a blank line between the heading and its status/date metadata
        if not is_meta:
            break
        seen_meta = True
        meta.append(line)
    return heading + "".join(meta)


def _rule_body(rule_text: str) -> str:
    """Validate the controller-supplied rule; it must be non-empty and must not author a pointer."""
    if not rule_text.strip():
        raise Refusal(
            "the fold rule text is empty; the controller supplies the shortened rule by file, and "
            "an empty rule would leave a heading and a pointer with no decision in between")
    prose = rule_text.rstrip("\n")
    if not prose.endswith("\n"):
        prose += "\n"
    if FOLD_POINTER_RE.search(prose) or "Pointer: folded to " in prose:
        raise Refusal(
            "the fold rule text already carries a fold pointer line; the verb adds the pointer "
            "itself and the controller supplies the rule only")
    if ENTRY_HEADING.search(prose):
        raise Refusal(
            "the fold rule text starts another `## <ID>` entry heading; the rule is the body of "
            "one entry, not a second entry (that would change the file's entry count)")
    return prose


def plan_fold_entry(decisions: Path, archive: Path, entry_id: str, rule_text: str, *,
                    tracked: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Validate and simulate folding ONE fold-candidate entry; WRITE NOTHING.

    The live entry keeps its heading id + status/date metadata + the controller-supplied rule +
    a pointer line naming the archive. The FULL exact original entry text is appended to the
    archive (same archive file and same header convention as `archive`, one history readers find).
    Every refusal is decided here, before the first write: unknown id, ambiguous id, a `keep`
    entry (fold is only for fold-candidate), a `retire` entry (use `archive`), an already-folded
    entry, the only entry in the file, missing/empty rule text, a rule that carries an entry
    heading or pointer. A refusal leaves both files byte-identical.
    """
    try:
        text = decisions.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Refusal(f"there is no decision file at {decisions}; nothing to fold") from None
    except OSError as error:
        raise Refusal(f"cannot read {decisions}: {error}") from error
    if tracked is None:
        tracked, _ = tracked_checker(git_root(decisions.parent))
    decisions_front_matter(text, decisions)
    fm = parse_front_matter(text)
    live_body = body_without_front_matter(text, fm)
    block = ""
    if fm["present"]:
        block = fm["block"]
        if not block.endswith(("\n\n", "\r\n\r\n")):
            block += "\r\n" if block.endswith("\r\n") else "\n"
    entries = parse_entries(live_body)
    matches = [entry for entry in entries if entry.id == entry_id]
    if not matches:
        held = ", ".join(entry.id for entry in entries) or "no ids at all"
        raise Refusal(
            f"no entry {entry_id} in {decisions} (it holds: {held}); the id must be one the live "
            "file carries, and a verb that guesses which entry to fold is a pruner")
    if len(matches) > 1:
        raise Refusal(
            f"{entry_id} appears {len(matches)} times in {decisions}; folding one of two entries "
            "with the same id would leave the other looking like the record")
    entry = matches[0]
    disposition, reason = classify(entry, tracked)
    if disposition == "retire":
        raise Refusal(
            f"{entry_id} is retire-class (disposition: retire — {reason}); use `{VERB} archive "
            f"{entry_id}` to rotate it whole, not fold")
    if disposition == "folded":
        raise Refusal(
            f"{entry_id} is already folded (disposition: folded — {reason}); folding it again "
            "would replace a pointer with another pointer")
    if disposition != "fold-candidate":
        raise Refusal(
            f"{entry_id} is not fold-candidate (disposition: {disposition} — {reason}); folding is "
            "only for an entry whose body names a TRACKED path (the durable knowledge may already "
            "live there). A still-binding entry that names no tracked path is `keep` and stays live "
            "(DEC-001)")
    if len(entries) == 1:
        raise Refusal(
            f"{entry_id} is the only entry in {decisions}; folding it would leave the live file "
            "with no decision in it, which a successor reads as 'none were ever made'")
    prose = _rule_body(rule_text)
    at = now_utc()
    nl = "\r\n" if "\r\n" in entry.text else "\n"
    meta = _fold_meta_lines(entry.text).replace("\r\n", "\n").replace("\n", nl)
    if not meta.endswith(nl):
        meta += nl
    pointer = FOLD_POINTER_TEMPLATE.format(archive=archive.name, verb=VERB, at=at) \
        .replace("\n", nl)
    rule = prose.replace("\r\n", "\n").replace("\n", nl)
    # the shortened live entry: heading + status/date metadata + the controller's rule + pointer.
    # `entry.end` runs to the next `## ` heading (the parser's rule), so the replacement keeps the
    # entry span exact and never consumes a neighbour. Trailing blank lines between entries are
    # kept: the pointer line already ends in one newline, so any extra blank lines follow it.
    tail_newlines = entry.text[len(entry.text.rstrip("\n")):]
    trailing_blank = tail_newlines[1:] if len(tail_newlines) > 1 else ""
    replacement = meta + rule + pointer + trailing_blank
    live_new_body = live_body[:entry.start] + replacement + live_body[entry.end:]
    live_new = block + live_new_body
    # archive the exact original entry text, with the same header convention as `archive`
    try:
        archive_text = archive.read_text(encoding="utf-8") if archive.exists() else ""
    except OSError as error:
        raise Refusal(f"cannot read the archive {archive}: {error}") from error
    archive_new = archive_text + archive_header(decisions, at) + entry.text
    return {
        "schema": "agctl-decisions-fold-plan/1",
        "at": at,
        "entry": entry.id,
        "disposition": disposition,
        "bytes_before": entry.size,
        "bytes_after": len(replacement.encode()),
        "decisions_path": str(decisions),
        "decisions_bytes_before": len(text.encode()),
        "decisions_bytes": len(live_new.encode()),
        "archive_path": str(archive),
        "archive_bytes": len(archive_new.encode()),
        "pointer": pointer.rstrip("\r\n"),
        "rule": prose.rstrip("\n"),
        "decisions_text": live_new,
        "archive_text": archive_new,
    }


def apply_fold_entry(plan: dict[str, Any]) -> dict[str, Any]:
    """Write a fold plan: archive first, then the live file (the same order as `archive`)."""
    state = Path(plan["decisions_path"])
    archive = Path(plan["archive_path"])
    write_atomic(archive, plan["archive_text"])
    write_atomic(state, plan["decisions_text"])
    return {key: value for key, value in plan.items()
            if key not in ("decisions_text", "archive_text")}


def fold_entry(decisions: Path, archive: Path, entry_id: str, rule_text: str, *,
               tracked: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """Fold EXACTLY ONE fold-candidate entry to rule + pointer, archiving the whole original."""
    plan = plan_fold_entry(decisions, archive, entry_id, rule_text, tracked=tracked)
    return apply_fold_entry(plan)


def resolve_targets(state_dir: Path, names: dict[str, str]) -> dict[str, Path]:
    """Resolve the two names; prove containment AND distinctness (the guard ctl-compact.py:609 owns).

    Mirrored, not copied wholesale, because ctl-compact.py's own resolver is fixed to the SIX
    names that verb writes (`WRITE_TARGETS`) and cannot be handed a seventh. The rule is the same
    one and the refusal text says the same thing: a name is a file name within the state dir, not a
    path — an absolute name, a `..` component or a symlink leaves it.
    """
    root = state_dir.resolve()
    resolved: dict[str, Path] = {}
    for field_name, name in names.items():
        target = (state_dir / name).resolve()
        if target == root or root not in target.parents:
            raise Refusal(
                f"--{field_name} {name!r} resolves to {target}, which is NOT inside the state "
                f"directory {root}; these names are file names within the state dir, not paths "
                "(an absolute name, a `..` component or a symlink leaves it)")
        resolved[field_name] = target
    if resolved["decisions"] == resolved["archive"]:
        raise Refusal(
            f"--decisions and --archive both resolve to {resolved['decisions']}; the live file and "
            "its archive are two files, or the rotation would overwrite the entry it moved")
    return resolved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=VERB,
        description="The decision file's life cycle: print the disposition report for one state "
                    "directory (KEEP / FOLD-CANDIDATE / FOLDED / RETIRE), rotate ONE named "
                    "retire-class entry whole into its archive, or fold ONE named fold-candidate "
                    "entry to the controller-supplied rule plus a pointer (exact original text "
                    "archived). The controller decides; this verb executes. The cap is advisory "
                    "and nothing acts on a byte count.",
    epilog="exit 0 the report was printed or the entry rotated/folded · 2 a refusal (nothing "
           "written). The archive is not printed by resume-read.sh: a successor reads the live "
           "file, which keeps a pointer naming what moved.")
    parser.add_argument("command", nargs="?", default="show",
                        choices=("show", "archive", "fold", "declare"),
                        help="show (default): print the report, write nothing · archive <ID>: "
                             "rotate that one retire-class entry · fold <ID> --rule-file PATH: "
                             "shrink that one fold-candidate entry to the controller-supplied rule "
                             "plus a pointer, archiving the whole original · declare: "
                             "write/rewrite/remove the DECISIONS front-matter block (decisions-order)")
    parser.add_argument("entry", nargs="?", default=None, metavar="ID",
                        help="the entry id `archive` rotates or `fold` folds (DEC-003); there is no "
                             "bulk form and no --retired: a verb that picks which entries move is a "
                             "pruner")
    parser.add_argument("--rule-file", default=None, metavar="PATH",
                        help="`fold` only: READ the shortened rule text from this file (or `-` for "
                             "stdin). The CONTROLLER authors the rule; the verb never writes "
                             "decision prose of its own")
    parser.add_argument("--order", choices=DECISIONS_ORDER_VALUES, metavar="ORDER",
                        help="the `declare` ordering the DECISIONS front-matter block carries: "
                             f"{DECISIONS_ORDER_VALUES_TEXT}. REQUIRED on a blockless file; "
                             "re-declares an existing block (same value = refusal, nothing to do)")
    parser.add_argument("--remove-front-matter", action="store_true",
                        help="`declare` rollback: remove the DECISIONS front-matter block and the "
                             "one blank line it owns; content bytes untouched")
    parser.add_argument("--state-dir", required=True, metavar="DIR",
                        help="the controller state directory holding the decision file")
    parser.add_argument("--decisions", default=DECISION_FILE, metavar="NAME",
                        help=f"live decision file within the state dir (default {DECISION_FILE})")
    parser.add_argument("--archive", default=DECISION_ARCHIVE, metavar="NAME",
                        help=f"rotation target within the state dir (default {DECISION_ARCHIVE})")
    parser.add_argument("--repo", default=None, metavar="DIR",
                        help="the repository to test tracked paths against (default: the one "
                             "containing the state dir, derived by git)")
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="the committed controller defaults the advisory cap comes from")
    return parser


def read_rule_text(path_value: str) -> str:
    """Read the controller-supplied rule: a file path, or `-` for stdin. Refuses missing/empty."""
    if path_value == "-":
        text = sys.stdin.read()
        label = "stdin"
    else:
        path = Path(path_value).expanduser()
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise Refusal(f"the rule file does not exist: {path}") from None
        except IsADirectoryError:
            raise Refusal(f"the rule file is a directory, not a file: {path}") from None
        except OSError as error:
            raise Refusal(f"cannot read the rule file {path}: {error}") from error
        label = str(path)
    if not text.strip():
        raise Refusal(f"the rule file {label} is empty; a fold needs the shortened rule text")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    state_dir = Path(args.state_dir).expanduser()
    try:
        if not state_dir.is_dir():
            raise Refusal(f"the state directory is not a directory: {state_dir}")
        targets = resolve_targets(state_dir, {"decisions": args.decisions, "archive": args.archive})
        repo = Path(args.repo).expanduser() if args.repo else None
        tracked = None
        if repo is not None:
            tracked, _ = tracked_checker(repo)
        cap: int | None = None
        cap_note: str | None = None
        try:
            cap = read_decision_cap(Path(args.defaults))
        except Refusal as missing:
            # ADVISORY: an unreadable or keyless defaults file does not stop a read or a rotation.
            # The report says which key is missing rather than inventing a number to compare with.
            cap_note = str(missing)
        if args.command == "archive":
            if args.order or args.remove_front_matter or args.rule_file:
                raise Refusal(
                    "--order/--remove-front-matter belong to `declare`, --rule-file to `fold`; "
                    "not `archive`")
            if not args.entry:
                raise Refusal(
                    "archive needs the entry id to rotate (`archive DEC-003`); the controller "
                    "decides WHICH entry retires, and a bare archive would have this verb pick")
            result = archive_entry(targets["decisions"], targets["archive"], args.entry,
                                   tracked=tracked)
        elif args.command == "fold":
            if args.order or args.remove_front_matter:
                raise Refusal("--order/--remove-front-matter belong to `declare`, not `fold`")
            if not args.entry:
                raise Refusal(
                    "fold needs the entry id to fold (`fold DEC-003 --rule-file PATH`); the "
                    "controller decides WHICH entry folds, and a bare fold would have this verb "
                    "pick")
            if not args.rule_file:
                raise Refusal(
                    "fold needs --rule-file PATH (or `-` for stdin): the CONTROLLER supplies the "
                    "shortened rule; this verb never authors decision text")
            rule_text = read_rule_text(args.rule_file)
            result = fold_entry(targets["decisions"], targets["archive"], args.entry, rule_text,
                                tracked=tracked)
        elif args.command == "declare":
            if args.rule_file:
                raise Refusal("--rule-file belongs to `fold`, not `declare`")
            if args.entry:
                raise Refusal(
                    f"`declare` takes no entry id (got {args.entry!r}); it declares the file's "
                    "front-matter block, not one entry")
            result = declare_front_matter(targets["decisions"], args.order,
                                          remove=args.remove_front_matter)
            print(result["receipt"])
            return 0
        else:
            if args.order or args.remove_front_matter or args.rule_file:
                raise Refusal(
                    "--order/--remove-front-matter belong to `declare`, --rule-file to `fold`; "
                    "not `show`")
            if args.entry:
                raise Refusal(
                    f"the read form takes no entry id (got {args.entry!r}); `show` prints the "
                    "report for the whole file, and `archive <ID>`/`fold <ID>` performs one "
                    "disposition")
            result = report(targets["decisions"], cap, repo=repo, archive=targets["archive"],
                            tracked=tracked, cap_note=cap_note)
    except Refusal as error:
        print(f"{VERB}: {error}", file=sys.stderr)
        return error.exit_code
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
