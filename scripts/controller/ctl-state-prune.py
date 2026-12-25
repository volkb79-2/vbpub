#!/usr/bin/env python3
"""``ctl state prune`` — remove caller-selected whole sections in one atomic replacement.

Every selector is resolved against one read of STATE.md before any write. The cap remains
advisory: this verb never chooses sections, and the newest section, the rotation pointer and
unrecorded decisions need an explicit pointer replacement. A plan receipt is bound to the exact
state, decision file, selectors and cap; apply recomputes it and accepts only the matching id.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_compact_authority() -> Any:
    """Load the shared refusal, cap, decision detector and atomic writer by path."""
    name = "ctl_compact_state_prune_source"
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / "ctl-compact.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl state prune: cannot load ctl-compact.py (the state-write authority)")
    module = importlib.util.module_from_spec(spec)
    # REGISTERED BEFORE EXECUTION, as the import machinery itself does. ctl-compact.py publishes
    # itself under SHARED_MODULE_NAME while it imports (sys.modules[__name__]), so a by-path load
    # that leaves the registry empty raises KeyError there and this verb dies before main(). This
    # is not hypothetical: it is exactly how the AGC-60 lane failed, and this file joins ctl-compact
    # on main at the same boundary.
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # A failed load is not a module; never hand a half-initialised one to the next caller.
        sys.modules.pop(name, None)
        raise
    return module


ctl_compact = _load_compact_authority()
Refusal = ctl_compact.Refusal
SECTION_RE = ctl_compact.SECTION_RE
decision_warning = ctl_compact.decision_warning
write_atomic = ctl_compact.write_atomic
now_utc = ctl_compact.now_utc

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$")
HEADING_TIMESTAMP_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z)(?!\d)")
ROTATION_POINTER_RE = re.compile(r"^# Sections above this line were rotated to .+$", re.MULTILINE)
ROTATION_POINTER_PREFIX = "# Sections above this line were rotated to "
PLAN_ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def read_utf8(path: Path, label: str) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Refusal(f"cannot read {label} {path}: {error}") from error


def section_spans(text: str) -> list[dict[str, Any]]:
    """Return each complete ``## `` section, including its following separator bytes."""
    starts = [match.start() for match in SECTION_RE.finditer(text)]
    return [
        {"start": start, "end": starts[index + 1] if index + 1 < len(starts) else len(text),
         "text": text[start:starts[index + 1] if index + 1 < len(starts) else len(text)]}
        for index, start in enumerate(starts)
    ]


def _section_heading(section: str) -> str:
    return section.splitlines()[0] if section.splitlines() else ""


def _section_timestamp(section: str) -> str | None:
    match = HEADING_TIMESTAMP_RE.search(_section_heading(section))
    if not match:
        return None
    stamp = match.group(1)
    try:
        datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ")
    except ValueError:
        return None
    return stamp


def _pointer_spans(text: str) -> list[dict[str, Any]]:
    """Find protected rotation-marker lines without their line ending."""
    pointers = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        if line.startswith(ROTATION_POINTER_PREFIX):
            pointers.append({"start": offset, "end": offset + len(line), "text": line,
                             "pointer_line": True})
        offset += len(raw_line)
    return pointers


