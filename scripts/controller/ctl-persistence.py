#!/usr/bin/env python3
"""``ctl persistence`` — the pre-compaction read geometry AND the dispositions, as ONE operation.

Why this verb exists (AGC-71; the operator's 2026-12-18 directive, verbatim: *"we want the cap
advisory and prune/archive/move to other docs before compact"*):

  * The CAP is ADVISORY. Nothing here refuses a write on a byte count, and nothing here ever
    shortens text to make a number smaller. A file over its cap is REPORTED (its bytes, BOTH caps,
    and the share a successor receives) and the report goes on.
  * The DISPOSITION is MECHANICAL. A controller must never shave bytes by hand: measured this
    window, the controller trimmed a handover block 4,253 -> 2,974 B across eleven edits to fit a
    3,000 B cap, when the honest move was to relocate the content. This verb performs the move: a
    named block leaves the live file WHOLE, lands in an archive BESIDE the file byte for byte, and
    leaves a POINTER that names where it went.
  * The CONTROLLER chooses WHAT MOVES — never a size heuristic and never this tool — exactly as
    `ctl decisions archive <ID>` and `ctl state prune` work (DEC-001 section 3.4). There is no bulk
    mode, no `--retired`, no "oldest N sections".

WHAT THIS DOES NOT DO: it does not parse or rewrite anything INSIDE a block. `plan.yaml` is parsed
by NOTHING in the tree (`grep -rn yaml.safe_load scripts/controller agctl/src` is empty), so its
blocks are TEXT: a top-level block boundary is a column-0 `key:` line, and the bytes between two
such lines move verbatim. A STATE section boundary is a `## ` heading (the same regex `ctl compact`'s
rotation and `ctl state prune` use), and the same whole-section rule applies.

SELECTORS (``--move <kind>:<value>``, repeatable, applied in ONE call):

    plan:<KEY>            a top-level `KEY:` block of the role's own plan file
    state:<HEADING TEXT>  a `## <HEADING TEXT>` section of the state file

Archive and pointer, per file (both configurable by bare name, beside the file):

    plan.yaml -> <plan-archive.yaml>   pointer: a `# <KEY>: moved to ...` line where the block was
    STATE.md  -> <STATE-archive.md>    pointer: the section heading + a `Pointer: moved to ...` line

STATE.md's archive is the SAME file `ctl compact`'s rotation appends to (one archive per state
file), and moving a section is the disposition rotation cannot express: rotation fires only when a
write would pass the cap, while a controller decides BEFORE that — at the pre-compaction moment,
when the most information is present to decide.

PLAN-THEN-APPLY. Every selector is resolved and every refusal decided (an absent key, a repeated
key, an ambiguous heading, an unreadable file, a bad archive name) BEFORE the first byte changes, so
a refusal leaves the tree exactly as it was. The ARCHIVES are written first and the live files
second, so an interruption leaves the moved text recoverable; the pair of renames is NOT a
transaction, which is the same documented residual limit `ctl compact` carries.

Exit codes: 0 the geometry report, and the moves when they were named · 2 a refusal this tool cannot
establish (bad arguments, an unreadable defaults file, a selector that names nothing or more than
one block, a write that cannot land) — and a refusal changes NOTHING.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SHARED_MODULE_NAME = "ctl_compact_persistence_source"


def _load_compact_authority() -> Any:
    """Load `ctl-compact.py` by path: the ONE refusal type, cap authority, atomic writer and clock.

    REGISTERED BEFORE EXECUTION: `ctl-compact.py` publishes itself under a fixed name while it
    imports (`sys.modules.setdefault(SHARED_MODULE_NAME, ...)`), so a by-path load that leaves the
    registry empty dies inside the module. `ctl-state-prune.py` documents the same trap from its
    own failed load.
    """
    spec = importlib.util.spec_from_file_location(SHARED_MODULE_NAME, SCRIPT_DIR / "ctl-compact.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl persistence: cannot load ctl-compact.py (the caps/write authority)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[SHARED_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(SHARED_MODULE_NAME, None)   # a failed load is not a module
        raise
    return module


ctl_compact = _load_compact_authority()
Refusal = ctl_compact.Refusal
SECTION_RE = ctl_compact.SECTION_RE
# F5: the same marker regex the writer stamps with, so the selector strips exactly what the writer
# adds. Sharing the authority keeps the two in step across a wording change.
STATE_SEQ_RE = ctl_compact.STATE_SEQ_RE
write_atomic = ctl_compact.write_atomic
now_utc = ctl_compact.now_utc
DEFAULTS = SCRIPT_DIR / ".env.controller"

# A column-0 `key:` line, and the ONLY thing treated as a plan.yaml block boundary. Indented lines
# (nested keys, list items, block-scalar bodies) sit INSIDE their block and are never touched.
PLAN_BLOCK_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:", re.MULTILINE)
PLAN_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")
STATE_ARCHIVE_DEFAULT = "STATE-archive.md"
PLAN_ARCHIVE_DEFAULT = "plan-archive.yaml"
MOVE_KINDS = ("plan", "state")


def read_text(path: Path, label: str) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Refusal(f"cannot read {label} {path}: {error}") from error


def state_sections(text: str) -> list[dict[str, Any]]:
    """Each complete `## ` section of a state file, its trailing separator bytes included."""
    starts = [match.start() for match in SECTION_RE.finditer(text)]
    return [{"start": start,
             "end": starts[index + 1] if index + 1 < len(starts) else len(text),
             "text": text[start:starts[index + 1] if index + 1 < len(starts) else len(text)]}
            for index, start in enumerate(starts)]


def section_heading_text(section: str) -> str:
    """The heading TEXT of a section: its first line without the `## ` marks (and any spaces)."""
    first = section.splitlines()[0] if section.splitlines() else ""
    return first[3:].strip() if first.startswith("## ") else ""


def plan_block_span(text: str, key: str) -> tuple[int, int, str]:
    """(start, end, text) of the top-level plan block named `key`. A body is never inspected.

    A block runs from its column-0 `key:` line to the byte before the NEXT column-0 key line (or
    EOF): that is the whole boundary rule, and the bytes between those two marks travel EXACTLY as
    they are. An absent key and a repeated key are both refusals — the second means the file
    declares two blocks under one name and this tool will not choose one of them.
    """
    matches = [match for match in PLAN_BLOCK_RE.finditer(text) if match.group(1) == key]
    if not matches:
        names = sorted({match.group(1) for match in PLAN_BLOCK_RE.finditer(text)})
        raise Refusal(f"plan selector plan:{key} matched no top-level block; this file declares "
                      f"{', '.join(names) if names else 'none'}")
    if len(matches) > 1:
        raise Refusal(f"plan selector plan:{key} matched {len(matches)} top-level blocks; it is "
                      "ambiguous, and two blocks under one name is a file this tool will not edit")
    start = matches[0].start()
    end = len(text)
    for match in PLAN_BLOCK_RE.finditer(text, start + 1):
        end = match.start()
        break
    return start, end, text[start:end]


def state_section_span(text: str, heading: str) -> tuple[int, int, str]:
    """(start, end, text) of the `## <heading>` section named by the caller."""
    wanted = heading.strip()
    if wanted.startswith("## "):
        wanted = wanted[3:].strip()
    if not wanted:
        raise Refusal("state selector needs a heading text, e.g. "
                      "--move 'state:2026-12-14 gate events'")
    # F5 (fresh review 2026-12-25): the CTL-223 ` seq N` marker is TOOL BOOKKEEPING, not heading
    # text, and an operator naming a section does not type it -- nor could they: `ctl compact` adds
    # it AFTER the section was authored and bumps it on every rewrite. An exact-head match therefore
    # broke `--move state:<heading>` for every stamped section, which is an unadvertised interface
    # change to a hand-typed selector. The marker is stripped from BOTH sides before comparing, so
    # `state:2026-12-14 gate events` still names the section whether or not a stamp landed on it.
    def _unmark(text: str) -> str:
        return STATE_SEQ_RE.sub("", text).strip()

    wanted_marked = _unmark(wanted)
    matches = [part for part in state_sections(text)
               if _unmark(section_heading_text(part["text"])) == wanted_marked]
    names = "; ".join(repr(_unmark(section_heading_text(part["text"])))
                      for part in state_sections(text))
    if not matches:
        raise Refusal(f"state selector state:{wanted} matched no '## ' section; this file has "
                      f"{names if names else 'none'}")
    if len(matches) > 1:
        raise Refusal(f"state selector state:{wanted} matched {len(matches)} sections; it is "
                      "ambiguous, so the caller must name one heading, not a prefix of two")
    part = matches[0]
    return part["start"], part["end"], part["text"]


def pointer_replacement(pointer: str, rest: str) -> str:
    """The pointer, plus the blank line that separates it from whatever follows (when anything does)."""
    return pointer + "\n" + ("\n" if rest.strip() else "")


def move_plan_block(text: str, key: str, archive_name: str, stamp: str) -> tuple[str, str, str]:
    """(new_text, moved_text, pointer) for one named top-level plan block."""
    start, end, moved = plan_block_span(text, key)
    pointer = (f"# {key}: moved to {archive_name} by ctl persistence at {stamp} "
               f"({len(moved.encode())} B, exact text there; resume-read.sh does not read that "
               "archive - open it for this block)")
    rest = text[end:]
    return text[:start] + pointer_replacement(pointer, rest) + rest, moved, pointer


def move_state_section(text: str, heading: str, archive_name: str, stamp: str) -> tuple[str, str, str]:
    """(new_text, moved_text, pointer) for one named `## ` section.

    The heading STAYS in the live file, above the pointer, so a successor can see that the section
    existed and where it went — the shape `ctl state prune --replace-pointer` already uses.

    DEC-018: the front-matter block is the file's FIRST bytes and is RE-EMITTED by this verb from
    the ordering the file declares (state-seq preserved — a move removes no section's seq and adds
    none); content offsets are computed on the BODY, so the block is never mistaken for preamble.
    """
    fm = ctl_compact.state_front_matter(text, "STATE.md")
    if fm["present"]:
        ctl_compact.refuse_mixed_seqs(text, fm["order_raw"], "STATE.md")
    body = ctl_compact.body_without_front_matter(text, fm)
    start, end, moved = state_section_span(body, heading)
    wanted = heading.strip()
    if wanted.startswith("## "):
        wanted = wanted[3:].strip()
    pointer = (f"## {wanted}\n\nPointer: moved to {archive_name} by ctl persistence at {stamp} "
               f"({len(moved.encode())} B, exact text there; resume-read.sh does not read that "
               "archive - open it for this section)")
    rest = body[end:]
    new_body = body[:start] + pointer_replacement(pointer, rest) + rest
    if not fm["present"]:
        return new_body, moved, pointer
    seq_for_block = max(fm["seq"] or 0, ctl_compact.highest_state_seq(new_body))
    block = ctl_compact.render_state_front_matter(
        fm["order_raw"], seq_for_block,
        fm.get("layout") if fm.get("layout") in ctl_compact.STATE_LAYOUT_VALUES else "log")
    return block + "\n" + new_body, moved, pointer


def parse_selector(selector: str) -> tuple[str, str]:
    kind, separator, value = selector.partition(":")
    if not separator or not value:
        raise Refusal(f"--move {selector!r} must be kind:value, one of {', '.join(MOVE_KINDS)}")
    if kind not in MOVE_KINDS:
        raise Refusal(f"--move {selector!r}: unknown kind {kind!r}; use plan:<KEY> or "
                      "state:<HEADING TEXT>")
    if kind == "plan" and not PLAN_KEY_RE.fullmatch(value):
        raise Refusal(f"--move {selector!r}: {value!r} is not a plan.yaml top-level key")
    return kind, value


def bare_name(name: str, flag: str) -> str:
    """A write name is a BARE FILE NAME, the same rule `ctl compact`'s targets follow (AGC-63): a
    relative path is NOT reinterpreted under the file's directory, it is refused."""
    if not name or os.sep in name or name in (".", ".."):
        raise Refusal(f"{flag} {name!r} is not a bare file name; name a file beside the live file, "
                      "e.g. plan-archive.yaml")
    return name


