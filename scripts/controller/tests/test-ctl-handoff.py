#!/usr/bin/env python3
"""``ctl handoff`` — prepend ONE block atomically, without compacting (CTL-157).

The verb exists because a controller that wanted to write a handoff block and NOT compact a pane
had NOTHING, so it hand-assembled the file. The measured failure, verbatim from the `ciu` peer:

    H=.controller-state/ciu/HANDOFF.md && FIRST=$(head -1 $H) && {
      cat /tmp/ci-58-handover.txt; printf '\\n'; tail -n +2 $H; } > /tmp/h.new && mv /tmp/h.new $H

`tail -n +2` chopped #57's header, and the `head -1` that captured it was a dead variable. Two
insertion failures in one session, both SILENT — the file is still valid markdown, only the numbering
is wrong, and the handoff has no second chance.

THIS FILE PROVES THE VERB PREVENTS EXACTLY THAT, so the `tail -n +2` shape is reproduced as the
test's FAILING BASELINE (see `test_the_hand_assembly_baseline_actually_loses_the_header`). A suite
that only showed the verb works would not prove it prevents the failure it was built for.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
HANDOFF_VERB = CONTROLLER / "ctl-handoff.py"

BLOCK_TEMPLATE = """## RESUME HERE #{n} — {stamp} — BLOCK-{n}-MARKER

