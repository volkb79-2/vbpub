#!/usr/bin/env python3
"""``ctl state rotate`` — write a FRESH STATE, moving everything else to the archive (CTL-175 part 2).

WHY THIS IS A SEPARATE VERB FROM `ctl state edit`. The operator's correction: *"not every compaction
should result in fresh state files. just update what is needed, delete superseded, archive what is
done but should be remembered. all of this is high level controller decisions."* Those are two
different operations with two different costs:

- `ctl state edit` — the COMMON case: the controller states each change; the file keeps its shape.
  Cheap, no cap thinking, no pane.
- `ctl state rotate` — the RARE, heavy case: the controller names the sections that belong in the
  live file, and everything else leaves. This is what "compaction" actually is when it is not just
  an edit.

`ctl compact` already does rotation as a SIDE EFFECT of appending a section (and it needs a live
tmux pane, because its job is to drive `/compact`). That makes it unavailable to anything without a
pane — a migration agent, a hook, a controller in its own turn. This verb is the FILE HALF of that,
performed deliberately, with no pane and no `/compact`.

WHAT IT DOES. You pass `--keep <selector>` for every section that must SURVIVE verbatim. Sections are
kept in SOURCE ORDER by default (`--first <selector>` hoists one). Everything else is appended to
`STATE-archive.md` in order, under a dated header, and the live file receives the standard rotation
pointer line that `ctl state prune` and `resume-read.sh` already understand. A timestamped backup of
the prior STATE is written first.

WHAT IT REFUSES. Keeping nothing (that is a delete of the whole file, which no verb here does);
keeping a section that does not exist; a selector matching more than once; a section that carries the
rotation pointer itself; and the only live copy of a binding decision leaving WITHOUT the controller
naming where it went. It also never chooses what to drop: the controller names what stays.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_edit_machinery() -> Any:
    """Load `ctl-state-edit.py` for its selectors, atomic writer and refusal type.

    ONE implementation of "what a selector means", shared with edit and prune. A third copy would
    drift, which is the defect class this estate keeps re-shipping.
    """
    name = "ctl_state_rotate_edit_source"
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / "ctl-state-edit.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl state rotate: cannot load ctl-state-edit.py (the selector authority)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


edit = _load_edit_machinery()
Refusal = edit.Refusal
selector_match = edit.selector_match
section_spans = edit.section_spans
read_utf8 = edit.read_utf8
write_atomic = edit.write_atomic
now_utc = edit.now_utc
decision_warning = edit.decision_warning
ROTATION_POINTER_RE = edit.ROTATION_POINTER_RE
stats = edit.stats
DEFAULT_STATE_ROOT = edit.DEFAULT_STATE_ROOT


# THE PLAN ID MUST NOT DEPEND ON THE CLOCK (measured defect, 2026-12-23; shared with `ctl state
# edit`). This verb's id bound THREE clock-bearing OUTPUTS: the rotation pointer line, the archive
# header, and the timestamped backup FILENAME. Two `--plan` calls one minute apart on a
# byte-identical file therefore produced different ids (`1d4ca853…` at 23:33, `666e9013…` at 23:34),
# and the documented two-step flow was refused with "the STATE file or the plan inputs changed"
# when nothing had moved. The stamp is an output: `--plan` shows one, `--apply` writes its own.
# Every stamped text is built ONCE by these three functions, hashed with PLAN_STAMP, re-rendered
# with the real stamp -- one constructor for both, so the two forms cannot drift.
PLAN_STAMP = edit.PLAN_STAMP


def _pointer_line(archive_name: str, stamp: str, nl: str) -> str:
    return (f"# Sections above this line were rotated to {archive_name} by ctl state rotate at "
            f"{stamp} (exact text, in order; the live file keeps the sections the controller "
            f"named).{nl}{nl}")


# CTL-225 F1 / Step 7F: THE ROTATION POINTER IS REPLACEABLE, NOT PREAMBLE.
#
# `preamble = body[:sections[0]["start"]]` begins BELOW any previous pointer line, so every
# rotation re-emitted a NEW pointer while CARRYING every previous one forever: harness-audit's
# captured session STATE carried 56 stacked pointer lines (10,056 B against a 13,424 B effective
# cap), so the file could never get under cap however many sections the controller archived.
# `_pointer_line` above writes the rotate wording; `ctl compact`'s `append_state_section` writes
# its OWN wording and strips only that one with its own `ROTATION_POINTER_RE` (CTL-225 F1). This
# verb IS the fold `ctl compact --self` runs, so it must strip EVERY pointer wording that can sit
# above the first section -- rotate's and compact's -- before the preamble is carried.
#
# ONE anchored line, `re.MULTILINE`, NO `re.DOTALL`: `[^\n]*?` cannot cross a newline, so the
# strip can never eat the title or the `Role:` authority paragraph that sits BETWEEN two pointers
# (the B1 defect ctl-compact.py:119-134 records from its own first DOTALL pattern). The trailing
# blank line is ACCEPTED, not demanded (`\n\n`, `\r\n\r\n`, or a single newline), so a revision of
# the writer's wording cannot silently make the strip inert. The stamp field is `[^\n]*?`, which
# also matches the frozen PLAN_STAMP placeholder form. Applied in a `while subn` loop because a
# file already damaged by the stacking bug carries many: ONE rotation recovers it to one pointer.
# CTL-243: the pattern lives ONCE in ctl-compact.py (the compact write path strips with the same
# pattern), so the two verbs cannot drift.
PREAMBLE_POINTER_RE = edit.prune.ctl_compact.PREAMBLE_POINTER_RE


def _archive_header(state_name: str, stamp: str) -> str:
    return (f"\n\n# Rotated out of {state_name} by ctl state rotate at {stamp} "
            f"(the exact removed text follows, in order; kept so a rotation stays recoverable)."
            f"\n\n")


def _backup_name(stamp: str) -> str:
    return f"STATE-backup-{stamp.replace(':', '')}-before-rotate.md"


def _free_backup_path(state_file: Path, stamp: str) -> Path:
    """A backup name that does NOT already exist, so two rotations in one minute cannot collide.

    `now_utc()` is MINUTE resolution and `write_atomic` REPLACES, so two rotations within the same
    minute wrote the SAME `STATE-backup-…-before-rotate.md`: the second destroyed the first's
    recovery copy (CTL-182, F5 -- the very clock-dependence CTL-178 removed from the PLAN ID, still
    present in the FILENAME, where its damage is worse because that file is the only remaining copy of
    anything the archive missed). A refusal would be wrong here: a second rotation is a legitimate
    act, so the name gains a counter until it is free. Bounded, so a pathological directory cannot
    spin forever.
    """
    base = _backup_name(stamp)
    candidate = state_file.with_name(base)
    for index in range(2, 100):
        if not candidate.exists():
            return candidate
        candidate = state_file.with_name(base.replace("-before-rotate.md",
                                                      f"-{index}-before-rotate.md"))
    raise Refusal(f"cannot find a free backup name for {state_file} near {base}; "
                  "refusing rather than overwriting a recovery copy")


def plan_state_rotate(state_file: Path, keep: list[str], first: list[str], cap: int,
                      archive_path: Path | None = None,
                      drop_preamble: bool = False) -> dict[str, Any]:
    """Resolve what stays and what leaves, against ONE read, and return the complete proposal.

    `archive_path` is the ARCHIVE THE CALLER'S OTHER VERB WILL USE. `ctl compact --self` rotates
    and then appends a section through the SAME `--archive` target, so hard-coding the sibling
    `STATE-archive.md` here would send one run's text to two archives -- the exact disagreement
    this estate keeps re-shipping (a successor reads one file and the history is in the other).
    Absent, the sibling name is used, which is what every pane-less caller already gets.
    """
    if not keep:
        raise Refusal("at least one --keep selector is required; this verb never chooses what to "
                      "drop, and it never empties a STATE file (a role with no STATE is not a state)")
    if cap < 1:
        raise Refusal("the configured STATE read cap must be positive")
    if state_file.is_symlink():
        raise Refusal(f"refusing STATE.md symlink: {state_file}")
    if not state_file.is_file():
        raise Refusal(f"STATE.md is not a regular file: {state_file}")
    archive = archive_path if archive_path is not None else state_file.with_name("STATE-archive.md")
    if archive.resolve() == state_file.resolve():
        raise Refusal(f"the archive IS the state file ({archive}); rotating into itself would append "
                      "the live text to the live text")
    current = read_utf8(state_file, "STATE file")
    if not current:
        raise Refusal(f"STATE file is empty: {state_file}")

    # DEC-018 (DECISION-state-front-matter-20261225): the declared-order FRONT-MATTER is the file's
    # FIRST bytes, is NOT preamble, and is RE-EMITTED by this verb from the ordering the rotation
    # actually produced. A missing block is added losslessly at offset 0 and reported; an invalid
    # `state-order` or a non-monotonic (mixed) file is refused naming the file / the offending seqs.
    fm = edit.prune.ctl_compact.state_front_matter(current, state_file)
    added_front_matter = False
    if fm["present"]:
        order = fm["order_raw"]
        edit.prune.ctl_compact.refuse_mixed_seqs(current, order, state_file)
    else:
        order = edit.prune.ctl_compact.infer_state_order(current)
        added_front_matter = True
    body = edit.prune.ctl_compact.body_without_front_matter(current, fm)
    layout = fm.get("layout") if fm.get("layout") in edit.prune.ctl_compact.STATE_LAYOUT_VALUES \
        else "log"
    existing_seq = fm.get("seq") if fm["present"] else None

    sections = section_spans(body)
    if not sections:
        raise Refusal("STATE.md has no '## ' sections to rotate; use `ctl state edit` for a preamble-only file")
    decisions_file = state_file.with_name("DECISIONS.md")

    kept_spans: list[dict[str, Any]] = []
    for selector in keep:
        span = selector_match(body, sections, selector)
        if ROTATION_POINTER_RE.search(span["text"]):
            raise Refusal(f"selector {selector!r} names the rotation pointer line; it is not a "
                          "section to keep -- the pointer is regenerated by this verb")
        if any(span["start"] == other["start"] for other in kept_spans):
            raise Refusal(f"selector {selector!r} repeats a section already named by --keep")
        kept_spans.append(span)

    for selector in first:
        span = selector_match(body, sections, selector)
        if not any(span["start"] == other["start"] for other in kept_spans):
            raise Refusal(f"--first {selector!r} names a section that is not in --keep; hoisting a "
                          "section that would be dropped anyway is meaningless")
        kept_spans.sort(key=lambda part: part["start"])       # normalise before reordering
        kept_spans.remove(span)
        kept_spans.insert(0, span)

    # DO NOT RE-SORT HERE: the loop above has already produced the caller's order, with every
    # --first section hoisted. A defensive `sorted(...)` at this point SILENTLY DESTROYS the hoist
    # (measured: `--first <newest>` left it last), which is the sort of tidy-up that quietly undoes
    # the one thing the flag exists to do.
    ordered = kept_spans
    dropped = [part for part in sections if not any(part["start"] == kept["start"] for kept in ordered)]
    nothing_to_rotate = False
    # "NOTHING TO ROTATE" IS THE SAME PRE-SATISFIED PRECONDITION AS `no_op` (CTL-182, F3), and it was
    # the SECOND refusal blocking the retry: measured through the real plan/apply pair, the fold
    # succeeded and the identical re-run still raised HERE, before the no-op check could name the
    # fact. Both now fall through to ONE `no_op` report, which `ctl compact --self` honours and
    # `rotate_state --apply` still refuses. An empty file is still refused below, and so is a
    # keep-set that names nothing.
    if not dropped:
        nothing_to_rotate = True

    # A dropped section that holds the ONLY live copy of a binding decision needs the controller to
    # name where it went -- the same rule prune and edit apply.
    for part in dropped:
        warning = decision_warning(part["text"], decisions_file)
        if warning:
            raise Refusal(
                f"rotating away {selector_heading(part)!r} would leave the only live copy of a "
                f"binding decision in the archive: {warning}. Record the decision in DECISIONS.md "
                f"first, or keep that section, or name the pointer with `ctl state edit --pointer`."
            )

    nl = edit._newline_of(body)
    # THE PREAMBLE IS NOT A SECTION, AND IT MUST NOT BE SILENTLY DROPPED (CTL-182).
    #
    # `section_spans` starts at the first `## `, so everything above it -- the file title and, on
    # every real role STATE in this estate, the `Updated:` / `Role:` / `Plan:` / prime / handover
    # AUTHORITY paragraph -- is in neither `kept_text` nor `removed`. The first version of this verb
    # wrote `pointer + kept_text` as the live file and `archive + header + removed` as the archive,
    # so on a real STATE the highest-value bytes in the file were written to NEITHER: they survived
    # only in the timestamped backup, while the live file's pointer line claimed "the exact text, in
    # order" was in the archive (measured 2026-12-24 on edge's real 582 B preamble; `--self` folds
    # through this same verb, so it inherited the defect).
    #
    # The design doc's own premise is that this preamble matters and no section selector can reach it
    # (that is why `ctl state edit` has `--update-preamble`). So the preamble is now carried
    # VERBATIM into the new live file, above the pointer line, by DEFAULT -- dropping it is a
    # deliberate act (`--drop-preamble`), and then it is ARCHIVED, never merely discarded. There is
    # no third option: a rotation writes what it keeps or archives what it does not.
    preamble = body[:sections[0]["start"]]
    # THE PREVIOUS POINTER LINES ARE NOT PREAMBLE (CTL-225 F1, Step 7F): they sit ABOVE the first
    # `## ` heading, so the slice above carries them, and re-emitting a NEW pointer below them
    # stacked one more per rotation (56 lines, 10,056 B on the captured harness-audit session
    # STATE). Strip EVERY pointer wording -- rotate's, compact's, and any frozen PLAN_STAMP form
    # -- in a `while subn` loop, so a file already damaged by the stacking bug recovers in ONE
    # rotation instead of one per pass. Only lines matching the anchored single-line pattern are
    # consumed; the title and authority paragraph between pointers survive verbatim.
    pointer_lines = [match.group(0).rstrip("\r\n")
                     for match in PREAMBLE_POINTER_RE.finditer(preamble)]
    while True:
        preamble, pointer_hits = PREAMBLE_POINTER_RE.subn("", preamble)
        if not pointer_hits:
            break
    if not preamble.strip():
        preamble = ""                                   # nothing but replaced pointers / blank lines
    elif not preamble.endswith("\n"):
        preamble += nl
    kept_text = "".join(part["text"] for part in ordered)
    if kept_text and not kept_text.endswith(("\n", "\r\n")):
        kept_text += nl
    removed = "".join(part["text"] for part in dropped)
    archive_current = archive.read_text(encoding="utf-8") if archive.exists() else ""

    # THE FRONT-MATTER RE-EMITTED FROM THE RESULT. state-seq is preserved (a rotation moves
    # sections, it does not create one): the declared value and the highest heading seq actually in
    # the kept text, whichever is larger -- never invented. The block is checked against the
    # DECLARED order: a rotation whose kept sections are non-monotonic in that order (e.g.
    # `--first` hoisting a newer seq-marked section above older ones on an ascending file) is
    # REFUSED naming the offending seqs (DECISION §3 invariant 5), never written as a mixed file.
    heading_seq = edit.prune.ctl_compact.highest_state_seq(kept_text)
    if existing_seq is not None and existing_seq < heading_seq:
        raise Refusal(
            f"{state_file}: the front-matter declares state-seq {existing_seq} but a kept heading "
            f"declares seq {heading_seq}; the block and the sections disagree")
    seq_for_block = max(existing_seq or 0, heading_seq)
    block = edit.prune.ctl_compact.render_state_front_matter(order, seq_for_block, layout)
    block_prefix = block + nl
    offending = edit.prune.ctl_compact.seq_monotonic_violations(kept_text, order)
    if offending:
        raise Refusal(
            f"{state_file}: the rotation would write a MIXED file -- declares state-order: {order} "
            f"but the kept seqs break it in file order (offending seq(s): "
            f"{', '.join(str(number) for number in offending)}). Keep the sections in source order "
            "(drop --first) or declare the order the rotation produces")

    # CTL-243 (2026-12-29): A NO-OP FOLD WITH STACKED POINTERS MUST STILL COLLAPSE THEM.
    #
    # 7F strips the pointers from `preamble`, but the old `no_op = nothing_to_rotate or ...` made a
    # keep-set equal to the whole file a no-op EVEN WHEN THE STRIP CHANGED THE TEXT: 57 stacked
    # pointer lines (15,668 B) survived a `ctl compact --self` fold whose keep set was the whole
    # file, because both the fold and the append skipped their strips. A file with TWO OR MORE
    # pointer lines above its first section is therefore NOT a no-op: the rewrite drops the stack
    # to ONE pointer and keeps the FIRST pointer verbatim (in place, not re-stamped) -- its archive
    # name and stamp are the ones the live file already points at, so nothing is re-invented. A
    # clean file (0 or 1 pointer) is still a no-op and is not rewritten (idempotence, CTL-182 F3).
    collapse = nothing_to_rotate and len(pointer_lines) >= 2
    pointers_collapsed = len(pointer_lines) - 1 if collapse else 0

    # TWO RENDERINGS, ONE CONSTRUCTOR (PLAN_STAMP). `*_plan` is what the id binds; `*_write` is what
    # the apply lands. Built by the same three functions so they cannot drift apart.
    def _render(stamp: str) -> dict[str, Any]:
        live_preamble = "" if drop_preamble else preamble
        if collapse:
            # Keep the FIRST pointer verbatim; nothing is archived unless --drop-preamble asks.
            pointer = (pointer_lines[0] + nl + nl) if pointer_lines else ""
            archive_t = archive_current
            if drop_preamble and preamble:
                archive_t = archive_current + _archive_header(state_file.name, stamp) + preamble
            return {
                "after_text": block_prefix + pointer + live_preamble + kept_text,
                "archive_text": archive_t,
                "backup_path": _free_backup_path(state_file, stamp),
            }
        # DEC-018: the block is the file's FIRST bytes, above the pointer, in EVERY path -- including
        # `--drop-preamble` (R9): the preamble is the author's text, the block is the tool's.
        return {
            "after_text": block_prefix + _pointer_line(archive.name, stamp, nl) + live_preamble
                          + kept_text,
            "archive_text": archive_current + _archive_header(state_file.name, stamp)
                            + (preamble if drop_preamble else "") + removed,
            "backup_path": _free_backup_path(state_file, stamp),
        }

    plan_form, write_form = _render(PLAN_STAMP), _render(now_utc())
    after_text = write_form["after_text"]
    # A NO-OP IS A FACT, NOT A FAILURE (CTL-182, F3). This used to be a refusal, which made the
    # retry this verb's own caller recommends impossible (see `ctl compact --self`'s fold bridge: run
    # 1 folds and refuses at the pane gate; run 2, identical argv plus a pane, was refused HERE and
    # never reached the gate). The plan therefore CARRIES the fact -- `no_op` with the reason -- and
    # each caller decides: `--self` records it and continues (its precondition is satisfied), while the
    # standalone verb still refuses a caller who asked for an `--apply` that would do nothing.
    no_op = (nothing_to_rotate and not collapse) or after_text == current
    archive_new = write_form["archive_text"]
    backup = write_form["backup_path"]

    before, after = stats(current), stats(after_text)
    over = max(0, after["bytes"] - cap)
    basis = {
        "state_path": str(state_file.resolve()),
        "before": current,
        "after": plan_form["after_text"],
        "cap": cap,
        "keep": keep,
        "first": first,
        "archive": plan_form["archive_text"],
        "backup": plan_form["backup_path"].name,
        "backup_text": current,
    }
    plan_id = "sha256:" + hashlib.sha256(
        json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    receipt = "\n".join([
        f"before: {before['bytes']} B (cap {cap} B), {before['sections']} sections",
        f"keep:   {len(ordered)} section(s), in the order written",
        *[f"  keep    {selector_heading(part)}" for part in ordered],
        *[f"  rotate  {selector_heading(part)}  -{len(part['text'].encode())} B" for part in dropped],
        f"after:  {after['bytes']} B, {after['sections']} sections "
        f"({after['bytes'] - before['bytes']:+d} B)",
        f"archive: {archive} — {len(archive_new.encode())} B after appending {len(dropped)} section(s)",
        f"backup:  {backup} ({len(current.encode())} B of the prior file, written first)",
        (f"over: {over} B (advisory; the controller named what stays)" if over
         else "over: 0 B (within cap)"),
        *([f"pointers collapsed: {len(pointer_lines)} -> 1 (no sections rotate; the first pointer stays)"]
          if collapse else []),
        *(["no-op: the requested keep-set already is the whole file (nothing to write)"] if no_op else []),
        *(["front-matter added: state-order: " + order + ", state-seq: " + str(seq_for_block)]
          if added_front_matter else []),
        f"plan: {plan_id}",
    ])
    return {"state_file": state_file, "after_text": after_text, "receipt": receipt,
            "front_matter_added": added_front_matter, "state_order": order,
            "state_seq": seq_for_block,
            "no_op": no_op, "no_op_reason": (
                "the requested keep-set already is the whole file"
                if no_op else ("the keep-set is the whole file; stacked rotation pointers collapsed "
                               f"{len(pointer_lines)} -> 1" if collapse else None)),
            "archive_path": archive, "archive_text": archive_new,
            "backup_path": backup, "backup_text": current,
            "plan_id": plan_id, "before": before, "after": after, "over": over,
            "kept": [selector_heading(part) for part in ordered],
            "rotated": [selector_heading(part) for part in dropped],
            "pointers_collapsed": pointers_collapsed}


def selector_heading(part: dict[str, Any]) -> str:
    """The section's own heading text, for a receipt a human reads."""
    lines = part["text"].splitlines()
    return lines[0].lstrip("# ").strip() if lines else "(unnamed)"