def plan_moves(plan_path: Path, state_path: Path, selectors: list[str], plan_archive: Path,
               state_archive: Path) -> dict[str, Any]:
    """Resolve EVERY selector and produce the complete result, writing NOTHING.

    Plan-then-apply, the shape `ctl state prune` and `ctl compact` already use: a selector that
    names nothing, an ambiguous heading, a file it cannot read and an archive it cannot compute are
    all decided before the first byte changes, so a refusal leaves the tree exactly as it was.
    """
    if not selectors:
        raise Refusal("at least one --move is required for a disposition; this verb never chooses "
                      "what leaves a file (DEC-001: the controller names the disposition)")
    signatures: list[str] = []
    for selector in selectors:
        kind, value = parse_selector(selector)
        signature = f"{kind}:{value.strip()}"
        if signature in signatures:
            raise Refusal(f"--move {selector!r} is named twice; one block cannot leave two archives")
        signatures.append(signature)
    plan_text = read_text(plan_path, "plan file") if plan_path.exists() else None
    state_text = read_text(state_path, "state file") if state_path.exists() else None
    stamp = now_utc()
    appends: dict[str, list[str]] = {}
    moves: list[dict[str, Any]] = []
    plan_moved = state_moved = False
    for selector in selectors:
        kind, value = parse_selector(selector)
        if kind == "plan":
            if plan_text is None:
                raise Refusal(f"--move {selector!r} names a plan block but {plan_path} does not exist")
            plan_text, moved, pointer = move_plan_block(plan_text, value, plan_archive.name, stamp)
            plan_moved = True
            live_path, archive = plan_path, plan_archive
            header = (f"# top-level block `{value}` moved out of {plan_path.name} by ctl persistence "
                      f"at {stamp} ({len(moved.encode())} B; the exact text follows)")
        else:
            if state_text is None:
                raise Refusal(f"--move {selector!r} names a state section but {state_path} does not exist")
            state_text, moved, pointer = move_state_section(state_text, value, state_archive.name,
                                                            stamp)
            state_moved = True
            live_path, archive = state_path, state_archive
            header = (f"# section `{value.strip()}` moved out of {state_path.name} by ctl persistence "
                      f"at {stamp} ({len(moved.encode())} B; the exact text follows)")
        appends.setdefault(str(archive), []).append(f"\n\n{header}\n\n{moved}")
        moves.append({"selector": selector, "file": str(live_path), "bytes": len(moved.encode()),
                      "archive": str(archive), "pointer": pointer})
    return {"plan_text": plan_text if plan_moved else None,
            "state_text": state_text if state_moved else None,
            "appends": appends, "moves": moves}


