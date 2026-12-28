#!/usr/bin/env python3
"""``ctl state edit`` — selective, caller-directed rewriting of STATE.md in ONE atomic apply (CTL-175).

WHY THIS EXISTS. Before this verb a controller had exactly two ways to change STATE: `ctl state
prune`, which can only DELETE whole sections or replace them with a one-line pointer, and
`ctl compact`, which writes a WHOLE new STATE and needs a live tmux pane. So a single stale FACT —
an authority line naming a dead controller, a path that no longer exists — could not be corrected by
any verb at all. The migration measured the consequence: stale lines in `core`, `edge`, `platform`
and `assay` STATE had to be carried in handover blocks and left WRONG IN PLACE, waiting for that
role's next full compaction.

The operator's rule (2026-12-23): *"we need selective, smart rewriting of state. decide which part
needs deletion, rewrite/update, add … this is high level controller work which our tool should
support … we must not use mechanical stupid actions on high level information."* This verb never
chooses a victim and never applies a rule of its own: every operation is stated by the caller, and
the verb only makes the stated operations CORRECT and ATOMIC.

CONTRACTS (all inherited from `ctl state prune`, which shares this machinery):

- **Content comes by FILE, never on the command line.** Output tokens are the expensive part of a
  controller's turn; a controller writing a section to a file was going to write those bytes once.
  Re-emitting them in argv doubles them. The receipt prints only the DELTA, never the result.
- **`--plan` writes nothing** and prints a `sha256:` id bound to the exact before-bytes, every
  operation, the cap and the archive text. `--apply <id>` recomputes the plan and accepts only the
  matching id, so a STATE that moved under us is a REFUSAL, not a silent write against stale bytes.
- **Archive first.** Every removed or replaced section's OLD text is appended to `STATE-archive.md`
  in the SAME apply, and the archive is written BEFORE STATE, so a failed archive can never leave
  text deleted-and-unarchived (CTL-133's rule, generalised to every destructive op here).
- **Ambiguity is refused.** A selector matching more than once, an `--update` whose `--match` hits
  more than one line, overlapping spans, a removal that would lose the only live copy of a binding
  decision, or a removal of the newest section — each is a refusal naming what to supply instead.
- **The verb never invents an operation.** With no operation stated it refuses; it has no
  "tidy up" mode and no automatic under-cap pass.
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


def DEFAULT_STATE_ROOT() -> Path:
    """`<repo>/.controller-state`, the same default ctl-prime resolves (one convention, not two)."""
    return SCRIPT_DIR.parent.parent / ".controller-state"


def _load_prune_machinery() -> Any:
    """Load `ctl-state-prune.py` by path for its selectors, span finder and atomic writer.

    ONE implementation of "what a selector means" and "how a state file is replaced". A second copy
    here would drift from prune, which is the defect class this estate keeps re-shipping
    (`ctl-session` vs `resume-read`, CTL-170; the prime's persistence table, CTL-176).
    """
    name = "ctl_state_edit_prune_source"
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / "ctl-state-prune.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl state edit: cannot load ctl-state-prune.py (the selector authority)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module          # registered before execution, as the import machinery does
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


prune = _load_prune_machinery()
# The operation keys, so a caller (and a test) builds the dict in one shape instead of guessing it.
# DEC-018 (DECISION-state-front-matter-20261225): the front-matter block is the TOOL'S; the two
# front-matter operations are the migration/rollback verbs, never a content edit.
OPS_KEYS = ("remove", "pointer", "replace", "update", "update-preamble", "append", "insert-before",
            "declare-order", "declare-layout", "remove-front-matter")
fm_helpers = prune.ctl_compact
Refusal = prune.Refusal
section_spans = prune.section_spans
pointer_spans = prune._pointer_spans
selector_match = prune._selector_match
read_utf8 = prune.read_utf8
write_atomic = prune.write_atomic
now_utc = prune.now_utc
decision_warning = prune.decision_warning
ROTATION_POINTER_RE = prune.ROTATION_POINTER_RE
section_heading = prune._section_heading
stats = prune._stats


def _content(path_value: str, label: str) -> str:
    """The replacement text a caller supplied, read as UTF-8 and refused if empty."""
    path = Path(path_value).expanduser()
    text = read_utf8(path, label)
    if not text.strip():
        raise Refusal(f"{label} {path} is empty; a rewrite that writes nothing is a removal (use --remove)")
    return text


def _newline_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


# THE PLAN ID MUST NOT DEPEND ON THE CLOCK (measured defect, 2026-12-23). `--plan` prints the id and
# `--apply <id>` re-plans and compares. The archive header carries `now_utc()` at MINUTE resolution,
# so two `--plan` calls on a byte-identical file one minute apart produced different ids
# (`bb4475bd…` at 23:33, `200fede6…` at 23:34), and the documented two-step flow was refused with
# "the STATE file or the plan inputs changed since --plan" when NOTHING had moved. The clock is an
# OUTPUT of the plan, not an input: it decides the stamp written into the archive at apply time.
# So every derived text is built ONCE by a template function, hashed with this placeholder, and
# re-rendered with the real stamp for the write -- one constructor for both, so they cannot drift.
PLAN_STAMP = "<<plan-stamp>>"


def _archive_header(state_name: str, stamp: str) -> str:
    return (
        f"\n\n# Rewritten out of {state_name} by ctl state edit at {stamp} "
        f"(the exact superseded text follows, in order; archived so a deliberate rewrite stays "
        f"recoverable).\n\n"
    )


def plan_state_edit(state_file: Path, ops: dict[str, list[tuple[str, ...]],], cap: int) -> dict[str, Any]:
    """Resolve every stated operation against ONE read of STATE.md, then return one proposed result."""
    total = sum(len(v) for v in ops.values())
    if total == 0:
        raise Refusal("at least one operation is required; this verb never chooses an edit")
    if cap < 1:
        raise Refusal("the configured STATE read cap must be positive")
    if state_file.is_symlink():
        raise Refusal(f"refusing STATE.md symlink: {state_file}")
    if not state_file.is_file():
        raise Refusal(f"STATE.md is not a regular file: {state_file}")
    current = read_utf8(state_file, "STATE file")
    if not current:
        raise Refusal(f"STATE file is empty: {state_file}")

    # DEC-018: the declared-order front-matter block at the file's FIRST bytes. Every content op
    # below acts on the BODY only, so no content verb can edit (or archive as if it were preamble)
    # a front-matter line; the two front-matter ops --declare-order / --remove-front-matter -- are
    # the only ones that change it, and a missing block is ADDED (lossless, offset 0) by the write.
    fm = fm_helpers.state_front_matter(current, state_file)
    declared = ops.get("declare-order", [])
    declared_order = declared[0][0] if declared else None
    if declared and declared_order not in fm_helpers.STATE_ORDER_VALUES:
        raise Refusal(f"--declare-order {declared_order!r} is not one of the two valid values: "
                      f"{fm_helpers.STATE_ORDER_VALUES_TEXT}")
    declared_layout_ops = ops.get("declare-layout", [])
    declared_layout = declared_layout_ops[0][0] if declared_layout_ops else None
    if declared_layout is not None and declared_layout not in fm_helpers.STATE_LAYOUT_VALUES:
        raise Refusal(f"--declare-layout {declared_layout!r} is not one of the valid values: "
                      f"{', '.join(fm_helpers.STATE_LAYOUT_VALUES)}")
    remove_front_matter = bool(ops.get("remove-front-matter"))
    if remove_front_matter and declared_layout is not None:
        raise Refusal("--declare-layout cannot combine with --remove-front-matter: a removed block "
                      "declares no layout")
    body = fm_helpers.body_without_front_matter(current, fm)
    inferred = fm_helpers.infer_state_order(body)
    # The ordering this edit will DECLARE: the caller's, else an existing block's, else inferred
    # (which is only legal with --declare-order on an add, and with --remove-front-matter on a
    # rollback, where the block simply goes away).
    added_front_matter = False
    if fm["present"] and remove_front_matter:
        order_for_newest = fm["order_raw"]
        layout_for_result = None
        new_block = ""
    elif fm["present"]:
        order_for_newest = declared_order or fm["order_raw"]
        if order_for_newest != fm["order_raw"]:
            # A re-declaration is legal only where the body is monotonic in the NEW order.
            fm_helpers.refuse_mixed_seqs(body, order_for_newest, state_file)
        else:
            fm_helpers.refuse_mixed_seqs(body, order_for_newest, state_file)
        layout_for_result = declared_layout or (
            fm.get("layout") if fm.get("layout") in fm_helpers.STATE_LAYOUT_VALUES else "log")
        new_block = fm_helpers.state_front_matter_for_result(
            order_for_newest,
            fm["seq"] if fm["seq"] is not None else fm_helpers.highest_state_seq(body), fm,
            declared_layout)
    else:
        if remove_front_matter:
            raise Refusal(f"{state_file} has no front-matter block to remove")
        # CHOOSING the order is a judgement the tool never makes (DECISION §5): the PLAN reports
        # what it WOULD add from the inferred order and the caller's declaration makes it appliable
        # -- without `--declare-order` the apply is refused (see `needs_declare_order` below).
        order_for_newest = declared_order or inferred
        layout_for_result = declared_layout or "log"
        new_block = fm_helpers.render_state_front_matter(order_for_newest,
                                                         fm_helpers.highest_state_seq(body),
                                                         layout_for_result)
        added_front_matter = True
    needs_declare_order = (not fm["present"]) and (not remove_front_matter) and declared_order is None
    if (fm["present"] and declared_layout is not None and not remove_front_matter
            and declared_layout == fm.get("layout")
            and not any(ops.get(key) for key in ("remove", "pointer", "replace", "update",
                                                  "update-preamble", "append", "insert-before",
                                                  "declare-order"))):
        raise Refusal(f"{state_file} already declares state-layout: {declared_layout}; "
                      "nothing to do")

    sections = section_spans(body)
    # DECISION §3 invariant 6 (R8): the "never remove the newest section" guard takes newest from
    # the DECLARED order -- the highest `seq N` heading, else the END for ascending / the START for
    # descending -- never `sections[-1]` by position.
    newest_start = fm_helpers.newest_section_start(
        fm_helpers.section_seq_list(body), order_for_newest) if sections else -1
    if newest_start == -1:
        newest_start = None
    decisions_file = state_file.with_name("DECISIONS.md")

    # PHASE 1 — resolve EVERY operation to a span (or an insertion point) before building output.
    # Nothing below writes; every refusal is decidable from this read alone.
    edits: list[dict[str, Any]] = []          # span replacements, sorted by start
    inserts: list[dict[str, Any]] = []        # zero-width insertions, keyed to an anchor start
    receipts: list[str] = []
    archived: list[str] = []                  # old text owed to STATE-archive.md, in order

    def _claim(span: dict[str, Any], selector: str, kind: str) -> None:
        for other in edits:
            if other["span"]["start"] == span["start"]:
                raise Refusal(f"multiple operations identify the same section ({selector!r}, {kind})")
            if other["span"]["start"] < span["end"] and span["start"] < other["span"]["end"]:
                raise Refusal(f"operation {selector!r} ({kind}) overlaps another operation's section")

    for (selector,) in ops["remove"]:
        span = selector_match(body, sections, selector)
        _claim(span, selector, "remove")
        if ROTATION_POINTER_RE.search(span["text"]):
            raise Refusal(f"selector {selector!r} would remove the STATE rotation pointer line")
        if decision_warning(span["text"], decisions_file):
            raise Refusal(f"selector {selector!r} would remove the only live copy of a binding "
                          f"decision; use --pointer {selector} <DECISIONS.md or tracked-doc pointer>")
        if newest_start is not None and span["start"] == newest_start:
            raise Refusal(f"selector {selector!r} would remove the newest section; use "
                          f"--pointer {selector} <pointer> to keep its heading")
        archived.append(span["text"])
        edits.append({"span": span, "new": "", "kind": "remove", "selector": selector})
        receipts.append(f"remove    {selector}  -{len(span['text'].encode())} B")

    for selector, pointer in ops["pointer"]:
        span = selector_match(body, sections, selector)
        _claim(span, selector, "pointer")
        if not pointer.strip() or "\n" in pointer or "\r" in pointer:
            raise Refusal(f"pointer for {selector!r} must be one non-empty line")
        nl = _newline_of(span["text"])
        new = section_heading(span["text"]) + nl + nl + f"Pointer: {pointer}" + nl
        archived.append(span["text"])
        edits.append({"span": span, "new": new, "kind": "pointer", "selector": selector})
        delta = len(new.encode()) - len(span["text"].encode())
        receipts.append(f"pointer   {selector}  {delta:+d} B  -> {pointer}")

    for selector, content_path in ops["replace"]:
        span = selector_match(body, sections, selector)
        _claim(span, selector, "replace")
        body = _content(content_path, "replacement content")
        nl = _newline_of(span["text"])
        if not body.endswith(("\n", "\r\n")):
            body += nl
        archived.append(span["text"])
        edits.append({"span": span, "new": body, "kind": "replace", "selector": selector})
        receipts.append(f"replace   {selector}  {len(body.encode()) - len(span['text'].encode()):+d} B")

    for selector, match, content_path in ops["update"]:
        span = selector_match(body, sections, selector)
        _claim(span, selector, "update")
        replacement = _content(content_path, "replacement line").rstrip("\r\n")
        if "\n" in replacement or "\r" in replacement:
            raise Refusal(f"an --update replacement must be ONE line; {content_path} has several "
                          "(use --replace for a whole section)")
        lines = span["text"].splitlines(keepends=True)
        nl = _newline_of(span["text"])
        hits = [index for index, line in enumerate(lines) if match in line]
        if len(hits) != 1:
            raise Refusal(f"--update {selector} --match {match!r} matched {len(hits)} line(s) inside "
                          "the section; it must match EXACTLY ONE (an ambiguous edit is refused, "
                          "never resolved by taking the first)")
        index = hits[0]
        old_line = lines[index]
        lines[index] = replacement + (nl if old_line.endswith(("\n", "\r\n")) else "")
        new = "".join(lines)
        archived.append(span["text"])
        edits.append({"span": span, "new": new, "kind": "update", "selector": selector})
        # The FILE line, not the section-relative one: a human looking for the line they just
        # changed opens the file in an editor and counts from the top, so a section-relative index
        # makes them do arithmetic against a heading they then have to find.
        file_line = body[:span["start"]].count("\n") + index + 1
        receipts.append(f"update    {selector}  line {file_line}  "
                        f"{len(new.encode()) - len(span['text'].encode()):+d} B")

    # THE PREAMBLE: the bytes BEFORE the first `## ` section. Every contaminated authority line the
    # migration measured sits here -- edge STATE:3 "Role: sub-controller of vbpub-main-controller …
    # Plan: ../PROGRAM-2026-11-24/PLAN-edge.md" is the whole role statement -- and NO section selector
    # can reach it, so without this operation the verb could not fix the very line that motivated it.
    for match, content_path in ops["update-preamble"]:
        first = sections[0]["start"] if sections else len(body)
        head = body[:first]
        replacement = _content(content_path, "replacement line").rstrip("\r\n")
        if "\n" in replacement or "\r" in replacement:
            raise Refusal(f"an --update-preamble replacement must be ONE line; {content_path} has "
                          "several (use --replace for a whole section)")
        lines = head.splitlines(keepends=True)
        nl = _newline_of(head)
        hits = [index for index, line in enumerate(lines) if match in line]
        if len(hits) != 1:
            # DEC-018: a front-matter line is the TOOL'S and is not in the preamble (the block was
            # stripped from `body`), so naming one matches nothing and refuses here -- no content
            # verb may edit a front-matter line.
            if any(match in line for line in fm["block"].splitlines()):
                raise Refusal(f"--update-preamble --match {match!r} names a front-matter line; the "
                              "front-matter block is written by ctl and no content verb may edit it")
            raise Refusal(f"--update-preamble --match {match!r} matched {len(hits)} line(s) in the "
                          "preamble; it must match EXACTLY ONE (an ambiguous edit is refused)")
        index = hits[0]
        old_line = lines[index]
        lines[index] = replacement + (nl if old_line.endswith(("\n", "\r\n")) else "")
        new_head = "".join(lines)
        span = {"start": 0, "end": first, "text": head}
        edits.append({"span": span, "new": new_head, "kind": "update-preamble", "selector": "preamble"})
        archived.append(head)
        receipts.append(f"update    preamble  line {index + 1}  "
                        f"{len(new_head.encode()) - len(head.encode()):+d} B")

    next_seq_value = [max(fm["seq"] or 0 if fm["present"] else 0,
                          fm_helpers.highest_state_seq(body))]

    def _stamped(content_path: str, label: str) -> str:
        content = _content(content_path, label)
        if fm_helpers.FRONT_MATTER_HEADER_RE.match(content.lstrip().splitlines()[0] if content.strip() else ""):
            raise Refusal(f"{content_path}: content may not carry a front-matter block; the block "
                          "is the tool's")
        if content.lstrip().startswith("## "):
            # DEC-018: an inserted section is assigned the next monotonic seq (the block re-emitted
            # below carries state-seq == max heading seq in the SAME file, R2).
            if not remove_front_matter:
                next_seq_value[0] += 1
                first, newline, rest = content.partition("\n")
                content = fm_helpers.stamp_state_seq(first, next_seq_value[0]) + newline + rest
        return content

    for anchor, content_path in ops["append"]:
        text_body = _stamped(content_path, "inserted section")
        if not text_body.lstrip().startswith("## "):
            raise Refusal(f"the appended content in {content_path} must start with a '## ' heading")
        nl = _newline_of(body)
        text = text_body if text_body.endswith(("\n", "\r\n")) else text_body + nl
        if anchor == "eof":
            at = len(body)
        else:
            span = selector_match(body, sections, anchor)
            at = span["end"]
        inserts.append({"at": at, "text": nl + text, "kind": "append", "selector": anchor})
        receipts.append(f"append    after {anchor}  +{len((nl + text).encode())} B")

    for anchor, content_path in ops["insert-before"]:
        text_body = _stamped(content_path, "inserted section")
        if not text_body.lstrip().startswith("## "):
            raise Refusal(f"the inserted content in {content_path} must start with a '## ' heading")
        span = selector_match(body, sections, anchor)
        nl = _newline_of(body)
        text = text_body if text_body.endswith(("\n", "\r\n")) else text_body + nl
        inserts.append({"at": span["start"], "text": text + nl, "kind": "insert-before",
                        "selector": anchor})
        receipts.append(f"insert    before {anchor}  +{len((text + nl).encode())} B")

    # PHASE 2 — one ordered splice over the BODY. Replacements and insertions are applied against
    # ORIGINAL offsets in a single pass, so no operation can act on text another operation produced
    # (that would make the plan id depend on operation ORDER, which a shared-state edit must never
    # do). The front-matter block is NOT part of the splice -- content verbs act on the body only.
    events: list[tuple[int, int, str]] = [(e["span"]["start"], e["span"]["end"], e["new"]) for e in edits]
    events += [(i["at"], i["at"], i["text"]) for i in inserts]
    events.sort(key=lambda event: (event[0], event[1]))
    out: list[str] = []
    cursor = 0
    for start, end, new in events:
        if start < cursor:
            raise Refusal("two operations resolve to overlapping byte ranges; each edit must target "
                          "its own part of the file")
        out.append(body[cursor:start])
        out.append(new)
        cursor = end
    out.append(body[cursor:])
    after_body = "".join(out)
    if not remove_front_matter:
        # DECISION §3 invariant 5: the file the edit would write must be MONOTONIC in the declared
        # order (`--insert-before` of a newer-stamped section before an older one on an ascending
        # file, or a `--declare-order` that contradicts the body) -- refused naming the seqs.
        fm_helpers.refuse_mixed_seqs(after_body, order_for_newest, state_file)
        if new_block:
            final_seq = max(fm["seq"] or 0 if fm["present"] else 0,
                            next_seq_value[0] if ops["append"] or ops["insert-before"] else 0,
                            fm_helpers.highest_state_seq(after_body))
            new_block = fm_helpers.render_state_front_matter(
                order_for_newest, final_seq, layout_for_result or "log")
        after_text = new_block + ("\n" if new_block else "") + after_body
    else:
        after_text = after_body
    if after_text == current:
        raise Refusal("the stated operations would leave STATE.md byte-identical; nothing to do")
    if needs_declare_order:
        # The PLAN reports the would-be block and REFUSES to apply without the caller's ordering,
        # because choosing the order is a judgement (DECISION §5). The plan id binds `after_text`
        # (the inferred block), and the caller re-plans with --declare-order to apply.
        pass

    # PHASE 3 — the archive, built from the SAME old spans the `after` text was built from, so an
    # --apply can never archive one thing and delete another.
    archive = state_file.with_name("STATE-archive.md")
    archive_current = archive.read_text(encoding="utf-8") if archive.exists() else ""
    archive_body = "".join(archived)
    # The STAMP-FREE form is what the plan id binds; the stamped form is what the apply writes.
    # See PLAN_STAMP: an id that moves with the wall clock refuses its own apply across a minute.
    archive_plan = (archive_current + _archive_header(state_file.name, PLAN_STAMP) + archive_body
                    if archived else archive_current)
    archive_new = (archive_current + _archive_header(state_file.name, now_utc()) + archive_body
                   if archived else archive_current)

    before, after = stats(current), stats(after_text)
    over = max(0, after["bytes"] - cap)
    try:
        decisions_snapshot = decisions_file.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        decisions_snapshot = None
    basis = {
        "state_path": str(state_file.resolve()),
        "before": current,
        "after": after_text,
        "cap": cap,
        "decisions": decisions_snapshot,
        "ops": {key: [list(item) for item in ops[key]] for key in ops},
        # THE STAMP-FREE ARCHIVE (PLAN_STAMP): the id binds WHAT would be appended, never WHEN.
        "archive": archive_plan,
    }
    plan_id = "sha256:" + hashlib.sha256(
        json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if added_front_matter and not remove_front_matter:
        fm_line = (f"front-matter: absent -> will add \"state-order: {order_for_newest}, "
                   f"state-seq: {fm_helpers.highest_state_seq(after_body)}, "
                   f"state-layout: {layout_for_result or 'log'}\"")
        if needs_declare_order:
            fm_line += (" -- REFUSED to apply without --declare-order ascending|descending")
    elif remove_front_matter and fm["present"]:
        fm_line = "front-matter: present -> will remove"
    elif fm["present"]:
        fm_line = (f"front-matter: present (state-order: {order_for_newest}, state-seq: "
                   f"{fm['seq'] if fm['seq'] is not None else fm_helpers.highest_state_seq(after_body)}, "
                   f"state-layout: {layout_for_result})")
    else:
        fm_line = "front-matter: absent (unchanged)"
    receipt = "\n".join([
        f"before: {before['bytes']} B (cap {cap} B), {before['sections']} sections",
        fm_line,
        *receipts,
        f"after: {after['bytes']} B, {after['sections']} sections "
        f"({after['bytes'] - before['bytes']:+d} B)",
        (f"archive: {archive} — {len(archive_new.encode())} B after appending "
         f"{len(archived)} superseded section(s)") if archived else "archive: nothing to archive",
        (f"over: {over} B (advisory; caller-directed edits only)" if over
         else "over: 0 B (within cap)"),
        f"plan: {plan_id}",
    ])
    return {"state_file": state_file, "after_text": after_text, "receipt": receipt,
            "archive_path": archive, "archive_text": archive_new if archived else None,
            "plan_id": plan_id, "before": before, "after": after, "over": over,
            "front_matter_added": added_front_matter,
            "front_matter_removed": remove_front_matter and fm["present"],
            "needs_declare_order": needs_declare_order,
            "inferred_order": inferred, "state_order": order_for_newest,
            "state_layout": layout_for_result}


def edit_state(state_file: Path, ops: dict[str, list[tuple[str, ...]]], cap: int,
               apply_id: str | None = None) -> dict[str, Any]:
    plan = plan_state_edit(state_file, ops, cap)
    if apply_id is not None:
        if plan.get("needs_declare_order"):
            raise Refusal(
                f"{state_file} has no front-matter block; applying an add needs the caller's "
                f"ordering: re-run with --declare-order ascending|descending (inferred: "
                f"{plan['inferred_order']})")
        if not prune.PLAN_ID_RE.fullmatch(apply_id):
            raise Refusal("--apply needs the sha256 plan id printed by a matching --plan call")
        if apply_id != plan["plan_id"]:
            raise Refusal("the STATE file or the plan inputs changed since --plan; preview again "
                          "before applying (a stale plan is never applied)")
        try:
            # ARCHIVE FIRST, exactly as prune: a failed archive leaves STATE untouched, so no
            # failure can leave text rewritten-away AND unarchived.
            if plan["archive_text"] is not None:
                plan["archive_path"].parent.mkdir(parents=True, exist_ok=True)
                write_atomic(plan["archive_path"], plan["archive_text"])
            write_atomic(state_file, plan["after_text"])
        except OSError as error:
            raise Refusal(f"cannot atomically replace {state_file}: {error}") from error
    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl state edit",
        description=("Plan or atomically apply CALLER-STATED rewrites of STATE.md: remove sections, "
                     "replace them, update one line inside one, append or insert new ones. It never "
                     "chooses an edit, never invents content and never runs a mechanical pass."),
    )
    parser.add_argument("--state-dir", metavar="DIR",
                        help="controller state directory containing STATE.md (the ROLE directory)")
    # A ROLE APPLIES ITS OWN EDIT FROM ITS OWN SEAT (the operator's exclusivity rule). `--role` asks
    # the reader's own authority (`ctl-compact.role_base`) for the base it SERVES, so a controller
    # never has to know, or guess, whether its STATE lives in its role directory or a session
    # directory -- and a peer editing another role's STATE has to say so explicitly instead of
    # defaulting into it.
    parser.add_argument("--topic", "--role", dest="role", metavar="TOPIC",
                        help=("resolve the state directory from the reader's rule for this topic "
                              "(session dir when registered, else the topic directory); preferred "
                              "over --state-dir when the topic is running its own edit"))
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="committed controller defaults that supply the advisory STATE cap")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the receipt and plan id; write nothing")
    mode.add_argument("--apply", metavar="PLAN_ID",
                      help=("apply only the matching sha256 id from --plan. RESTATE THE OPS BESIDE "
                            "IT: the id alone refuses with 'at least one operation is required', "
                            "because the operations ARE the plan's basis and an id without them "
                            "cannot be checked against the file. `--apply` REPLACES `--plan`, it is "
                            "not added to it"))
    parser.add_argument("--remove", action="append", default=[], metavar="SELECTOR",
                        help="remove a whole section (archived); repeatable")
    parser.add_argument("--pointer", action="append", nargs=2, default=[],
                        metavar=("SELECTOR", "TEXT"),
                        help="replace a section's body with one pointer line; repeatable")
    parser.add_argument("--replace", action="append", nargs=2, default=[],
                        metavar=("SELECTOR", "FILE"),
                        help="replace a whole section with the text in FILE; repeatable")
    parser.add_argument("--update", action="append", nargs=3, default=[],
                        metavar=("SELECTOR", "MATCH", "FILE"),
                        help=("replace the ONE line inside SELECTOR's section that contains MATCH "
                              "with the one line in FILE -- the repointing operation. Repeatable "
                              "ACROSS sections, but ONE operation per section per plan (two "
                              "overlapping edits of one section are ambiguous and refused, so two "
                              "stale lines in one section need two applies)"))
    parser.add_argument("--update-preamble", action="append", nargs=2, default=[],
                        metavar=("MATCH", "FILE"),
                        help=("replace the ONE line in the PREAMBLE (before the first '## ') that "
                              "contains MATCH -- the role/authority line lives there; repeatable"))
    parser.add_argument("--append", action="append", nargs=2, default=[],
                        metavar=("AFTER", "FILE"),
                        help=("insert a new section (FILE must start with a '## ' heading) after the "
                              "named section, or after 'eof'; repeatable"))
    parser.add_argument("--insert-before", action="append", nargs=2, default=[],
                        metavar=("SELECTOR", "FILE"),
                        help="insert a new section before the named one; repeatable")
    # DEC-018: the front-matter block is the tool's. --declare-order is the MIGRATION verb's
    # judgement (and the re-declaration of an existing block); --remove-front-matter is the rollback.
    parser.add_argument("--declare-order", choices=("ascending", "descending"), metavar="ORDER",
                        help=("declare the ordering the STATE front-matter block should carry "
                              "(ascending: newest section LAST; descending: newest section FIRST). "
                              "REQUIRED to apply when the file has no block; also re-declares an "
                              "existing one (refused if the body would break it)"))
    parser.add_argument("--declare-layout", choices=("log", "flat", "standing+log"),
                        metavar="LAYOUT",
                        help=("declare the advisory state-layout the STATE front-matter block "
                              "carries (log | flat | standing+log; CTL-234). Accepted alone to "
                              "correct an existing block's layout line; with --declare-order on a "
                              "blockless file it is the layout the added block carries; the same "
                              "value on an existing block is refused as nothing to do"))
    parser.add_argument("--remove-front-matter", action="store_true",
                        help="remove the STATE front-matter block (rollback of a migration); the "
                             "content bytes are untouched")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.state_dir and not args.role:
        print("ctl state edit: one of --state-dir (a role directory) or --role is required",
              file=sys.stderr)
        return 2
    if args.role:
        base, _source = prune.ctl_compact.compact_write_base(
            Path(args.state_dir).expanduser() if args.state_dir else DEFAULT_STATE_ROOT(),
            args.role)
        state_file = base / "STATE.md"
    else:
        state_file = Path(args.state_dir).expanduser() / "STATE.md"
    ops: dict[str, list[tuple[str, ...]]] = {
        "remove": [(selector,) for selector in args.remove],
        "pointer": [(selector, text) for selector, text in args.pointer],
        "replace": [(selector, path) for selector, path in args.replace],
        "update": [(selector, match, path) for selector, match, path in args.update],
        "update-preamble": [(match, path) for match, path in args.update_preamble],
        "append": [(anchor, path) for anchor, path in args.append],
        "insert-before": [(selector, path) for selector, path in args.insert_before],
        "declare-order": [(args.declare_order,)] if args.declare_order else [],
        "declare-layout": [(args.declare_layout,)] if args.declare_layout else [],
        "remove-front-matter": [("remove",)] if args.remove_front_matter else [],
    }
    try:
        cap = prune.ctl_compact.read_caps(Path(args.defaults))["state"]
        plan = edit_state(state_file, ops, cap, args.apply)
    except Refusal as error:
        print(f"ctl state edit: {error}", file=sys.stderr)
        return 2
    print(plan["receipt"])
    if args.apply is not None:
        print(f"applied: {state_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