def rotate_state(state_file: Path, keep: list[str], first: list[str], cap: int,
                 apply_id: str | None = None,
                 archive_path: Path | None = None,
                 drop_preamble: bool = False) -> dict[str, Any]:
    plan = plan_state_rotate(state_file, keep, first, cap, archive_path, drop_preamble)
    if apply_id is not None and plan["no_op"]:
        raise Refusal("nothing would change: the requested keep-set already is the whole file")
    if apply_id is not None:
        if not edit.prune.PLAN_ID_RE.fullmatch(apply_id):
            raise Refusal("--apply needs the sha256 plan id printed by a matching --plan call")
        if apply_id != plan["plan_id"]:
            raise Refusal("the STATE file or the plan inputs changed since --plan; preview again "
                          "before applying (a stale plan is never applied)")
        try:
            # ORDER IS THE SAFETY: backup, then archive, then STATE. Each earlier write is a copy
            # that makes the later one recoverable, so no failure can lose the prior file. A
            # pointer-collapse rewrite (CTL-243) archives nothing unless --drop-preamble asked: its
            # archive_text equals the archive as it stands, so the archive is left untouched.
            write_atomic(plan["backup_path"], plan["backup_text"])
            if plan.get("pointers_collapsed") and not drop_preamble:
                pass
            else:
                write_atomic(plan["archive_path"], plan["archive_text"])
            write_atomic(state_file, plan["after_text"])
        except OSError as error:
            raise Refusal(f"cannot atomically rotate {state_file}: {error}") from error
    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl state rotate",
        description=("Write a FRESH STATE holding only the sections the controller names, moving the "
                     "rest to STATE-archive.md, with a backup of the prior file. No tmux pane, no "
                     "`/compact`: this is the file half of a compaction, performed deliberately."),
    )
    parser.add_argument("--state-dir", metavar="DIR",
                        help="controller state directory containing STATE.md (the ROLE directory)")
    parser.add_argument("--topic", dest="role", metavar="TOPIC",
                        help=("resolve the state directory from the reader's rule for this topic "
                              "(preferred over --state-dir when the topic rotates its own state)"))
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="committed controller defaults that supply the advisory STATE cap")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the receipt and plan id; write nothing")
    mode.add_argument("--apply", metavar="PLAN_ID", help="apply only the matching sha256 id")
    parser.add_argument("--keep", action="append", default=[], metavar="SELECTOR",
                        help="a section that must SURVIVE verbatim in the new live file; repeatable, "
                             "and at least one is required")
    parser.add_argument("--first", action="append", default=[], metavar="SELECTOR",
                        help="hoist a kept section to the top (the forward-relevant one); repeatable")
    parser.add_argument("--drop-preamble", action="store_true",
                        help=("ARCHIVE the text above the first section (the title and the Role:/Plan: "
                              "authority paragraph) instead of carrying it into the new live file. "
                              "By default that text SURVIVES verbatim: no section selector can name "
                              "it, so discarding it silently would lose the highest-value bytes "
                              "(CTL-182)"))
    parser.add_argument("--archive", default="", metavar="NAME",
                        help=("the archive FILE NAME beside STATE (default STATE-archive.md); "
                              "`ctl compact --self` passes its own --archive so the rotation text "
                              "and the appended section land in ONE history, not two"))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.state_dir and not args.role:
        print("ctl state rotate: one of --state-dir (a topic directory) or --topic is required",
              file=sys.stderr)
        return 2
    if args.role:
        base, _source = edit.prune.ctl_compact.compact_write_base(
            Path(args.state_dir).expanduser() if args.state_dir else DEFAULT_STATE_ROOT(),
            args.role)
        state_file = base / "STATE.md"
    else:
        state_file = Path(args.state_dir).expanduser() / "STATE.md"
    try:
        cap = edit.prune.ctl_compact.read_caps(Path(args.defaults))["state"]
        # --archive is a BARE NAME beside STATE, for the same reason `ctl compact`'s write targets
        # are: an archive outside this state directory is a second history a successor will never
        # read with the pointer line that names it.
        archive_path = state_file.with_name(args.archive) if args.archive else None
        plan = rotate_state(state_file, args.keep, args.first, cap, args.apply, archive_path,
                            args.drop_preamble)
    except Refusal as error:
        print(f"ctl state rotate: {error}", file=sys.stderr)
        return 2
    print(plan["receipt"])
    if args.apply is not None:
        print(f"rotated: {state_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