def apply_moves(plan_path: Path, state_path: Path, planned: dict[str, Any]) -> dict[str, Any]:
    """Write the archives FIRST, then the live files. Returns the archive sizes actually written."""
    archives: dict[str, int] = {}
    for archive_name, pieces in planned["appends"].items():
        archive = Path(archive_name)
        current = archive.read_text(encoding="utf-8") if archive.exists() else ""
        text = current + "".join(pieces) + "\n"
        write_atomic(archive, text)
        archives[archive_name] = len(text.encode())
    if planned["state_text"] is not None:
        write_atomic(state_path, planned["state_text"])
    if planned["plan_text"] is not None:
        write_atomic(plan_path, planned["plan_text"])
    return archives


def archive_bodies(text: str) -> list[str]:
    """Every heading TEXT a STATE archive's own move headers declare, in archive order.

    THE ARCHIVE'S OWN CLAIM is the positive control CTL-153 needs: a header is written by
    `plan_moves` at the moment the body lands (a `# section` line naming the heading), so the
    headings named here are exactly the bodies the archive holds. Matching on the heading TEXT —
    the identifier the caller names and a stub restates — rather than on bytes-in-common: a byte
    heuristic cannot prove anything about a file that also carries `ctl compact` rotations.
    """
    return re.findall(r"^# section `(.+?)` moved out of ", text, re.MULTILINE)


