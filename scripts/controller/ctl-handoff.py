#!/usr/bin/env python3
"""``ctl handoff`` — prepend ONE `## RESUME HERE #N` block, atomically, WITHOUT compacting.

WHY THIS VERB EXISTS (CTL-157). `ctl compact --spec` is the only atomic handover form, and it does
EVERYTHING: handover block + STATE rotation + resume prompt + pane compaction. A controller that wants
to write a block and NOT compact the pane had no verb, so it hand-assembled the file. Measured, verbatim
from the `ciu` peer that hit it:

    H=.controller-state/ciu/HANDOFF.md && FIRST=$(head -1 $H) && {
      cat /tmp/ci-58-handover.txt; printf '\\n'; tail -n +2 $H; } > /tmp/h.new && mv /tmp/h.new $H

`tail -n +2` chopped `#57`'s header, the `head -1` that captured it was a dead variable, and the `>` rewrite
is non-atomic. Two handoff-insertion failures in one session, both SILENT: the file is still valid
markdown, only the numbering is wrong, and the handoff has no second chance.

**This verb reuses `prepend_handover_block` (`ctl-compact.py:836`), which already gets the hard parts
right** and is simply unreachable without also compacting:
  * it inserts at the top preserving the whole old file byte for byte;
  * it REFUSES a skipped or repeated number ("the next block must be #<highest + 1>");
  * it refuses an already-applied payload with evidence rather than inviting a renumber (AGC-62);
  * it writes atomically.

ONE ORDERING RULE (CTL-159): do NOT prepend block #N here and then hand #N to `ctl compact` -- the
compact refuses it ALREADY APPLIED, CORRECTLY, because AGC-62 must stop a second compaction of a pane
the first run freed, and the two cases are indistinguishable from state (both arrive with the block
already in the file). Prepending here then compacting with the NEXT number (#N+1) works; so does giving
`ctl compact --spec` the block and letting it write it.

WHAT IT DOES NOT DO: no pane preflight, no STATE rotation, no compaction. The verb that moves bytes is
`satisfied`; this one only prepends a block.

THE NUMBERING GATE ENUMERATES, IT DOES NOT COUNT (the `ciu` session's own lesson, verbatim: *"`grep -c
'^## RESUME HERE'` would have said 52 ... only the ENUMERATION of the actual numbers exposed the
gap"*). A count of headings is a proxy for truth: `#58 #56 #55` has the right count and a hole. The
receipt therefore prints the ENUMERATED sequence, and `--check` reports any hole as a REFUSAL.

Exit codes: 0 the block was written (or the report, for `--check`) · 2 a refusal this verb cannot
establish (a malformed block, a skipped number, an already-applied payload, a non-contiguous file) —
and a refusal changes NOTHING.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SHARED_MODULE_NAME = "ctl_compact_handoff_source"


def _load_compact_authority() -> object:
    """Load `ctl-compact.py` by path: the ONE refusal type, the atomic writer and the block check.

    REGISTERED BEFORE EXECUTION: `ctl-compact.py` publishes itself under a fixed name while it imports
    (`sys.modules.setdefault(...)`), so a by-path load that leaves the registry empty dies inside the
    module. `ctl-persistence.py` documents the same trap from its own side.
    """
    spec = importlib.util.spec_from_file_location(SHARED_MODULE_NAME, SCRIPT_DIR / "ctl-compact.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl handoff: cannot load ctl-compact.py (the block/write authority)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[SHARED_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(SHARED_MODULE_NAME, None)        # a failed load is not a module
        raise
    return module


ctl_compact = _load_compact_authority()
Refusal = ctl_compact.Refusal
RESUME_BLOCK_RE = ctl_compact.RESUME_BLOCK_RE
write_atomic = ctl_compact.write_atomic


def enumerated_numbers(text: str) -> list[int]:
    """Every `## RESUME HERE #N` number in the file, in FILE order — the enumeration, not a count."""
    return [int(match.group(1)) for match in RESUME_BLOCK_RE.finditer(text)]


def contiguity_gaps(numbers: list[int]) -> dict[str, object]:
    """What the enumerated numbers say about a file whose blocks should run 1..N with no hole.

    A COUNT CANNOT SEE THIS: `#58 #56 #55` is three headings and a hole. `duplicates` names a number
    held twice (a successor cannot tell which is current); `missing` names every absent number below
    the highest. Both are refusals for `--check`, because a controller about to prepend #N over a holed
    file would be numbering onto a broken sequence.
    """
    seen: dict[int, int] = {}
    for number in numbers:
        seen[number] = seen.get(number, 0) + 1
    highest = max(seen) if seen else 0
    # A HOLE IS ONLY A HOLE *BETWEEN* BLOCKS THE FILE STILL HOLDS. Handoffs are ROTATED -- old blocks
    # are archived to `.controller-state/archive/<role>-<date>/` (ctl-hygiene's H1 reports exactly
    # that), so a live file legitimately starts at #19 with nothing below it. Counting 1..highest
    # called that damage and refused a perfectly healthy handoff (measured on this role's own
    # HANDOFF: missing [1..18, 28, 41, 42, 44, 46, 62] -- of which only 28/41/42/44/46/62 are actual
    # gaps; 1-18 were archived years of history). The window is therefore the LOWEST present number
    # to the highest, which is what "a successor reading downward can follow" actually means.
    lowest = min(seen) if seen else 1
    missing = [n for n in range(lowest, highest + 1) if n not in seen]
    duplicates = sorted(n for n, count in seen.items() if count > 1)
    return {"highest": highest, "lowest": lowest, "missing": missing, "duplicates": duplicates,
            "numbers": numbers}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl handoff",
        description="prepend ONE '## RESUME HERE #N' block to a HANDOFF.md, atomically, without "
                    "compacting a pane or rotating STATE. A skipped or repeated number is refused, "
                    "and an already-applied payload is refused naming its evidence.")
    parser.add_argument("--handoff", default="HANDOFF.md", metavar="PATH",
                        help="the handoff file to prepend to (default HANDOFF.md)")
    parser.add_argument("--block-file", metavar="PATH",
                        help="a file holding the block to prepend; the block MUST start with "
                             "'## RESUME HERE #N' and N must be the file's highest + 1")
    parser.add_argument("--check", action="store_true",
                        help="report the ENUMERATED '## RESUME HERE #' sequence and refuse on a hole "
                             "or a duplicate; write nothing")
    parser.add_argument("--plan-only", action="store_true",
                        help="resolve the prepend and report it, writing NOTHING (the preview form)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handoff = Path(args.handoff).expanduser()
    try:
        if not args.check and not args.block_file:
            raise Refusal("either --check (report the numbering) or --block-file <path> (prepend one "
                          "block) is required; this verb never invents a block")
        # A ROLE WITH NO HANDOFF IS A FIRST BLOCK, NOT A REFUSAL (CTL-173). The migration found three
        # roles (`core`, `edge`, `hostobs`) whose inventory row shows HANDOFF `-`: they had never
        # written one, so the ONLY verb allowed to write a handoff block refused them and no other
        # path exists (the creating helper sits behind `ctl compact`, which needs a live pane).
        # Creating is allowed ONLY for block #1 onto an absent file -- never for any other number,
        # and never over an unreadable or symlinked path, so a typo cannot silently start a second
        # handoff beside the real one.
        created = False
        if handoff.is_symlink():
            raise Refusal(f"refusing a symlinked handoff: {handoff}")
        if not handoff.exists():
            if args.check:
                raise Refusal(
                    f"the handoff file does not exist: {handoff} (nothing to enumerate; the first "
                    "block creates it)")
            number = ""
            block_path = Path(args.block_file).expanduser()
            if block_path.is_file():
                match = RESUME_BLOCK_RE.search(block_path.read_text(encoding="utf-8"))
                number = match.group(1) if match else ""
            if number != "1":
                raise Refusal(
                    f"the handoff file does not exist: {handoff}. Creating it is allowed ONLY for "
                    f"block #1; the block file's heading is "
                    f"{('## RESUME HERE #' + number) if number else 'absent'!r}. A role's first "
                    "handover is #1 -- any other number would claim history this role never had")
            created = True
            current = ""
        else:
            if not handoff.is_file():
                raise Refusal(f"the handoff path is not a regular file: {handoff}")
            current = handoff.read_text(encoding="utf-8")
        numbers = enumerated_numbers(current)
        gaps = contiguity_gaps(numbers)
        if args.check:
            if gaps["missing"] or gaps["duplicates"]:
                raise Refusal(
                    f"{handoff} is NOT a contiguous sequence: enumerated {numbers}; "
                    f"missing {gaps['missing']}, duplicated {gaps['duplicates']}. A COUNT of headings "
                    "cannot see this (#58, #56, #55 is three headings and a hole), which is why this "
                    "gate enumerates. Repair the file before prepending onto it.")
            print(json.dumps({"schema": "agctl-handoff/1", "check": True, "handoff": str(handoff),
                              "numbers": numbers, "highest": gaps["highest"],
                              "contiguous": True}, indent=2, sort_keys=True))
            return 0
        block_path = Path(args.block_file).expanduser()
        if not block_path.is_file():
            raise Refusal(f"the block file does not exist: {block_path}")
        block = block_path.read_text(encoding="utf-8")
        # `prepend_handover_block` decides EVERY refusal before writing, including the skipped/
        # repeated number and the already-applied payload. This verb adds nothing to that logic --
        # it only makes it reachable without compacting.
        # `ctl-compact.py` keeps the cap in a MODULE CACHE (`read_caps_cache`), populated before any
        # verb runs; it is not a parameter, so this verb primes the same cache the module reads.
        ctl_compact.read_caps_cache = ctl_compact.read_caps(SCRIPT_DIR / ".env.controller")
        ctl_compact.read_geometry_cache = ctl_compact.read_geometry_config(
            SCRIPT_DIR / ".env.controller")
        receipt = ctl_compact.prepend_handover_block(handoff, block, write=not args.plan_only)
        written = handoff.read_text(encoding="utf-8") if not args.plan_only else current
        sequence = enumerated_numbers(written)
        result = {
            "schema": "agctl-handoff/1",
            "check": False,
            "plan_only": bool(args.plan_only),
            "handoff": str(handoff),
            "written": receipt["written"],
            "created": created,
            "superseded": receipt["superseded"],
            "block_bytes": receipt["block_bytes"],
            # THE ENUMERATION, echoed so the caller sees the numbering it produced (CTL-157 fix shape
            # step 1). A count here would certify nothing.
            "numbers": sequence,
            # CONTIGUOUS means the file COVERS 1..highest with no hole and no duplicate -- NOT that
            # the list ascends. A newest-first handoff enumerates 4,3,2,1 and is perfectly contiguous;
            # comparing it to `range(1, n+1)` is the same shape-blindness a COUNT has.
            "contiguous": not (contiguity_gaps(sequence)["missing"]
                               or contiguity_gaps(sequence)["duplicates"]),
        }
        after = contiguity_gaps(sequence)
        result["missing"] = after["missing"]
        result["duplicates"] = after["duplicates"]
    except Refusal as error:
        print(f"ctl handoff: {error}", file=sys.stderr)
        return error.exit_code
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