def _selector_match(text: str, sections: list[dict[str, Any]], selector: str) -> dict[str, Any]:
    kind, separator, value = selector.partition(":")
    if not separator or not value:
        raise Refusal(f"selector {selector!r} must be kind:value")

    candidates: list[dict[str, Any]]
    if kind == "heading-ts":
        if not TIMESTAMP_RE.fullmatch(value):
            raise Refusal(f"selector {selector!r} needs a YYYY-MM-DDTHH:MMZ heading timestamp")
        try:
            datetime.strptime(value, "%Y-%m-%dT%H:%MZ")
        except ValueError as error:
            raise Refusal(f"selector {selector!r} is not a real UTC timestamp") from error
        occurrences = []
        for part in sections:
            heading = _section_heading(part["text"])
            if value in HEADING_TIMESTAMP_RE.findall(heading):
                occurrences.extend([part] * HEADING_TIMESTAMP_RE.findall(heading).count(value))
        candidates = occurrences
    elif kind == "superseded-by":
        line = re.compile(r"^\s*superseded[- ]by\s*:\s*" + re.escape(value) + r"\s*$", re.I | re.M)
        candidates = []
        for part in sections:
            count = len(line.findall(part["text"]))
            candidates.extend([part] * count)
    elif kind == "marker-prefix":
        if any(line.startswith(value) and ROTATION_POINTER_RE.fullmatch(line)
               for line in text.splitlines()):
            raise Refusal(f"selector {selector!r} would remove the STATE rotation pointer line")
        candidates = []
        for part in sections:
            count = sum(1 for line in part["text"].splitlines() if line.startswith(value))
            candidates.extend([part] * count)
    elif kind == "exact-file":
        quoted_path = Path(value).expanduser()
        quoted = read_utf8(quoted_path, "exact block")
        if not quoted:
            raise Refusal(f"exact block {quoted_path} is empty")
        # A quoted section may omit only trailing newline bytes; otherwise every character is exact.
        normalized = quoted.rstrip("\r\n")
        pointer_candidates = [part for part in _pointer_spans(text) if part["text"] == normalized]
        if pointer_candidates:
            candidates = pointer_candidates
        elif ROTATION_POINTER_RE.search(quoted):
            raise Refusal(f"selector {selector!r} must quote exactly the rotation pointer line")
        else:
            candidates = [part for part in sections if part["text"].rstrip("\r\n") == normalized]
    else:
        raise Refusal(f"selector kind {kind!r} is unknown; use heading-ts, superseded-by, marker-prefix or exact-file")

    if not candidates:
        raise Refusal(f"selector {selector!r} matched no section")
    if len(candidates) != 1:
        raise Refusal(f"selector {selector!r} matched {len(candidates)} times; it is ambiguous")
    return candidates[0]


def _replacement_map(selectors: list[str], replacements: list[tuple[str, str]]) -> dict[str, str]:
    known = set(selectors)
    result: dict[str, str] = {}
    for selector, pointer in replacements:
        if selector not in known:
            raise Refusal(f"replacement pointer names selector {selector!r}, which was not supplied")
        if selector in result:
            raise Refusal(f"selector {selector!r} has more than one replacement pointer")
        if not pointer.strip() or pointer != pointer.strip() or "\n" in pointer or "\r" in pointer:
            raise Refusal(f"replacement pointer for {selector!r} must be one non-empty line")
        result[selector] = pointer
    return result


def _stats(text: str) -> dict[str, Any]:
    sections = section_spans(text)
    stamps = [stamp for section in sections
              if (stamp := _section_timestamp(section["text"])) is not None]
    return {"bytes": len(text.encode("utf-8")), "sections": len(sections),
            "oldest": min(stamps) if stamps else "unknown"}