def stub_pattern(heading: str) -> re.Pattern[str]:
    """The WHOLE section a `--move` leaves behind: its `## ` heading, its one-line pointer, and the
    separator `pointer_replacement` authored after it — so a release deletes exactly what a move
    wrote and never a byte more.

    THE SEPARATOR HAS TWO SHAPES and both are real: `pointer_replacement` writes `"\\n" + "\\n"` when
    anything follows the stub and merely `"\\n"` when it is the LAST section in the file. A pattern
    demanding the blank line would refuse to release the tail stub — the newest-section case, which
    is precisely where a compacting controller accumulates them. Measured: a three-stub fixture
    released two and refused the third for this reason.
    """
    return re.compile(
        r"^## " + re.escape(heading) + r"\n\nPointer: moved to [^\n]*\n(?:\n|$)",
        re.MULTILINE)


def plan_release(state_path: Path, state_archive: Path) -> dict[str, Any]:
    """Name every pointer stub whose body the archive PROVABLY holds, and refuse if one is not.

    THE BOUNDARY THE OPERATOR DREW (DECISION-2026-12-22-state-is-judgement-not-quota, point 2): the
    tool acts mechanically ONLY where obsolescence is provable. A pointer stub qualifies because
    its body already exists in the archive — the live bytes are a duplicate pointer, so deleting
    them loses nothing. A stub whose body the archive does NOT name is the opposite case: removing
    it would delete the only route to text that exists nowhere else. That is a CONTROLLER
    judgement, and this verb refuses rather than guessing.
    """
    if not state_path.is_file():
        raise Refusal(f"--release names nothing: {state_path} does not exist")
    state_text = read_text(state_path, "state file")
    archive_text = read_text(state_archive, "state archive") if state_archive.is_file() else ""
    bodies = archive_bodies(archive_text)
    releasable: list[dict[str, Any]] = []
    unprovable: list[str] = []
    for part in state_sections(state_text):
        heading = section_heading_text(part["text"])
        body = part["text"][len(heading) + 4:]          # after `## <heading>` and its newline
        if not body.lstrip().startswith("Pointer: moved to "):
            continue                                    # not a stub: a live section, untouched
        if heading in bodies:
            releasable.append({"heading": heading, "bytes": len(part["text"].encode())})
        else:
            unprovable.append(heading)
    if unprovable:
        named = "; ".join(repr(name) for name in unprovable)
        raise Refusal(
            f"--release cannot prove {len(unprovable)} stub(s) are archived: {named}. "
            f"{state_archive.name} names {len(bodies)} moved section(s) and none of them is "
            "this one. Releasing would delete the only pointer to text the archive does not hold — "
            "which sections of STATE.md are obsolete is a CONTROLLER judgement, not a mechanical "
            "one (docs/design/agctl/DECISION-2026-12-22-state-is-judgement-not-quota.md). "
            "Restore the body to the archive, or keep the stub and decide by hand.")
    return {"state_text": state_text, "released": releasable}