first action for block {n}
BODY-{n}-ONLY-TEXT stays byte-identical
"""


def load_module():
    """Load the verb by path, registered BEFORE exec (it loads its sibling by name)."""
    spec = importlib.util.spec_from_file_location("ctl_handoff_under_test", HANDOFF_VERB)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ctl_handoff_under_test"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop("ctl_handoff_under_test", None)
        raise
    return module


def make_handoff(tmp_path: Path, count: int = 3, preamble: bool = True) -> Path:
    """A HANDOFF.md whose newest block is #<count> at the TOP, blocks descending below it.

    The shape this estate authors: newest first, so `prepend_handover_block` finds the FIRST
    `## RESUME HERE #` and inserts above it. Each block has a distinct body marker so a document
    that loses its header can be detected by CONTENT, not by a count.
    """
    path = tmp_path / "HANDOFF.md"
    parts = ["# handoff\n\n"] if preamble else []
    for n in range(count, 0, -1):
        parts.append(BLOCK_TEMPLATE.format(n=n, stamp=f"2026-12-{n:02d}T10:00Z"))
        parts.append("\n")
    path.write_text("".join(parts), encoding="utf-8")
    return path


def run(module, capsys, *args: str) -> tuple[int, dict, str]:
    """Run the verb; an argparse refusal is an EXIT CODE, so a witness can assert the message."""
    try:
        code = module.main(list(args))
    except SystemExit as exit_error:                 # argparse: usage error, exit 2, stderr
        code = exit_error.code if isinstance(exit_error.code, int) else 2
    out, err = capsys.readouterr()
    body = json.loads(out) if out.strip() else {}
    return code, body, err


def write_block(tmp_path: Path, n: int, stamp: str = "2026-12-22T22:00Z") -> Path:
    block = tmp_path / f"block-{n}.md"
    block.write_text(BLOCK_TEMPLATE.format(n=n, stamp=stamp), encoding="utf-8")
    return block


def headers(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("## RESUME HERE #")]


def numbers(text: str) -> list[int]:
    """The ENUMERATED numbers, in file order. A `## RESUME HERE #4 — ...` line carries the number
    after the LAST `#`; splitting on the first one yields `# RESUME HERE #4 —` and an IndexError."""
    return [int(line.rsplit("#", 1)[1].split()[0]) for line in headers(text)]


# ---------------------------------------------------------------------------------------------
# THE FAILING BASELINE: the hand-assembly this verb replaces. It must LOSE a header, or the rest
# of this file proves nothing about prevention.
# ---------------------------------------------------------------------------------------------
def test_the_hand_assembly_baseline_actually_loses_the_header(tmp_path):
    """Reproduce the `ciu` peer's exact one-liner and MEASURE the damage it did.

    THE FIXTURE HAS NO `# handoff` PREAMBLE, AND THAT IS THE POINT. A first draft built the handoff
    WITH one, and `tail -n +2` then dropped only that orientation line -- harmless, and the test
    asserted a failure that did not exist. The peer's real file began with a BLOCK HEADER, which is
    the shape `ctl compact` writes when a handoff has never carried a preamble: line 1 IS `#57`, so
    `tail -n +2` deletes the previous newest block's header and leaves its body. Measured by hand
    before this assertion was written:

        ## RESUME HERE #4 / #2 / #1        <- #3's header gone, its body still below
        grep -c '## RESUME HERE' = 3       <- the COUNT says nothing is wrong

    If this test ever stops failing, the failure it models has changed and the verb's justification
    must be re-measured -- so the assertion is on the DAMAGE, not on the command being 'bad'.
    """
    path = make_handoff(tmp_path, count=3, preamble=False)
    before = path.read_text(encoding="utf-8")
    assert before.startswith("## RESUME HERE #3"), "the fixture must begin with a block header"
    new_block = BLOCK_TEMPLATE.format(n=4, stamp="2026-12-22T22:00Z")
    (tmp_path / "new.md").write_text(new_block, encoding="utf-8")
    # THE VERBATIM SHAPE, run through bash so the test cannot 'improve' the idiom on its way in.
    proc = subprocess.run(
        ["bash", "-c", 'cat "$1"; echo; tail -n +2 "$2"',
         "_", str(tmp_path / "new.md"), str(path)],
        capture_output=True, text=True)
    damaged = proc.stdout
    # THE ENUMERATION exposes the damage the count hides.
    assert numbers(damaged) == [4, 2, 1], (
        "the baseline is supposed to lose #3's header; it produced "
        f"{numbers(damaged)} -- if this passes, the modelled failure changed")
    assert damaged.count("## RESUME HERE #") == 3, "the COUNT stays plausible -- that is why it is a proxy"
    # MEASURED, and it is worse than "the header alone": line 1 carried the header AND its marker, so
    # `tail -n +2` deletes both and #3 vanishes whole while its NEIGHBOURS look fine. The file is still
    # valid markdown with a plausible heading count -- the silent shape the ticket names.
    assert "BLOCK-3-MARKER" not in damaged, (
        "line 1 held the header and its marker; both should be gone -- if a fragment survives, the "
        "modelled damage changed")
    assert before.count("## RESUME HERE #") == 3, "the fixture must start with three blocks"


# ---------------------------------------------------------------------------------------------
# THE VERB. Six witnesses, per the ticket's own list.
# ---------------------------------------------------------------------------------------------
def test_the_verb_prepends_one_block_and_keeps_the_old_file_byte_identical(tmp_path, capsys):
    """(1) all four headers present and contiguous; (2) the pre-existing body byte-identical."""
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    before = path.read_text(encoding="utf-8")
    block = write_block(tmp_path, 4)
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, (code, err)
    after = path.read_text(encoding="utf-8")
    assert numbers(after) == [4, 3, 2, 1], f"the sequence is not contiguous-to-highest: {headers(after)}"
    # (2) EVERY pre-existing BYTE survives, in order. This is the property `tail -n +2` breaks.
    # The comparison is on the pre-existing CONTENT from its first line, not on the whole file as
    # one substring: `prepend_handover_block` canonicalises the join (one blank line between blocks)
    # and the fixture writes a trailing newline, so the file as a WHOLE differs by separator bytes
    # while every original line survives. Asserting `before in after` compared separators and called
    # correct behaviour a failure -- the trap this comment exists to stop a successor repeating.
    for line in before.splitlines():
        if line:
            assert line in after, f"the pre-existing line vanished: {line!r}"
    assert after.index("BLOCK-3-MARKER") < after.index("BLOCK-2-MARKER") < after.index("BLOCK-1-MARKER"), \
        "the pre-existing blocks did not keep their order"
    assert numbers(after) == [4, 3, 2, 1]
    # ABOVE THE FIRST BLOCK, with the file's own preamble left where it was. `# handoff` is an
    # orientation line, not a block, and moving it below the new block would be the verb editing text
    # nobody asked it to touch. "Top" means the top OF THE BLOCKS, which is what a successor reads.
    assert after.index("## RESUME HERE #4") < after.index("## RESUME HERE #3"), \
        f"the new block is not above the previous newest: {after[:120]!r}"
    assert after.startswith("# handoff"), "the file's own preamble was moved or rewritten"
    assert body["numbers"] == [4, 3, 2, 1], body
    assert body["written"] == 4 and body["superseded"] == 3, body


def test_a_skipped_number_is_refused_naming_the_obstacle(tmp_path, capsys):
    """(4) a block that would skip a number is refused; nothing is written."""
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    before = path.read_bytes()
    block = write_block(tmp_path, 6)                 # 4 is next; 6 skips 4 and 5
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 2, (code, err)
    assert "must be #4" in err, f"the refusal must name the number that IS next: {err}"
    assert path.read_bytes() == before, "a refusal wrote the file"


def test_the_same_block_twice_is_refused_again_with_evidence(tmp_path, capsys):
    """(3) a second call with the SAME already-applied payload is refused, not silently renumbered.

    This is AGC-62's absorbing state: re-running an applied payload used to read as a retryable
    numbering error, and the caller 'fixed' the number and re-ran — which compacted a pane the
    first run had just freed. The refusal must be about CONTENT, so it cannot hide a real mistake.
    """
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    block = write_block(tmp_path, 4)
    code, _body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, err
    before = path.read_bytes()
    code, _body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 2, (code, err)
    assert "already" in err.lower(), f"the already-applied refusal must SAY so: {err}"
    assert path.read_bytes() == before, "the second call changed the file"


def test_the_atomic_writer_is_used_not_a_shell_rewrite(tmp_path, capsys, monkeypatch):
    """(5) the verb writes through `write_atomic` — the test asserts the CALL, not a temp-file path.

    A `>` rewrite is non-atomic: a failed `mv` leaves half a file. Asserting 'no > rewrite happened'
    is not possible from outside the process, so the witness is the writer actually invoked, which
    is the seam that makes atomicity true.
    """
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    block = write_block(tmp_path, 4)
    calls = []
    real_write = module.ctl_compact.write_atomic

    def spy(target, text):
        calls.append((str(target), len(text.encode())))
        return real_write(target, text)

    monkeypatch.setattr(module.ctl_compact, "write_atomic", spy)
    code, _body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, err
    assert calls == [(str(path), len(path.read_bytes()))], \
        f"the prepend did not go through write_atomic: {calls}"


def test_the_echoed_sequence_matches_a_regrep_of_the_file(tmp_path, capsys):
    """(6) the echoed sequence EQUALS what a re-read of the file enumerates — not a count."""
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    block = write_block(tmp_path, 4)
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, err
    assert body["numbers"] == numbers(path.read_text(encoding="utf-8")), \
        f"the receipt's sequence disagrees with the file: {body['numbers']}"
    assert body["contiguous"] is True, body


def test_the_receipt_contiguous_flag_is_computed_not_hard_coded(tmp_path, capsys):
    """The receipt's `contiguous` must be EVALUATED, not a constant.

    Measured: hard-coding it to `True` left the suite GREEN, because the verb refuses to write a
    holed file, so every successful receipt is contiguous anyway. A flag nothing can falsify is
    decoration -- so this drives the one path that can make it false: a handoff with a PRE-EXISTING
    hole whose block number is still highest + 1. `prepend_handover_block` counts from `max`, so it
    accepts #5 over [4,2,1], and the receipt must then SAY the result is not contiguous.
    """
    module = load_module()
    path = make_handoff(tmp_path, count=4, preamble=False)
    # Remove #3's header line: the `tail -n +2` damage, made durable in the fixture.
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    path.write_text("".join(l for l in lines if not l.startswith("## RESUME HERE #3")),
                    encoding="utf-8")
    block = write_block(tmp_path, 5)
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, (code, err)
    assert body["contiguous"] is False, f"a holed sequence must not report contiguous: {body}"
    assert body["missing"] == [3], f"the receipt must NAME the hole: {body}"


def test_check_reports_the_enumeration_and_refuses_a_hole(tmp_path, capsys):
    """The `--check` gate ENUMERATES. A count would pass this file; the enumeration must not."""
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    code, body, err = run(module, capsys, "--handoff", str(path), "--check")
    assert code == 0, err
    assert body["numbers"] == [3, 2, 1] and body["contiguous"] is True, body
    # The damage the `tail -n +2` baseline produces: a HOLE. A count still says "three headings".
    path.write_text("## RESUME HERE #3\n\nb3\n\n## RESUME HERE #1\n\nb1\n", encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    assert text.count("## RESUME HERE #") == 2, "the fixture must keep the COUNT plausible"
    code, body, err = run(module, capsys, "--handoff", str(path), "--check")
    assert code == 2, (code, err)
    assert "missing [2]" in err, f"the gate must name the HOLE by its number: {err}"
    # THE ROTATION CARVE-OUT, measured on this role's own HANDOFF: a handoff whose oldest blocks were
    # ARCHIVED starts at, say, #19 and is perfectly healthy. Counting 1..highest called that damage.
    path.write_text("## RESUME HERE #3\n\nb3\n\n## RESUME HERE #2\n\nb2\n", encoding="utf-8")
    code, body, err = run(module, capsys, "--handoff", str(path), "--check")
    assert code == 0, f"an archived prefix is NOT a hole: {err}"
    assert body["contiguous"] is True and body["numbers"] == [3, 2], body


def test_a_duplicated_number_is_refused(tmp_path, capsys):
    """Two blocks under one number: a successor cannot tell which is current."""
    module = load_module()
    path = make_handoff(tmp_path, count=2)
    path.write_text(path.read_text(encoding="utf-8") + "\n## RESUME HERE #2\n\nDUP\n", encoding="utf-8")
    code, body, err = run(module, capsys, "--handoff", str(path), "--check")
    assert code == 2, (code, err)
    assert "duplicated [2]" in err, err


def test_plan_only_previews_and_writes_nothing(tmp_path, capsys):
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    before = path.read_bytes()
    block = write_block(tmp_path, 4)
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block),
                          "--plan-only")
    assert code == 0, err
    assert body["plan_only"] is True and body["written"] == 4, body
    assert path.read_bytes() == before, "a preview wrote the file"


def test_a_block_without_a_header_is_refused(tmp_path, capsys):
    """A block a successor cannot identify is not a block."""
    module = load_module()
    path = make_handoff(tmp_path, count=3)
    block = tmp_path / "bad.md"
    block.write_text("no header here, just prose\n", encoding="utf-8")
    before = path.read_bytes()
    code, _body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 2, (code, err)
    assert "RESUME HERE" in err, err
    assert path.read_bytes() == before, "a refusal wrote the file"


def test_a_role_with_no_handoff_gets_its_first_block_created(tmp_path, capsys):
    """CTL-173: the migration found three roles (`core`, `edge`, `hostobs`) with HANDOFF `-`.

    The only verb allowed to write a handoff block REFUSED them with "the handoff file does not
    exist", and no other route exists: `ctl-compact.prepend_handover_block` tolerates a missing
    file but is reachable only through `ctl compact`, which needs a live pane. So a role could
    never be given its first handover, and the migration brief's "it will create it" was false.
    Creating is admitted ONLY for #1.
    """
    module = load_module()
    path = tmp_path / "role" / "HANDOFF.md"
    path.parent.mkdir()
    assert not path.exists()
    block = write_block(tmp_path, 1)
    code, body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 0, (code, err)
    assert body["created"] is True, body
    assert numbers(path.read_text(encoding="utf-8")) == [1]
    assert body["written"] == 1 and body["contiguous"] is True, body


def test_creating_a_handoff_is_refused_for_any_number_but_one(tmp_path, capsys):
    """The counter-case: a missing HANDOFF must NOT be created with #2, or a typo starts a second
    handoff beside the real one and the successor reads the wrong history."""
    module = load_module()
    path = tmp_path / "role" / "HANDOFF.md"
    path.parent.mkdir()
    block = write_block(tmp_path, 2)
    code, _body, err = run(module, capsys, "--handoff", str(path), "--block-file", str(block))
    assert code == 2, (code, err)
    assert "ONLY for block #1" in err, err
    assert not path.exists(), "a refused create still wrote a file"
    # `--check` on a missing file is likewise a refusal, not an empty enumeration that reads as
    # "a handoff with zero blocks".
    code, _body, err = run(module, capsys, "--handoff", str(path), "--check")
    assert code == 2, (code, err)
    assert "nothing to enumerate" in err, err