def plan_state_prune(state_file: Path, selectors: list[str], cap: int,
                     replacements: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    """Resolve and validate every selected section, then return one complete proposed result."""
    if not selectors:
        raise Refusal("at least one selector is required; the verb never chooses a victim")
    if cap < 1:
        raise Refusal("the configured STATE read cap must be positive")
    if state_file.is_symlink():
        raise Refusal(f"refusing STATE.md symlink: {state_file}")
    if not state_file.is_file():
        raise Refusal(f"STATE.md is not a regular file: {state_file}")
    current = read_utf8(state_file, "STATE file")
    if not current:
        raise Refusal(f"STATE file is empty: {state_file}")
    replacement_by_selector = _replacement_map(selectors, replacements or [])
    # DEC-018: the front-matter block is the file's FIRST bytes, is NOT preamble or a section, and is
    # re-emitted FIRST by this verb (state-seq preserved: a prune removes sections, creates none).
    fm = ctl_compact.state_front_matter(current, state_file)
    added_front_matter = False
    if fm["present"]:
        order = fm["order_raw"]
        ctl_compact.refuse_mixed_seqs(current, order, state_file)
    else:
        order = ctl_compact.infer_state_order(current)
        added_front_matter = True
    body = ctl_compact.body_without_front_matter(current, fm)
    sections = section_spans(body)
    selected: list[dict[str, Any]] = []
    selector_sections: list[tuple[str, dict[str, Any]]] = []

    # Resolve ALL selectors before building output. No path below this point writes until the full
    # plan, including every safety refusal, has been established.
    for selector in selectors:
        part = _selector_match(body, sections, selector)
        if any(part["start"] == old["start"] for old in selected):
            raise Refusal(f"multiple selectors identify the same section at {selector!r}")
        selected.append(part)
        selector_sections.append((selector, part))

    ordered_spans = sorted(selected, key=lambda part: part["start"])
    for previous, following in zip(ordered_spans, ordered_spans[1:]):
        if following["start"] < previous["end"]:
            raise Refusal("selectors overlap; each removal must identify one separate part")

    # DEC-018 (R8-analogue): newest by the DECLARED order -- the highest `seq N` heading, else the
    # END for ascending / the START for descending -- never `sections[-1]` by position alone.
    newest_start = ctl_compact.newest_section_start(
        ctl_compact.section_seq_list(body), order) if sections else -1
    if newest_start == -1:
        newest_start = None
    decisions_file = state_file.with_name("DECISIONS.md")
    removed_receipts: list[str] = []
    output_parts: list[str] = []
    # CTL-133: this verb used to DELETE what it removed and archive NOTHING, while `ctl compact`
    # preserves by default -- two verbs with the same effect on a state file, one reversible and one
    # not. A caller who trusted "prune" as housekeeping lost the exact text with no recovery. So the
    # removed WHOLE SECTION TEXT is collected here and appended to STATE-archive.md in the same
    # atomic apply, exactly as compact's rotation does.
    removed_sections: list[str] = []
    cursor = 0
    for selector, part in sorted(selector_sections, key=lambda pair: pair[1]["start"]):
        output_parts.append(body[cursor:part["start"]])
        part_text = part["text"]
        if part.get("pointer_line"):
            pointer = replacement_by_selector.get(selector)
            if pointer is None:
                raise Refusal(f"selector {selector!r} would remove the STATE rotation pointer line; "
                              f"supply --replace-pointer {selector!r} <replacement pointer line>")
            if not pointer.startswith(ROTATION_POINTER_PREFIX) or not pointer[len(ROTATION_POINTER_PREFIX):].strip():
                raise Refusal("a rotation-pointer replacement must start with '# Sections above this line were "
                              "rotated to ' and name its target")
            output_parts.append(pointer)
            removed_receipts.append(
                f"replaced: {selector} — removed {len(part_text.encode('utf-8'))} B, kept pointer "
                f"{len(pointer.encode('utf-8'))} B: {pointer}"
            )
            cursor = part["end"]
            continue
        if ROTATION_POINTER_RE.search(part_text):
            raise Refusal(f"selector {selector!r} would remove the STATE rotation pointer line")

        pointer = replacement_by_selector.get(selector)
        warning = decision_warning(part_text, decisions_file)
        if warning and pointer is None:
            raise Refusal(f"selector {selector!r} would remove the only live copy of a binding decision; "
                          f"supply --replace-pointer {selector!r} <DECISIONS.md or tracked-doc pointer>")
        if part["start"] == newest_start and pointer is None:
            raise Refusal(f"selector {selector!r} would remove the newest section; supply "
                          f"--replace-pointer {selector!r} <pointer>")

        removed_bytes = len(part_text.encode("utf-8"))
        if pointer is None:
            removed_sections.append(part_text)
            removed_receipts.append(f"removed: {selector} — {removed_bytes} B")
        else:
            heading = _section_heading(part_text)
            newline = "\r\n" if "\r\n" in part_text else "\n"
            replacement = heading + newline + newline + f"Pointer: {pointer}" + newline
            output_parts.append(replacement)
            removed_receipts.append(
                f"replaced: {selector} — removed {removed_bytes} B, kept pointer "
                f"{len(replacement.encode('utf-8'))} B: Pointer: {pointer}"
            )
        cursor = part["end"]
    output_parts.append(body[cursor:])
    after_body = "".join(output_parts)
    # DEC-018: re-emit the block from the result (state-seq preserved: the max of the declared
    # value and the highest heading seq actually left in the file). A prune that leaves the seqs
    # non-monotonic in the declared order (removing a middle section from a stamped file) names
    # the offending seqs -- but a prune REMOVES, so a gap in seqs is legal; monotonicity still
    # holds (the remaining seqs stay in order). The check is against the DECLARED order.
    seq_for_block = max(fm["seq"] or 0 if fm["present"] else 0,
                        ctl_compact.highest_state_seq(after_body))
    block = ctl_compact.render_state_front_matter(
        order, seq_for_block, fm.get("layout") if fm.get("layout") in ctl_compact.STATE_LAYOUT_VALUES
        else "log")
    after_text = block + "\n" + after_body

    before_stats = _stats(current)
    after_stats = _stats(after_text)
    over = max(0, after_stats["bytes"] - cap)
    decisions_snapshot = None
    try:
        decisions_snapshot = decisions_file.read_bytes().decode("utf-8")
    except OSError:
        pass
    except UnicodeDecodeError as error:
        raise Refusal(f"cannot read decisions file {decisions_file} as UTF-8: {error}") from error

    # The archive text is built from the SAME removed sections the `after` text was built from, and
    # it is part of the plan basis, so an --apply can never archive one thing and delete another.
    archive = state_file.with_name("STATE-archive.md")
    archive_current = archive.read_text(encoding="utf-8") if archive.exists() else ""
    archive_new = archive_current
    if removed_sections:
        header = (
            f"\n\n# Pruned out of {state_file.name} by ctl state prune at {now_utc()} "
            f"(the exact removed text follows, in order; archived so a deliberate removal stays "
            f"recoverable -- CTL-133).\n\n"
        )
        archive_new = archive_current + header + "".join(removed_sections)

    plan_basis = {
        "state_path": str(state_file.resolve()),
        "before": current,
        "after": after_text,
        "cap": cap,
        "decisions": decisions_snapshot,
        "selectors": selectors,
        "replacements": replacements or [],
        "archive": archive_new,
    }
    plan_id = "sha256:" + hashlib.sha256(
        json.dumps(plan_basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    over_line = (f"over: {over} B (advisory; caller-selected removals only)" if over
                 else "over: 0 B (within cap)")
    receipt = "\n".join([
        f"before: {before_stats['bytes']} B (cap {cap} B), {before_stats['sections']} sections, "
        f"oldest {before_stats['oldest']}",
        f"after: {after_stats['bytes']} B, {after_stats['sections']} sections, oldest {after_stats['oldest']}",
        *removed_receipts,
        (f"archive: {archive} — {len(archive_new.encode('utf-8'))} B after appending "
         f"{len(removed_sections)} whole section(s)") if removed_sections else "archive: nothing to archive",
        *(["front-matter added: state-order: " + order + ", state-seq: " + str(seq_for_block)]
          if added_front_matter else []),
        over_line,
        f"plan: {plan_id}",
    ])
    return {"state_file": state_file, "after_text": after_text, "receipt": receipt, "archive_path": archive,
            "archive_text": archive_new if removed_sections else None,
            "plan_id": plan_id, "before": before_stats, "after": after_stats, "over": over,
            "front_matter_added": added_front_matter, "state_order": order,
            "state_seq": seq_for_block}


def prune_state(state_file: Path, selectors: list[str], cap: int,
                replacements: list[tuple[str, str]] | None = None,
                apply_id: str | None = None) -> dict[str, Any]:
    plan = plan_state_prune(state_file, selectors, cap, replacements)
    if apply_id is not None:
        if not PLAN_ID_RE.fullmatch(apply_id):
            raise Refusal("--apply needs the sha256 plan id printed by a matching --plan call")
        if apply_id != plan["plan_id"]:
            raise Refusal("the STATE file or plan inputs changed since --plan; preview again before applying")
        try:
            # ARCHIVE FIRST: if the archive write fails the STATE is untouched, so a failure can
            # never leave removed text deleted AND unarchived. The reverse order would make the
            # destructive half win a partial failure.
            if plan["archive_text"] is not None:
                plan["archive_path"].parent.mkdir(parents=True, exist_ok=True)
                write_atomic(plan["archive_path"], plan["archive_text"])
            write_atomic(state_file, plan["after_text"])
        except OSError as error:
            raise Refusal(f"cannot atomically replace {state_file}: {error}") from error
    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl state prune",
        description="Plan or atomically apply caller-selected whole-section removals from STATE.md.",
    )
    parser.add_argument("--state-dir", required=True, metavar="DIR",
                        help="controller state directory containing STATE.md")
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="committed controller defaults that supply the advisory STATE cap")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the receipt and plan id; write nothing")
    mode.add_argument("--apply", metavar="PLAN_ID", help="apply only the matching sha256 id from --plan")
    parser.add_argument("--replace-pointer", action="append", nargs=2,
                        metavar=("SELECTOR", "TEXT"), default=[],
                        help=("replace protected section contents with a one-line pointer; for the rotation "
                              "marker, TEXT must be its replacement marker line"))
    parser.add_argument("selectors", nargs="+", metavar="SELECTOR",
                        help="heading-ts:UTC | superseded-by:VALUE | marker-prefix:TEXT | exact-file:PATH")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        caps = ctl_compact.read_caps(Path(args.defaults))
        state_file = Path(args.state_dir).expanduser() / "STATE.md"
        result = prune_state(state_file, args.selectors, caps["state"], args.replace_pointer,
                             apply_id=args.apply)
    except Refusal as error:
        print(f"ctl state prune: {error}", file=sys.stderr)
        return error.exit_code
    print(result["receipt"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