def apply_release(state_path: Path, planned: dict[str, Any]) -> str:
    """The released text: each provable stub's whole section removed, everything else byte-identical."""
    text = planned["state_text"]
    for entry in planned["released"]:
        text, removed = stub_pattern(entry["heading"]).subn("", text, count=1)
        if removed != 1:                            # a refusal, not a silent no-op: the file moved
            raise Refusal(f"--release could not remove the stub for {entry['heading']!r}: the "
                          "section is no longer the exact shape a `--move` writes")
    return text


def geometry_entries(role: str, has_decisions: bool, plan_path: Path, state_path: Path,
                     handoff_path: Path, decisions_path: Path) -> tuple[
                         list[tuple[str, str, str, int]], list[str]]:
    """(entries, absent) for the files a successor's read slices. An absent file is NAMED, not
    measured as zero: absence is not emptiness (AGENTS.md)."""
    entries: list[tuple[str, str, str, int]] = []
    absent: list[str] = []
    try:
        if plan_path.is_file():
            entries.append(("plan", str(plan_path), "plan", len(plan_path.read_bytes())))
        else:
            absent.append(str(plan_path))
        if state_path.is_file():
            entries.append(("state", str(state_path), "state", len(state_path.read_bytes())))
        else:
            absent.append(str(state_path))
    except OSError as error:
        raise Refusal(f"cannot measure a persistence file: {error}") from error
    block = ctl_compact.newest_handoff_block(handoff_path)
    if block["bytes"] is not None:
        entries.append(("handoff_block", str(handoff_path), "block", block["bytes"]))
    else:
        absent.append(f"{handoff_path} ({block['reason']})")
    if role != "main" and has_decisions:
        entries.append(("decisions", str(decisions_path), "decision_file",
                        len(read_text(decisions_path, "decision file").encode())))
    elif role != "main":
        absent.append(str(decisions_path))
    return entries, absent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl persistence",
        description="Report the read geometry of every persistence file a successor's read slices, "
                    "and perform the MOVES a controller names (whole, into an archive beside the "
                    "file, with a pointer). The cap is ADVISORY: nothing here refuses a write on a "
                    "byte count.",
    )
    parser.add_argument("--state-dir", required=True, metavar="DIR",
                        help="the controller state directory holding the files (a role directory, a "
                             "session directory, or the state root itself)")
    parser.add_argument("--topic", "--role", dest="role", default="", metavar="NAME",
                        help="the topic whose READ will print these files (default: derived - a "
                             "session-index row naming this directory, the state root itself as "
                             "main, else the directory's own name; the report names the source)")
    parser.add_argument("--plan", default="", metavar="NAME",
                        help="the plan file (default: derived - main's is <root>/../plan.yaml, a "
                             "role's is <root>/<role>/plan.yaml)")
    parser.add_argument("--state", default="STATE.md", metavar="NAME",
                        help="the state file name (default STATE.md)")
    parser.add_argument("--handoff", default="HANDOFF.md", metavar="NAME",
                        help="the handoff file whose NEWEST '## RESUME HERE #N' block is measured "
                             "(default HANDOFF.md)")
    parser.add_argument("--plan-archive", default=PLAN_ARCHIVE_DEFAULT, metavar="NAME",
                        help=f"bare archive name beside the plan file (default {PLAN_ARCHIVE_DEFAULT})")
    parser.add_argument("--state-archive", default=STATE_ARCHIVE_DEFAULT, metavar="NAME",
                        help="bare archive name beside the state file (default "
                             f"{STATE_ARCHIVE_DEFAULT}, the file `ctl compact` rotates into)")
    parser.add_argument("--move", action="append", default=[], metavar="SELECTOR",
                        help="name a disposition and APPLY it: plan:<KEY> (a top-level plan block) or "
                             "state:<HEADING TEXT> (a '## ' state section). Repeatable; one call "
                             "applies them all. The controller names, this tool executes")
    parser.add_argument("--release", action="store_true",
                        help="remove every pointer stub whose body is PROVABLY in the state archive "
                             "(the stub a --move leaves behind, which otherwise costs its bytes "
                             "forever). A stub whose body the archive does not name is a REFUSAL: "
                             "what to keep is the controller's judgement, not this tool's")
    parser.add_argument("--plan-only", action="store_true",
                        help="resolve and report the moves but write NOTHING (the preview form)")
    parser.add_argument("--defaults", default=str(DEFAULTS), metavar="PATH",
                        help="the committed controller defaults the read caps come from")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    state_dir = Path(args.state_dir).expanduser()
    try:
        # The REQUIRED keys keep their refusal (the trio `ctl compact` needs); the geometry keys are
        # read non-refusingly, so a host defaults file missing an advisory cap can never block this.
        ctl_compact.read_caps_cache = ctl_compact.read_caps(Path(args.defaults))
        ctl_compact.read_geometry_cache = ctl_compact.read_geometry_config(Path(args.defaults))
        role, role_source = (args.role, "--role") if args.role else ctl_compact.derive_role(state_dir)
        # THE FILES ARE THE READER'S, NOT THE CALLER'S DIRECTORY (AGC-71/T4): a role's STATE/HANDOFF/
        # DECISIONS live in its session directory when one is registered, and moving the file nobody
        # reads would leave the reader's truncation exactly as it was. `base_source` names which
        # rule decided, so a caller can see the resolution rather than infer it.
        base, base_source = ctl_compact.role_base(state_dir, role)
        plan_path = (state_dir / args.plan) if args.plan else ctl_compact.plan_file_for(state_dir, role)
        state_path = base / bare_name(args.state, "--state")
        handoff_path = base / bare_name(args.handoff, "--handoff")
        plan_archive = plan_path.parent / bare_name(args.plan_archive, "--plan-archive")
        state_archive = base / bare_name(args.state_archive, "--state-archive")
        decisions_path = base / "DECISIONS.md"
        has_decisions = os.path.exists(decisions_path)
        for name, path in (("--plan", plan_path), ("--state", state_path),
                           ("--handoff", handoff_path), ("DECISIONS.md", decisions_path)):
            if path.is_symlink():
                raise Refusal(f"refusing a symlink for {name}: {path}")
        if (args.move or args.release) and not os.access(base, os.W_OK):
            raise Refusal(f"the directory holding these files is not writable: {base}")
        entries, absent = geometry_entries(role, has_decisions, plan_path, state_path,
                                           handoff_path, decisions_path)
        report = ctl_compact.geometry_report(role, has_decisions, entries)
        report["role_source"] = role_source
        report["absent_files"] = absent
        moves_report: list[dict[str, Any]] = []
        archives: dict[str, int] = {}
        released_report: list[str] = []
        remaining_stubs: list[str] = []
        if args.move:
            planned = plan_moves(plan_path, state_path, args.move, plan_archive, state_archive)
            if not args.plan_only:
                # ONE claim per directory, the same guard `ctl compact` holds, so a move cannot
                # interleave with a compaction planning against the same tree.
                with ctl_compact.claimed(base):
                    archives = apply_moves(plan_path, state_path, planned)
            moves_report = planned["moves"]
            after_entries, after_absent = geometry_entries(role, has_decisions, plan_path,
                                                           state_path, handoff_path, decisions_path)
            report["after_files"] = ctl_compact.geometry_report(role, has_decisions,
                                                                 after_entries)["files"]
            report["after_absent_files"] = after_absent
        if args.release:
            # RELEASE runs after MOVE in the same call so a controller can move a section and shed
            # the stub's predecessor in ONE claim: the archive is written by the move, and the new
            # stub it leaves is measured against the archive that now holds it.
            release_plan = plan_release(state_path, state_archive)
            released_report = [entry["heading"] for entry in release_plan["released"]]
            released_text = apply_release(state_path, release_plan)
            if not args.plan_only and release_plan["released"]:
                with ctl_compact.claimed(base):
                    write_atomic(state_path, released_text)
            # THE STATE THE CALL LEAVES BEHIND, measured from the text that WOULD be written — not
            # from the file it has not written yet. A preview that reported the PRE-release file
            # named every released stub as "remaining", which reads as a failed release; and the
            # geometry a controller takes the disposition FROM is the geometry after it.
            remaining_stubs = [section_heading_text(part["text"])
                               for part in state_sections(released_text)
                               if part["text"][len(section_heading_text(part["text"])) + 4:]
                               .lstrip().startswith("Pointer: moved to ")]
            report["after_files"] = ctl_compact.geometry_report(
                role, has_decisions,
                [(kind, str(path),
                 label,
                 len(released_text.encode()) if Path(path) == state_path else size)
                 for kind, path, label, size in
                 geometry_entries(role, has_decisions, plan_path, state_path, handoff_path,
                                  decisions_path)[0]])["files"]
        result = {
            "schema": "agctl-persistence/1",
            "state_dir": str(state_dir),
            "base": str(base),
            "base_source": base_source,
            "role": role,
            "role_source": role_source,
            "plan_only": bool(args.plan_only),
            "read_geometry": report,
            # AFTER the move, beside the geometry BEFORE it: the CONSEQUENCE of the move is the
            # point of the move, so it is a top-level fact of the receipt and not something a
            # caller has to dig out of the nested report. (Same shape as the hoists below.)
            "after_files": report.get("after_files"),
            # The NAMES a controller must look at, in the same vocabulary the compact receipt uses.
            "over_effective_cap": report["over_effective_cap"],
            "inside_declared_outside_effective": report["inside_declared_outside_effective"],
            "unknown_caps": report["unknown_caps"],
            "moves": moves_report,
            # CTL-153: the RELEASE. `released` is what left (headings, not a count, because a
            # count is a proxy for the truth), and `remaining_stubs` is what is still a stub after
            # the call — a release that reports a clean sweep it did not make is the vacuous form
            # this witness exists to refuse.
            "release": bool(args.release),
            "released": released_report,
            "remaining_stubs": remaining_stubs,
            "archives": archives,
            "defaults": str(args.defaults),
        }
    except Refusal as error:
        print(f"ctl persistence: {error}", file=sys.stderr)
        return error.exit_code
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
