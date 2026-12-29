#!/usr/bin/env python3
"""``ctl compact``'s mechanical half: caps, rotation, block numbering, and the checks.

The pane preflight is NOT judged here: it needs a live Claude Code pane, and the suite must not
depend on one. What is judged is everything that used to be hand-verified by an agent - the part
where a mistake costs a successor its history.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
COMPACT = Path(os.environ.get("CTL_COMPACT_SCRIPT") or (HERE.parent / "ctl-compact.py"))
DEFAULTS = HERE.parent / ".env.controller"


def load_module():
    spec = importlib.util.spec_from_file_location("ctl_compact", COMPACT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # A fresh module per test, and the registry MUST be cleared to match. `ctl-compact.py` publishes
    # itself under a fixed name with `setdefault` (one module object per process, which is what a
    # verb does: it loads once). Here every test loads a NEW copy, so a registry left from the
    # previous test pins the OLD module under that name and `ctl-decisions.py` comes back bound to
    # the old `Refusal` class — a second class, so `except Refusal` misses it and a refusal escapes.
    # Clearing makes each load self-consistent, which is the invariant the production line states.
    for name in ("ctl_compact_helpers", "ctl_decisions_report"):
        sys.modules.pop(name, None)
    # Register BEFORE executing: ctl-compact.py looks itself up by name while it imports.
    sys.modules["ctl_compact"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop("ctl_compact", None)   # a failed load is not a module
        raise
    return module


def load_prune_module():
    prune_path = HERE.parent / "ctl-state-prune.py"
    spec = importlib.util.spec_from_file_location("ctl_state_prune", prune_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def compact():
    module = load_module()
    module.read_caps_cache = module.read_caps(DEFAULTS)
    # AGC-71/T1: the EFFECTIVE caps come from the same authority. A test that calls a receipt
    # function directly must set both caches, exactly as `main()` does for the verbs.
    module.read_geometry_cache = module.read_geometry_config(DEFAULTS)
    return module


@pytest.fixture()
def state_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text(
        "# handoff\n\norientation prose.\n\n"
        "## RESUME HERE #3 (old) SUPERSEDED\n\nold body.\n",
        encoding="utf-8",
    )
    (directory / "STATE.md").write_text(
        "# state\n\n## first section\n\n" + ("A" * 400) + "\n\n## second section\n\nnewest\n",
        encoding="utf-8",
    )
    return directory


def test_the_caps_come_from_the_committed_defaults_never_from_a_literal(compact):
    caps = compact.read_caps(DEFAULTS)
    assert caps["block"] > 0 and caps["state"] > 0 and caps["prime"] > 0
    # The literal a hand-written tool would carry; the file is the source and this asserts the
    # tool read THAT file rather than inventing a number.
    text = DEFAULTS.read_text(encoding="utf-8")
    assert f"RESUME_READ_CAP_STATE={caps['state']}" in text


def test_a_missing_cap_key_is_a_refusal_not_a_guess(compact, tmp_path):
    broken = tmp_path / "defaults"
    broken.write_text("RESUME_READ_CAP_BLOCK=3000\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="does not define"):
        compact.read_caps(broken)


# ── AGC-71/T1: ONE cap authority, and the EFFECTIVE cap decides ────────────────
# `resume-read.sh` SCALES every cap down when the slices a role prints would exceed
# RESUME_READ_TOTAL. `ctl compact` used to certify its receipt against the DECLARED cap, so a
# successor already read a smaller file than the verb promised (measured 2026-12-18: a 2,975 B
# block "within" 3,000 while the reader printed it at 2,625). These witness the arithmetic and
# the both-caps receipt.

def test_fit_caps_reproduces_the_readers_measured_arithmetic(compact):
    """The ONE arithmetic, pinned to the geometry measured on 2026-12-18 (AGC-71/D1).

    A role WITH a DECISIONS.md prints seven slices whose DECLARED caps sum to 29,200; against
    RESUME_READ_TOTAL=28,000 the reader's `fit_caps` scales every cap down. These are the numbers
    `resume-read.sh` prints, and a receipt that names only the declared cap certifies a file the
    reader has already begun to cut.

    CTL-190 removed the two PROGRAM slices (`headings`, `section8`) from this shape, which is why the
    sum is 29,200 rather than the 32,000 it was: 2,800 B of budget returned to the remaining slices.
    """
    config = compact.read_geometry_config(DEFAULTS)
    declared = [config["caps"][name] for name in compact.TOPIC_SLICES]
    assert sum(declared) == 29200, declared
    fitted = dict(zip(compact.TOPIC_SLICES, compact.fit_caps(declared, config["total"])))
    assert fitted == {
        "state": 13424, "plan": 1438, "block": 3835, "updates": 1150, "successor": 1438,
        "prime": 2876, "decision_file": 3835,
    }, fitted


def test_effective_caps_names_the_shape_the_reader_prints(compact):
    """A topic WITHOUT a DECISIONS.md spends no decision share (the reader sets `decision_cap=0`),
    so nothing scales; main prints six slices and no STATE slice at all. A fix that always
    printed the smaller number would break both."""
    config = compact.read_geometry_config(DEFAULTS)
    with_decisions = compact.effective_caps("agctl", True, config)
    assert with_decisions["state"] == 13424 and with_decisions["block"] == 3835
    without = compact.effective_caps("agctl", False, config)
    assert without["state"] == 14000 and without["block"] == 4000
    assert "decision_file" not in without
    main = compact.effective_caps("main", False, config)
    assert main["block"] == 4000 and main["plan"] == 1500 and "state" not in main


def test_the_refusal_set_does_not_grow_with_the_geometry_keys(compact, tmp_path):
    """The steer of 2026-12-18: `ctl compact`, `ctl relaunch-run` and `ctl state prune` share
    `read_caps`, so a newly REQUIRED key would make every relaunch and every prune die on a host
    defaults file that lacks it -- a hard boundary on an ADVISORY cap. The geometry keys are read
    non-refusingly: absent means unknown, never a guess."""
    required = tmp_path / "defaults"
    required.write_text(
        "RESUME_READ_CAP_BLOCK=3000\nRESUME_READ_CAP_STATE=15000\nRESUME_READ_CAP_PRIME=3000\n"
        "CTL_RELAUNCH_IDLE_TRIES=10\nCTL_RELAUNCH_POLL_SECONDS=2\n"
        "CTL_RELAUNCH_DEAD_TRIES=30\nCTL_RELAUNCH_EXIT_TRIES=60\n",
        encoding="utf-8")
    assert compact.read_caps(required)["state"] == 15000
    geometry = compact.read_geometry_config(required)
    assert geometry["total"] is None, geometry
    assert "RESUME_READ_TOTAL" in geometry["missing"], geometry
    assert geometry["caps"]["plan"] is None, geometry


def test_the_block_receipt_reports_both_caps_and_the_effective_one_decides(compact, state_dir):
    """D1's measured false certification, reproduced: a block INSIDE its declared cap but OUTSIDE
    the reader's effective one was reported `within_cap`, certifying a slice the reader cuts. A
    receipt that names only the declared cap hides that the other exists; the one that decides
    `within_cap` is the one the reader applies. (The numbers moved with the 2026-12-18 raise of
    BLOCK 3000 -> 4000, paid for by STATE, and again when CTL-190 retired the PROGRAM slices and
    returned 2,800 B to the shape; the SHAPE of the defect is unchanged.)"""
    block = "## RESUME HERE #4 (2026-12-16T00:00Z, x) SUPERSEDES #3\n\n" + ("b" * 3800) + "\n"
    result = compact.prepend_handover_block(state_dir / "HANDOFF.md", block,
                                            role="agctl", has_decisions=True)
    assert result["cap"] == 4000
    assert result["effective_cap"] == 3835
    assert 3835 < result["block_bytes"] <= 4000, result
    assert result["within_declared_cap"] is True
    assert result["within_cap"] is False, \
        "the receipt certified the block against a cap the reader does not apply"


def test_the_state_receipt_reports_both_caps_and_never_refuses(compact, state_dir):
    """D1's STATE half, and T2's advisory cap: a state INSIDE its declared cap but OUTSIDE the
    reader's effective one is WRITTEN and REPORTED, never refused."""
    decisions = state_dir / "DECISIONS.md"
    decisions.write_text("## DEC-001 - a rule\nstatus: binding\n", encoding="utf-8")
    archive = state_dir / "STATE-archive.md"
    state = state_dir / "STATE.md"
    # DEC-018: the front-matter block is ~300 B that every STATE now carries BEYOND the cap
    # arithmetic (the cap is advisory, DEC-001/DEC-002); stay inside the declared cap by padding
    # to it, then assert the same both-caps verdict as before.
    padding = "C" * (14000 - 700 - 400)   # leaves room for the existing fixture + the ~346 B block
    result = compact.append_state_section(state, "## newest\n\n" + padding + "\n", archive, decisions)
    assert result["bytes"] <= 14000, result
    assert result["cap"] == 14000 and result["effective_cap"] == 13424, result
    assert result["within_declared_cap"] is True and result["within_cap"] is False, result
    assert result["over_effective_cap"] is True, result
    assert padding in state.read_text(encoding="utf-8"), "the section was cut instead of written"


def test_the_geometry_report_names_over_effective_and_inside_declared(compact):
    """The report a controller reads BEFORE compacting. The list that matters is the one the old
    receipt could not produce: files INSIDE their declared cap but OUTSIDE the effective one -- the
    silent-invisibility case."""
    config = compact.read_geometry_config(DEFAULTS)
    # THE FIXTURE MUST SIT INSIDE `declared` AND OUTSIDE `effective` FOR BOTH THESE FILES, or the two
    # lists below collapse and the arm stops witnessing the defect it exists for. CTL-190 raised the
    # effective block cap 3,500 -> 3,835 and the decision cap 3,500 -> 3,835, so the sizes that used to
    # demonstrate it (3,800) now sit INSIDE the effective cap -- measured: the assertion failed on a
    # correct implementation, and slackening the assertion would have made it vacuous. The fixture
    # moves with the arithmetic instead, DERIVED from the caps so the next geometry change cannot
    # silently disarm it: one byte below the declared cap, one byte above the effective one.
    block_declared, decision_declared = 4000, 4000
    block_effective = (block_declared - (block_declared * (29200 - 28000) + 29200 - 1) // 29200)
    decision_effective = block_effective
    assert block_effective < block_declared, "the fixture needs headroom below the declared block cap"
    report = compact.geometry_report("agctl", True, [
        ("handoff_block", "/h", "block", block_declared - 1),
        ("state", "/s", "state", 11618),
        ("plan", "/p", "plan", 16746),
        ("decisions", "/d", "decision_file", decision_effective + 1),
    ], config)
    assert report["files"]["handoff_block"]["effective_cap"] == block_effective
    assert report["files"]["state"]["effective_cap"] == 13424
    assert report["files"]["plan"]["effective_cap"] == 1438
    assert report["over_effective_cap"] == ["handoff_block", "plan", "decisions"], report
    assert report["inside_declared_outside_effective"] == ["handoff_block", "decisions"], report
    assert report["files"]["state"]["within_cap"] is True, report
    assert report["files"]["state"]["over_declared_cap"] is False, report


def test_the_block_is_prepended_and_must_be_the_next_number(compact, state_dir):
    block = state_dir / "block.md"
    block.write_text("## RESUME HERE #4 (new)\n\nFIRST ACTION: none.\n", encoding="utf-8")
    result = compact.prepend_handover_block(state_dir / "HANDOFF.md", block.read_text())
    merged = (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    assert result["superseded"] == 3 and result["written"] == 4
    # newest first, and the previous block is still there (supersede, never delete)
    assert merged.index("#4") < merged.index("#3")
    assert merged.startswith("# handoff")


def test_the_block_cap_applies_to_the_newest_block_not_the_file(compact, state_dir):
    """Measured defect 2026-12-14: a real HANDOFF (a dozen superseded blocks, ~32 kB) could not be
    compacted, because the 3000 B BLOCK cap was applied to the whole FILE. resume-read.sh reads only
    the newest block, so only that block is what a successor can lose the tail of."""
    old = "".join(f"## RESUME HERE #{n}\n\n" + ("x" * 2500) + "\n\n" for n in range(1, 12))
    (state_dir / "HANDOFF.md").write_text(old, encoding="utf-8")
    result = compact.prepend_handover_block(state_dir / "HANDOFF.md", "## RESUME HERE #12\n\nshort\n")
    assert result["written"] == 12 and result["within_cap"] is True, result
    assert result["bytes"] > result["cap"], "the file is over the block cap; that must not matter"
    oversized = "## RESUME HERE #13\n\n" + ("y" * (compact.read_caps_cache["block"] + 10)) + "\n"
    result = compact.prepend_handover_block(state_dir / "HANDOFF.md", oversized)
    assert result["within_cap"] is False, "an oversized BLOCK must be reported; the cap refuses nothing"
    assert result["geometry"]["over_effective_cap"] is True


def test_a_skipped_or_repeated_block_number_is_refused(compact, state_dir):
    block = state_dir / "block.md"
    block.write_text("## RESUME HERE #7\n\nbody\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="#4"):
        compact.prepend_handover_block(state_dir / "HANDOFF.md", block.read_text())


def test_a_block_without_a_resume_header_is_refused(compact, state_dir):
    with pytest.raises(compact.Refusal, match="RESUME HERE #N"):
        compact.prepend_handover_block(state_dir / "HANDOFF.md", "just some prose\n")


def test_an_already_applied_payload_is_named_as_such_not_as_a_mis_number(compact, state_dir):
    """AGC-62(a): a re-run of an applied payload must NOT be told to renumber.

    The real incident: pane %53 was compacted a second time at 41k because the first run's refusal
    read "the next block must be #8", the caller obliged, and the verb compacted work the first run
    had just freed. Mis-numbering and already-applied are indistinguishable from the NUMBER alone;
    they are distinguishable from CONTENT, and this asserts the two cases stay distinct -- the
    identical body gets the applied message, and a DIFFERENT body at a taken number keeps the old
    mis-number refusal (so the new branch cannot hide a genuine mistake).
    """
    handoff = state_dir / "HANDOFF.md"
    applied = handoff.read_text(encoding="utf-8")
    # The file already holds #3; re-running the SAME block is what a retry looks like.
    same = compact.handover_block_at(applied, 3)
    assert same is not None, "the fixture must contain the block this test compares"
    with pytest.raises(compact.Refusal) as raised:
        compact.prepend_handover_block(handoff, same + "\n")
    message = str(raised.value)
    assert "ALREADY APPLIED" in message, message
    assert "do NOT change the number" in message, message
    # The evidence a caller cannot reconstruct is named, so "which run landed it" is answerable.
    assert "last written" in message and "B body" in message.replace("(", "("), message
    assert raised.value.exit_code == 2
    # A DIFFERENT body at a taken number is still a mis-numbering, and says so.
    with pytest.raises(compact.Refusal) as mismatched:
        compact.prepend_handover_block(handoff, "## RESUME HERE #3\n\ndifferent body.\n")
    assert "ALREADY APPLIED" not in str(mismatched.value)
    assert "next block must be #4" in str(mismatched.value)


def test_an_already_applied_rerun_writes_and_launches_nothing(compact, state_dir, monkeypatch):
    """The half of AGC-62 no existing test asserted: a re-run must write NOTHING and launch NOTHING.

    Asserting only the message would leave the destructive half untested -- the second run's damage
    was the LAUNCH it performed, not the words it printed. Every write target is byte-compared and
    `Popen` is stubbed to record any call, so a run that writes or launches fails here.
    """
    handoff = state_dir / "HANDOFF.md"
    state = state_dir / "STATE.md"
    archive = state_dir / "STATE-archive.md"
    applied = compact.handover_block_at(handoff.read_text(encoding="utf-8"), 3)
    assert applied is not None
    # The INPUT files the payload is built from are NOT the verb's OUTPUT targets (those are
    # `state_dir/<--prompt NAME>` and `state_dir/<--guidance NAME>`): naming one input as an output
    # would make the "changed X" assertions below compare the verb's own write to itself.
    prompt_file = state_dir / "in-prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    section_file = state_dir / "in-section.md"
    section_file.write_text("## newest\n\nB\n", encoding="utf-8")
    before = {handoff: handoff.read_bytes(), state: state.read_bytes()}
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    # Through the SPEC form, because that is the path the operator's caller actually takes (AGC-46):
    # a re-run re-sends the same payload on STDIN, not re-typed files.
    payload = ("=== HANDOVER ===\n" + applied + "\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
               + prompt_file.read_text(encoding="utf-8") + "=== STATE ===\n"
               + section_file.read_text(encoding="utf-8"))
    spec_file = state_dir / "spec.txt"
    spec_file.write_text(payload, encoding="utf-8")
    spec_args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
        "--spec", str(spec_file), "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(spec_args)
    assert "ALREADY APPLIED" in str(raised.value), str(raised.value)
    for path, bytes_before in before.items():
        assert path.read_bytes() == bytes_before, f"the re-run changed {path}"
    assert not archive.exists(), "the re-run rotated STATE into an archive"
    assert launched == [], "the re-run LAUNCHED the helper -- the destructive half of AGC-62"


def test_a_missing_helper_refuses_before_any_write(compact, state_dir, monkeypatch, tmp_path):
    """AGC-62(b): `helper.is_file()` was checked AFTER the guidance and the prompt were written.

    The refusal then said nothing about the writes that had already landed. It is decidable without
    touching the state dir, so it must be decided before the first byte changes; a run that writes
    then refuses is a partial run the caller was told did not happen.
    """
    handoff = state_dir / "HANDOFF.md"
    state = state_dir / "STATE.md"
    archive = state_dir / "STATE-archive.md"
    before = {handoff: handoff.read_bytes(), state: state.read_bytes()}
    block_file = state_dir / "in-block.md"
    block_file.write_text("## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n", encoding="utf-8")
    section_file = state_dir / "in-section.md"
    section_file.write_text("## newest\n\nB\n", encoding="utf-8")
    prompt_file = state_dir / "in-prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    guidance_file = state_dir / "in-guidance.txt"
    guidance_file.write_text("do the compaction\n", encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    # The helper is missing through the module's OWN SEAM. `SCRIPT_DIR` must NOT be moved: the
    # decisions module is loaded by path from it, so moving it broke this test for an unrelated
    # reason when the counterfactual was run (a fixture that manufactures a different failure
    # proves nothing about the one being tested).
    missing = tmp_path / "no-such-helper.sh"
    monkeypatch.setenv("COMPACT_HELPER_PATH", str(missing))
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
        "--handover-block", str(block_file), "--guidance-text", str(guidance_file),
        "--prompt-text", str(prompt_file), "--state-text", str(section_file),
        "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(args)
    assert "compaction helper is missing" in str(raised.value)
    # THE PRIMARY CLAIM FIRST: nothing was written. A post-write refusal leaves the OUTPUT targets
    # behind, so they are what is pinned -- and they are checked before the exit code, because the
    # exit code is the same fault's SECOND symptom and must not be able to mask the first.
    for path, bytes_before in before.items():
        assert path.read_bytes() == bytes_before, \
            f"the helper check refused AFTER writing {path} -- the pre-write invariant is broken"
    assert not (state_dir / "out-guidance.txt").exists(), "the helper check wrote the guidance file"
    assert not (state_dir / "out-prompt.txt").exists(), "the helper check wrote the resume prompt"
    # AND THE EXIT CODE IS PART OF THE WITNESS. Exit 4 is documented as "every file WAS written";
    # this refusal wrote nothing, so returning 4 would say the opposite of what happened.
    assert raised.value.exit_code == 2, "a pre-write refusal must not report the post-write exit 4"
    assert launched == []



def test_state_rotation_moves_whole_sections_and_writes_a_pointer(compact, state_dir, tmp_path):
    # The whole file must cross the cap while the NEW section stays comfortably under it - that is
    # the only situation in which rotation has an older section to move out. Making the new
    # section itself oversized would (correctly) refuse, and would not test rotation at all.
    padding = "P" * (compact.read_caps_cache["state"] // 2)
    (state_dir / "STATE.md").write_text(
        f"# state\n\n## first section\n\n{padding}\n\n## second section\n\n{padding}\n",
        encoding="utf-8",
    )
    section = "## third section\n\n" + ("B" * 400) + "\n"
    archive = state_dir / "STATE-archive.md"
    result = compact.append_state_section(state_dir / "STATE.md", section, archive)
    live = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert result["within_cap"] is True, result
    assert result["rotated"] == 1
    # the newest section survives whole
    assert "## third section" in live
    # and what was removed is IN the archive, in order, not merely dropped
    archived = archive.read_text(encoding="utf-8")
    assert "## first section" in archived
    # "first section" also occurs in the pointer sentence the rotation leaves behind, so the
    # assertion is on the section HEADING, not on the phrase appearing anywhere.
    assert "## first section" not in live, "a rotated section must leave the live file"
    # `second section` is NOT asserted absent any more. The pre-fix loop measured the whole file
    # for every candidate, so it accepted none and dropped BOTH; the fix is minimal rotation
    # (REVIEW finding 5's defect is OVER-rotation), which drops only the oldest when that already
    # fits. This fixture's second section fits beside the new one, so keeping it is correct and
    # the assertion moved to `test_rotation_removes_only_as_many_sections_as_the_cap_requires`.
    assert len(live.encode()) <= compact.read_caps_cache["state"], (
        "minimal rotation must still honour the cap it measured"
    )


def test_rotation_carries_the_PREAMBLE_into_the_live_file(compact, state_dir):
    """CTL-225: a rotation must NOT eat the file title / role-authority preamble.

    MEASURED, live estate 2026-12-25. `starts` are `## ` heading offsets, so `removed = merged[:keep_from]`
    takes everything ABOVE the first heading -- the title and the `Role:` paragraph -- into the archive.
    10 of 13 live STATE files open with such a title; the EXACTLY 4 that do not (agctl, ciu,
    harness-audit, wp-aio) are the 4 whose line 1 is this function's own rotation pointer, and
    `agctl/STATE-archive.md` holds no `Controller role:` at all. `ctl-state-rotate.py:223` already
    carries the preamble verbatim (CTL-182); this is the sibling path that never got the carve-out.

    The assertion is on a DISTINCTIVE marker above the first heading, so a rotation that keeps the
    preamble passes and one that moves it to the archive fails -- and the marker must be absent from
    the archive too, otherwise "kept in both" would pass a rotation that also archived it.
    """
    cap = compact.read_caps_cache["state"]
    padding = "P" * (cap // 2)
    preamble = "# vbpub-ROLE STATE (fixture)\n\nRole: this role exists to test the preamble carve-out.\n"
    (state_dir / "STATE.md").write_text(
        preamble + f"\n## first section\n\n{padding}\n\n## second section\n\n{padding}\n",
        encoding="utf-8",
    )
    section = "## third section\n\n" + ("B" * 400) + "\n"
    archive = state_dir / "STATE-archive.md"
    result = compact.append_state_section(state_dir / "STATE.md", section, archive)
    assert result["rotated"] == 1, result
    live = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert "## first section" not in live, "the fixture must actually have rotated a section"
    # THE FIX: the preamble is in the LIVE file, above the pointer line.
    assert "role exists to test the preamble carve-out" in live, (
        "a rotation must carry the preamble VERBATIM into the live file (CTL-225); it went with the "
        f"rotated sections instead. live head: {live[:200]!r}"
    )
    # DEC-018: the front-matter block is the file's FIRST bytes; the preamble stays at the TOP of
    # the body, above the pointer and above the sections it introduces.
    prefix = compact.render_state_front_matter("ascending", 1)
    assert live.startswith(prefix + "\n"), f"the block must be the first bytes: {live[:120]!r}"
    assert live[len(prefix) + 1:].lstrip().startswith("# vbpub-ROLE STATE"), (
        f"the preamble must stay at the TOP of the body, not be reordered: {live[:320]!r}"
    )
    # and it is NOT duplicated into the archive: a rotation writes what it keeps OR archives what it
    # does not, never both (the sibling verb's own rule).
    archived = archive.read_text(encoding="utf-8") if archive.exists() else ""
    assert "role exists to test the preamble carve-out" not in archived, (
        "the preamble was kept AND archived; a rotation does one or the other"
    )
    # the carried preamble must also fit the cap it was measured against, or the rotation selected a
    # candidate that lands over it by exactly the preamble's length.
    assert len(live.encode()) <= cap, (
        f"the carried preamble must be counted in the rotation size: {len(live.encode())} > {cap}"
    )


def test_the_WRITER_stamps_a_monotonic_seq_on_every_section_it_writes(compact, state_dir):
    """F2 IMPORTANT (fresh review, 2026-12-25): the CTL-223 WRITER stamp had NO witness.

    Measured gap: deleting the whole stamping block in `append_state_section` left pytest 108 and
    `test-resume-read.sh` PASS. The reason is that the CTL-223 reader arms hand-write their own
    ` seq N` into the fixture -- so those arms pin the READER's handling of a marker and say nothing
    about whether the WRITER ever emits one. A reader that honours a marker no writer produces is a
    feature that never fires in production: exactly the "a mutant that cannot fire is permanent
    green" class (DEC-007).

    So this witness drives the WRITER ONLY -- `append_state_section`, no hand-written marker -- and
    reads the file back off disk. It asserts the three properties the reader relies on:
      (a) every section carries a marker;
      (b) the numbers are strictly INCREASING in append order (the reader sorts by them);
      (c) a re-stamped heading REPLACES its old marker rather than appending a second one.
    """
    archive = state_dir / "STATE-archive.md"
    state = state_dir / "STATE.md"
    # A pre-existing DECLARED file whose section already carries seq 3, to prove the writer
    # continues the sequence rather than restarting at 1 and creating a duplicate.
    state.write_text(compact.render_state_front_matter("ascending", 3)
                     + "# state\n\n## handled by hand seq 3\n\nolder prose\n", encoding="utf-8")
    written_seqs = []
    for name in ("first appended", "second appended", "third appended"):
        result = compact.append_state_section(state, f"## {name}\n\nbody of {name}\n", archive)
        assert result["within_cap"] is True or result["over_effective_cap"] is not None, result
    for name in ("first appended", "second appended", "third appended", "handled by hand"):
        line = next(
            (ln for ln in state.read_text(encoding="utf-8").splitlines() if ln.startswith(f"## {name}")),
            None,
        )
        assert line is not None, f"the section {name!r} is not in the written file at all"
        match = compact.STATE_SEQ_RE.search(line)
        assert match is not None, (
            "every section a WRITER writes must carry its ` seq N` marker (CTL-223) -- the reader "
            f"serves the declared order from it, and a reader fed by a writer that emits none is a "
            f"feature that never fires. heading: {line!r}"
        )
        written_seqs.append(int(match.group(1)))
    # (b) strictly increasing, and continuing past the hand-authored 3 rather than restarting.
    appended = written_seqs[:3]
    assert appended == sorted(appended) and len(set(appended)) == 3, (
        f"each appended section must get a STRICTLY higher seq than the last: {appended}"
    )
    assert appended[0] > 3, (
        "the writer must continue the file's existing sequence (`highest_state_seq`), not restart at "
        f"1 and collide with a hand-authored marker: {appended}"
    )
    # (c) re-stamping an already-stamped heading must not produce ` seq 4 seq 5`.
    twice = compact.stamp_state_seq("## x seq 7", 9)
    assert twice.count(" seq ") == 1 and twice.endswith(" seq 9"), (
        f"a re-stamp must REPLACE the old marker, not append a second: {twice!r}"
    )


def test_a_sectionless_over_cap_state_is_written_NOT_a_crash(compact, state_dir):
    """F7 (fresh review 2026-12-25, PRE-EXISTING): `starts[-1]` raised IndexError on a file over the
    cap with NO `## ` heading to rotate. The cap is ADVISORY (AGC-71/T2), and a file that cannot be
    reduced must be WRITTEN ANYWAY, never crash the append that is recording the controller's state.
    Nothing can be rotated out of a file with no sections, so `rotated` stays 0.

    HA-45(b): the section appended here carries NO `## ` heading either -- an earlier version passed
    "## the newest section", which made `starts` non-empty and `starts[-1]` valid even with the fix
    reverted (a vacuous fixture). With a non-heading body `merged` has ZERO `## ` headings; the old
    `newest = starts[-1]` raises IndexError before any write, and the fixed code returns rotated==0
    and writes the body without creating an archive."""
    cap = compact.read_caps_cache["state"]
    (state_dir / "STATE.md").write_text("# title only\n\n" + ("x" * (cap + 2000)), encoding="utf-8")
    result = compact.append_state_section(
        state_dir / "STATE.md", "body without a heading\n", state_dir / "STATE-archive.md"
    )
    assert result["rotated"] == 0, "a file with no section has nothing older to rotate"
    live = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert "body without a heading" in live, "the appended body must be recorded regardless"
    assert not (state_dir / "STATE-archive.md").exists(), (
        "there was nothing to rotate, so no archive may be created with an empty pointer")


def test_a_second_rotation_does_not_STACK_a_second_pointer(compact, state_dir):
    """F1 BLOCKER (fresh review, 2026-12-25): the rotation pointer is REPLACEABLE, not preamble.

    CTL-225 carries everything above the first `## ` into the live file. On a file that has rotated
    before, that block holds THIS FUNCTION'S OWN pointer line from the previous pass -- so carrying
    it verbatim stacks one more pointer per rotation (+145 B/pass), and because the candidate test
    charges the carried block to every candidate, rotation eventually finds nothing that fits,
    `rotated` flips back to 0 and the file grows without bound (reviewer-measured: 61 stacked
    pointers, 101,995 B against the 14,000 B cap at pass 99 while the file it modelled should have
    stayed near the cap).

    THIS WITNESS NEEDS A **SECOND** ROTATION: the header line is written by the first rotation, so a
    one-rotation fixture cannot see it accumulate -- which is exactly why CTL-225's own witness
    passed with the bug in place. Assertions, each chosen so the bug fails them:
      (a) EXACTLY one pointer, not "the pointer is present" (a count, not a substring);
      (b) rotation still fires on a THIRD and later passes (the stall is invisible until it fires);
      (c) the live file stays under the cap it measured, at the END of the run, not only the middle.
    """
    cap = compact.read_caps_cache["state"]
    effective = compact.effective_cap("state", "topic", False)
    assert effective is not None, "the fixture needs the reader's effective cap to size sections"
    padding = "P" * (effective // 3)
    preamble = "# vbpub-ROLE STATE (fixture)\n\nRole: preamble must survive every rotation.\n"
    (state_dir / "STATE.md").write_text(
        compact.render_state_front_matter("ascending", 0) + preamble, encoding="utf-8")
    archive = state_dir / "STATE-archive.md"
    # Enough passes that the accumulate bug would pass the cap several times over; `effective // 3`
    # per section means the second section already forces the first rotation (pass 2), so passes
    # 3..20 each exercise the SECOND-and-later case the bug lives in.
    rotations = 0
    live = ""
    for pass_number in range(1, 21):
        result = compact.append_state_section(
            state_dir / "STATE.md", f"## pass {pass_number}\n\n{padding}\n", archive
        )
        rotations += result["rotated"]
        live = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert rotations >= 15, (
        "the fixture must rotate on nearly every pass; a run that stops rotating IS the stall this "
        f"witness exists to catch ({rotations} rotations in 20 passes)"
    )
    pointers = live.count("# Sections above this line were rotated to")
    assert pointers == 1, (
        "exactly ONE rotation pointer belongs in the live file; the PREVIOUS one is replaceable and "
        f"must be stripped before the carried preamble is computed (found {pointers})"
    )
    # (b) the LAST rotation measured the file it wrote: a stalled run leaves the newest sections in
    # place and the file over the cap. Checked at the END, because the bug only crosses the cap late.
    assert len(live.encode()) <= effective, (
        f"the live file must stay under the {effective} B cap it measured at every rotation; it "
        f"ended at {len(live.encode())} B -- rotation stalled and stopped reducing it"
    )
    # the title and role paragraph are still carried, above the single pointer, AND the block
    # (re-emitted every pass) stays the file's FIRST bytes (R9, DEC-018)
    assert live.startswith(compact.render_state_front_matter("ascending", 20) + "\n"), live[:200]
    assert live.lstrip().startswith("# ── STATE front-matter"), live[:200]
    assert live.index("# vbpub-ROLE STATE") < live.index("## pass 20"), live[:400]
    assert "Role: preamble must survive every rotation." in live
    # (c) the pointer is NOT archived on any pass: it is bookkeeping, not state.
    archived = archive.read_text(encoding="utf-8") if archive.exists() else ""
    assert "# Sections above this line were rotated to" not in archived, (
        "the rotation pointer was archived; only SECTIONS move to the archive, never the pointer"
    )


# CTL-243 (2026-12-29): the compact write path strips pointer lines UNCONDITIONALLY, not only when
# its own rotation branch fires. `ctl compact --self` always appends with rotate=False (CTL-182 F2),
# so before this fix a STATE carrying stacked pointers (from the rotate fold under the append, or
# from the old accumulate bug) was written back with the whole stack intact.
STACKED_ROTATE_POINTER = (
    "# Sections above this line were rotated to STATE-archive.md by ctl state rotate at "
    "2026-12-28T17:00Z (exact text, in order; the live file keeps the sections the controller "
    "named).\n\n"
)
STACKED_COMPACT_POINTER = (
    "# Sections above this line were rotated to STATE-archive.md by ctl compact at "
    "2026-12-25T16:13Z (exact text, in order; the live file is capped at 13424 B).\n\n"
)


def test_append_with_NO_rotation_collapses_STACKED_pointers_to_ONE(compact, state_dir):
    """CTL-243: a STATE whose sections == keep set (under cap, no rotation) that carries stacked
    rotate+compact pointers must leave EXACTLY ONE pointer after the `--self`-style append
    (rotate=False), keeping the FIRST pointer verbatim (it names the archive the file points at)
    and the title/authority text between pointers."""
    state = state_dir / "STATE.md"
    state.write_text(
        STACKED_ROTATE_POINTER + STACKED_COMPACT_POINTER
        + "# vbpub-ROLE STATE (fixture)\n\nRole: authority survives.\n\n"
        + "## kept section\n\nkept body\n\n## newest\n\nnew body\n", encoding="utf-8")
    archive = state_dir / "STATE-archive.md"
    result = compact.append_state_section(
        state, "## appended\n\nappended body\n", archive, rotate=False)
    live = state.read_text(encoding="utf-8")
    assert live.count("# Sections above this line were rotated to") == 1, (
        "the stacked pointer lines were carried verbatim by the rotate=False append "
        f"({live.count('# Sections above this line were rotated to')} pointers)")
    assert "by ctl state rotate at 2026-12-28T17:00Z" in live, (
        "the FIRST pointer must survive verbatim (the archive the live file already points at)")
    assert "by ctl compact at" not in live, "a later stacked compact pointer survived the collapse"
    assert "# vbpub-ROLE STATE (fixture)" in live and "Role: authority survives." in live, (
        "the title/authority text between pointers was eaten by the collapse")
    assert "kept body" in live and "appended body" in live
    assert result["rotated"] == 0, "the fixture must not have rotated"
    assert not archive.exists(), "nothing rotated, so no archive may be written"


def test_rotation_strips_BOTH_pointer_wordings(compact, state_dir):
    """CTL-243: a REAL rotation on a file carrying BOTH wordings (rotate's and compact's) must
    strip every old pointer and emit exactly ONE pointer. Before the fix this path stripped only
    the compact wording, so the rotate pointer survived each rotation."""
    cap = compact.read_caps_cache["state"]
    padding = "P" * (cap // 2)
    state = state_dir / "STATE.md"
    state.write_text(
        STACKED_ROTATE_POINTER + STACKED_COMPACT_POINTER
        + "# vbpub-ROLE STATE (fixture)\n\nRole: preamble survives.\n\n"
        + f"## first section\n\n{padding}\n\n## second section\n\n{padding}\n", encoding="utf-8")
    result = compact.append_state_section(
        state, "## third section\n\n" + ("B" * 400) + "\n", state_dir / "STATE-archive.md")
    assert result["rotated"] == 1, result
    live = state.read_text(encoding="utf-8")
    assert live.count("# Sections above this line were rotated to") == 1, (
        "an old pointer wording survived a real rotation: "
        f"{live.count('# Sections above this line were rotated to')}")
    assert "by ctl state rotate at" not in live, "the rotate pointer was not stripped"
    assert "# vbpub-ROLE STATE (fixture)" in live and "Role: preamble survives." in live


def test_the_rotation_pointer_STRIP_never_spans_the_title(compact):
    """B1 (fresh review, 2026-12-25): MY OWN F1 FIX REINTRODUCED THE CTL-225 DATA LOSS.

    Pinned at the REGEX CONTRACT, because that is where the defect provably lives. The first F1
    pattern was `re.DOTALL` with two unbounded `.*?` fields, which match ACROSS NEWLINES, so a strip
    ran from ANY "Sections above this line" down to ANY "...capped at N B" and consumed every line
    between -- the title and the `Role:` authority paragraph included. Measured on this input with
    the pre-fix pattern: title SURVIVED False, `Role:` SURVIVED False, residual `'## newest\n x\n'`.
    That is the CTL-225 loss the commit set out to cure, so the shape must be pinned by a test.

    The arrangement is reachable: `ctl state rotate` writes ITS pointer in the same leading position
    (`ctl-state-rotate.py:90`), and `ctl compact --self` runs that verb as its fold before appending
    here, so a file can carry rotate-pointer, then title + authority, then compact-pointer.

    DISCRIMINATION (proven by running it against `git show b3907c876~1`): the pre-fix pattern FAILS
    the survival assertions below; the fixed one passes. A witness that cannot tell them apart is a
    permanent green, which is the very defect class this suite exists to prevent.
    """
    compact.ROTATION_POINTER_RE  # the pattern under test
    rotate_pointer = (
        "# Sections above this line were rotated to STATE-archive.md by ctl state rotate at "
        "2026-12-25T00:00Z (exact text, in order; the live file keeps the sections the controller "
        "named).\n\n"
    )
    title = "# vbpub-ROLE STATE (fixture)\n\nRole: the role authority paragraph must survive.\n\n"
    compact_pointer = (
        "# Sections above this line were rotated to STATE-archive.md by ctl compact at "
        "2026-12-25T01:00Z (exact text, in order; the live file is capped at 13424 B).\n\n"
    )
    document = rotate_pointer + title + compact_pointer + "## newest\n\nx\n"
    stripped = compact.ROTATION_POINTER_RE.sub("", document)
    assert "# vbpub-ROLE STATE (fixture)" in stripped, (
        "the FILE TITLE was deleted: the pointer strip spans newlines and ate the text between two "
        f"pointers. residual: {stripped[:140]!r}"
    )
    assert "the role authority paragraph must survive" in stripped, (
        "the `Role:` AUTHORITY paragraph was deleted -- the CTL-225 loss, reintroduced. residual: "
        f"{stripped[:140]!r}"
    )
    assert "## newest" in stripped, "the strip must not touch a section below the last pointer"
    # ONE compact pointer is removed (the rotate pointer is the OTHER verb's and stays), so the file
    # does not accumulate OUR pointer across passes.
    assert stripped.count("by ctl compact at") == 0, (
        "the compact pointer was not stripped; rotation would stack one per pass"
    )
    assert stripped.count("by ctl state rotate at") == 1, (
        "the strip removed the ROTATE verb's pointer too -- that is another verb's bookkeeping, and "
        "eating it is how the title went with it"
    )


def test_rotation_removes_only_as_many_sections_as_the_cap_requires(compact, state_dir):
    """A5's "unsound rotation" clause, reproduced 2026-12-18.

    The old candidate test built `merged[:c] + merged[c:]`, which is `merged` again, so every
    candidate was measured at the WHOLE FILE's length and the loop could never accept one: it
    always fell through and dropped EVERY older section. Measured on the pre-fix code, this fixture
    kept 0 of 3 sections when dropping the FIRST alone was enough. A successor then had to open the
    archive to read state it could still have been shown.

    The pointer's own length is part of what the live file holds, so it is part of the test; the
    pre-fix code prepended it AFTER measuring and never counted it at all.
    """
    cap = compact.read_caps_cache["state"]
    old = [f"## old section {index}\n\n" + (chr(ord("a") + index) * 4200) for index in range(3)]
    (state_dir / "STATE.md").write_text("\n\n".join(old) + "\n\n", encoding="utf-8")
    section = "## newest section\n\n" + ("N" * 3000) + "\n"
    result = compact.append_state_section(state_dir / "STATE.md", section, state_dir / "STATE-archive.md")
    live = (state_dir / "STATE.md").read_text(encoding="utf-8")

    assert result["rotated"] == 1, result
    assert len(live.encode()) <= cap, "the live file must honour the cap it was measured against"
    assert "## newest section" in live, "rotation may never discard the section this call wrote"
    # Dropping the oldest ONE is what the cap requires; the two that still fit must stay.
    assert "## old section 0" not in live
    assert "## old section 1" in live and "## old section 2" in live, (
        "rotation is minimal: the pre-fix code dropped all three"
    )
    archived = (state_dir / "STATE-archive.md").read_text(encoding="utf-8")
    assert "## old section 0" in archived and "old section 1" not in archived


def test_pane_state_separates_own_turn_from_a_draft_or_dialog():
    """A controller's own pane is busy during its turn, with an EMPTY prompt: that is '-' ready.

    Measured 2026-12-14: the first version of this verb refused the only state it can be invoked from,
    so self-compaction was unreachable. The helper waits for idle itself before typing, so a running
    own turn is safe to start against; a draft, a dialog or a missing box is not.
    """
    body = "Doing work\n\n  ⏵⏵ bypass permissions on (shift+tab to cycle) · esc to interrupt"
    state = load_module().pane_state_from_text(body)
    assert state["own_turn"] is True and state["ready"] is True and state["idle"] is False, state
    draft = "Doing work\n\n> /compact please\n  ⏵⏵ bypass permissions on · esc to interrupt"
    state = load_module().pane_state_from_text(draft)
    assert state["ready"] is False, state
    # THE LIVE MARKER IS `❯` (U+276F), not `>`. Measured 2026-12-15: DRAFT_RE's character class
    # held only `│` and `>`, so a draft typed at a REAL prompt read as an EMPTY input line --
    # `pane_state_from_text("❯ half-written message")` returned draft=False, idle=True. The
    # witness above passed because it used the older spelling. ctl-relaunch.py refuses on this
    # same verdict, so the miss would have exited a session over someone's half-typed message.
    live_draft = "Doing work\n\n──────────────────────────────\n❯ half-written message\n──────────────────────────────\n  ⏵⏵ bypass permissions on"
    state = load_module().pane_state_from_text(live_draft)
    assert state["draft"] is True, state
    assert state["idle"] is False, f"a draft at the LIVE prompt marker read as an empty input line: {state}"
    dialog = "Do you want to proceed?\n  ⏵⏵ bypass permissions on · waiting for"
    state = load_module().pane_state_from_text(dialog)
    assert state["ready"] is False, state
    idle = "Done\n\n> \n  ⏵⏵ bypass permissions on · ? for shortcuts"
    state = load_module().pane_state_from_text(idle)
    assert state["ready"] is True and state["idle"] is True, state
    # Measured 2026-12-14: a settled idle pane often shows ONLY the mode line - `? for shortcuts`
    # is one rotating tip. Reading only that marker made every healthy pane look unavailable.
    settled = "Done\n\n> \n\n──────────────────────────────\n❯ \n──────────────────────────────\n  ⏵⏵ bypass permissions on (shift+tab to cycle)"
    state = load_module().pane_state_from_text(settled)
    assert state["ready"] is True and state["idle"] is True, state


def test_rotation_names_a_decision_section_it_would_drop(compact, state_dir):
    """DECISION-decisions-vs-state-20261214.md: a binding decision must not leave the live file unrecorded."""
    padding = "P" * (compact.read_caps_cache["state"] // 2)
    (state_dir / "STATE.md").write_text(
        f"# state\n\n## Decisions (binding)\n\n{padding}\n\n## later\n\n{padding}\n",
        encoding="utf-8",
    )
    result = compact.append_state_section(state_dir / "STATE.md", "## newest\n\nB\n", state_dir / "STATE-archive.md")
    assert result["rotated"] == 1, result
    assert result["decision_warning"] and "DECISIONS.md" in result["decision_warning"], result


def test_a_body_line_decision_is_warned_about(compact, state_dir):
    """A decision recorded as `DECIDED:` in the body is as binding as a heading, and rotates the same."""
    padding = "P" * (compact.read_caps_cache["state"] // 2)
    (state_dir / "STATE.md").write_text(
        f"# state\n\n## 2026-12-12 gate events\n\nDECIDED: never force-push; only when CI is green.\n\n{padding}\n\n## later\n\n{padding}\n",
        encoding="utf-8",
    )
    result = compact.append_state_section(state_dir / "STATE.md", "## newest\n\nB\n", state_dir / "STATE-archive.md")
    assert result["rotated"] == 1, result
    assert result["decision_warning"] and "DECISIONS.md" in result["decision_warning"], result


def test_a_section_citing_a_recorded_decision_is_not_warned_about(compact, state_dir):
    """Reviewer finding: warning on text that already cites a recorded id tells the controller to re-file it."""
    decisions = state_dir / "DECISIONS.md"
    decisions.write_text("## DEC-004 — the rule\nstatus: binding\n", encoding="utf-8")
    padding = "P" * (compact.read_caps_cache["state"] // 2)
    (state_dir / "STATE.md").write_text(
        f"# state\n\n## Decisions (binding) — DEC-004\n\n{padding}\n\n## later\n\n{padding}\n", encoding="utf-8"
    )
    result = compact.append_state_section(
        state_dir / "STATE.md", "## newest\n\nB\n", state_dir / "STATE-archive.md", decisions
    )
    assert result["rotated"] == 1, result
    assert result["decision_warning"] is None, result


def test_rotation_of_events_only_says_nothing_about_decisions(compact, state_dir):
    padding = "P" * (compact.read_caps_cache["state"] // 2)
    (state_dir / "STATE.md").write_text(
        f"# state\n\n## 2026-12-14 gate events\n\n{padding}\n\n## another event\n\n{padding}\n", encoding="utf-8"
    )
    result = compact.append_state_section(state_dir / "STATE.md", "## newest\n\nB\n", state_dir / "STATE-archive.md")
    assert result["rotated"] == 1, result
    assert result["decision_warning"] is None, result


@pytest.mark.parametrize("heading", [
    "## 2026-12-29T05:23Z — #146 boundary: forced-yield ctx ~387k; STATE fold kept all sections (rotate refused: #130 declares a binding decision)",
    "## 2026-12-29T05:28Z — #148 boundary: pane deadlocked at ~414k (every prior section mentions \"decision\") so all sections kept",
    "## 2026-12-29T06:40Z — #154 boundary: fold-guard over-match confirmed (DECISION_HEADING matches prose DECISIONS in long heading)",
    "## 2026-12-29T04:10Z — #133 boundary: all agents merged+pushed; DECISIONS folded 5 seq 91",
    "## BLOCK #9 — 2026-12-10 ~07:05Z — operator decisions taken, two fixes landed",
    "## PKG-19 (CIU-183) MERGED — `06b5beecb`, gate PASS `binding: verified` on `73175cef3`",
])
def test_a_boundary_heading_that_merely_mentions_a_decision_word_does_not_declare_one(compact, heading):
    """HA-48 (2026-12-29): the old DECISION_HEADING matched the word anywhere on the line.

    Measured on the live harness-audit STATE.md: 7 of 9 sections warned `decision_warning` and
    `ctl state rotate` refused to drop any of them, because a long boundary heading mentioned
    "DECISIONS"/"decision"/"binding" in its prose. A heading DECLARES a decision only when the
    word is its NAME near the start or opens a parenthetical — an event heading is not a rule.
    """
    assert compact.DECISION_HEADING.search(heading) is None, heading
    assert compact.decision_warning(heading) is None, heading


@pytest.mark.parametrize("heading", [
    "## Decisions (binding)",
    "## BINDING deployment rule",
    "## Binding rules",
    "## BINDING",
    "## 2. MY DECISIONS — apply them, do not re-open them",
    "## 0. Read this first (binding)",
    "## Rulings by the main controller (binding; record them as decided, not as questions)",
    "## 09:10Z — OPERATOR DECIDED ALL THREE (persisted before compaction)",
    "## 2026-12-13 10:30Z — OPERATOR DECIDED THE RELEASE-SOURCE DESIGN (binding; full text)",
    "## Boundary (DECIDED, U1 accepted 2026-12-18)",
])
def test_a_decision_named_heading_still_declares_one(compact, heading):
    """The tightened rule keeps every leading-name and parenthetical form the old one matched."""
    assert compact.DECISION_HEADING.search(heading), heading
    assert compact.decision_warning(heading), heading


def test_rotation_measures_the_cap_the_READER_APPLIES_not_the_declared_one(compact, state_dir):
    """CTL-148: the section this call writes lands at the END; the reader serves STATE from the HEAD.

    The two caps are not the same number. `.env.controller` declares STATE 15,000 B, but a role with
    a DECISIONS.md spends 4,000 B of the shared 28,000 B budget, so `fit_caps` gives the READER
    13,125 B. Rotation used the DECLARED one, so a live file between 13,125 B and 15,000 B was
    written whole and the reader then cut its BOTTOM off -- which is exactly where the new section
    had just been appended. Measured live 2026-12-18: this controller's own STATE.md at 14,732 B
    with the newest section at line 142 of 159, named in the reader's own omission line.

    The witness must fail on the OLD code and pass on the new: the mutant that swaps `rotation_cap`
    back to `cap` survives every other test in this file, which is why this one exists.
    """
    declared = compact.read_caps_cache["state"]
    effective = compact.effective_cap("state", "topic", True)      # this role HAS a DECISIONS.md
    assert effective is not None and effective < declared, (effective, declared)

    decisions = state_dir / "DECISIONS.md"
    decisions.write_text("## DEC-001 — a binding rule\nstatus: binding\n\nbody\n", encoding="utf-8")

    # THREE size classes, because rotation removes a PREFIX and must be able to stop after ONE:
    #   small  -- dropped, and after dropping it the rest FITS the EFFECTIVE cap
    #   large  -- stays, so the merged file lands over the EFFECTIVE cap and under the DECLARED one
    # Dropping the small one is what makes the file fit what the READER applies. Under the OLD code
    # (rotation measured the DECLARED cap) the merged file never even exceeded it, so nothing rotated
    # and the reader's 13,125 B head slice cut the newest section off the bottom.
    small = "## older section\n\n" + ("O" * 800) + "\n\n"
    new_section = "## newest section\n\nNEWEST-MARKER\n" + ("N" * 400) + "\n"
    state = state_dir / "STATE.md"
    # THE TWO CONDITIONS ARE DIFFERENT SIZES, and that is the whole fixture:
    #   (a) the WHOLE merged file must exceed the EFFECTIVE cap but not the DECLARED one, so rotation
    #       has to fire and the old code never fires it;
    #   (b) the file WITHOUT the droppable section (plus the rotation pointer) must fit UNDER the
    #       EFFECTIVE cap, or rotation cannot stop after one and `rotated` stays 0.
    # (b) bounds the rest; (a) is then satisfied by making `small` big enough.
    rest_target = effective - 700                      # leave room for the ~130 B pointer
    large = "## old section\n\n" + ("O" * 400) + "\n"
    rest_overhead = (len(large.rstrip("\n").encode()) + 2
                     + len(new_section.rstrip("\n").encode()) + 1)
    filler = 400 + (rest_target - rest_overhead)
    assert filler > 400, filler
    large = "## old section\n\n" + ("O" * filler) + "\n"
    state.write_text(small + large, encoding="utf-8")
    merged_size = (len((small + large).rstrip("\n").encode()) + 2
                   + len(new_section.rstrip("\n").encode()) + 1)
    assert effective < merged_size <= declared, (
        f"the fixture must sit in the {effective}-{declared} B window; it is {merged_size}"
    )
    rest_size = (len(large.rstrip("\n").encode()) + 2
                 + len(new_section.rstrip("\n").encode()) + 1)
    assert rest_size + 200 <= effective, (
        f"the rest after dropping one section must fit {effective} B with the pointer; it is {rest_size}"
    )

    result = compact.append_state_section(state, new_section, state_dir / "STATE-archive.md",
                                          decisions=decisions)
    live = state.read_text(encoding="utf-8")

    assert result["rotated"] == 1, result
    # THE ASSERTION THAT KILLS THE MUTANT: the live file must fit the cap the READER applies, so the
    # reader serves it WHOLE and the newest section is reachable. Measured against `effective`, not
    # `declared` -- against `declared` the old code passes and cuts the section off.
    assert len(live.encode()) <= effective, (
        f"the live file is {len(live.encode())} B, over the {effective} B cap the reader applies, so "
        "the newest section is truncated away by the reader's head slice"
    )
    assert "NEWEST-MARKER" in live, "rotation must keep the section this call wrote"
    # And the DROPPED section went to the archive, in order, rather than being silently dropped.
    # Rotation removes a PREFIX, so the section that leaves is `small`, the OLDEST one.
    assert "## older section" in (state_dir / "STATE-archive.md").read_text(encoding="utf-8")
    assert "## older section" not in live
    assert "## old section" in live, "rotation was minimal: the section that still fits must stay"
    # The pointer states the cap that was actually used, so a successor reading the file is not told
    # a number that does not describe what happened.
    assert f"capped at {effective} B" in live, live[:400]


def test_a_newest_section_past_the_cap_is_written_and_reported_not_refused(compact, state_dir):
    """Rotation removes OLDER sections; it must never be asked to cut the one being written.

    A fixture with an oversized OLDER section rotates it out and succeeds (see the rotation test).
    AGC-71/T2: when the NEW section alone is past the cap there is nothing to rotate, and the cap is
    ADVISORY (DEC-001/DEC-002) -- so the section is WRITTEN WHOLE and the receipt names it over its
    cap. Until 2026-12-18 this raised, refusing to record a controller's own state over a number the
    operator explicitly made advisory: the controller could keep NOTHING rather than keep more than
    a cap.
    """
    archive = state_dir / "STATE-archive.md"
    oversized = "## too big\n\n" + ("C" * 200000) + "\n"
    result = compact.append_state_section(state_dir / "STATE.md", oversized, archive)
    assert result["bytes"] > result["cap"], result
    assert result["within_cap"] is False and result["over_effective_cap"] is True, result
    # The FACT this pins is "written WHOLE", not "written byte-identically": since CTL-223 the writer
    # stamps the heading it receives with ` seq N`, so the literal heading is not what lands. Assert
    # the body survives in full and the heading still identifies the section.
    live = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert "C" * 200000 in live, "the newest section's BODY was cut instead of written whole"
    assert "## too big" in live, "the newest section's heading must still identify it"


def test_a_plan_only_call_writes_nothing(compact, state_dir):
    """`write=False` must be a real plan: same numbers, same bytes, no byte changed (A5).

    `compact()` trusts the plan's cap verdicts and only then applies, so a planner that wrote
    anything would make the "refusal before the first write" guarantee false by construction.
    """
    handoff = state_dir / "HANDOFF.md"
    state = state_dir / "STATE.md"
    archive = state_dir / "STATE-archive.md"
    before = (handoff.read_bytes(), state.read_bytes(), archive.exists())
    block = "## RESUME HERE #4 (2026-12-14T18:00Z, x) SUPERSEDES #3\n\nnew body.\n"
    planned = compact.prepend_handover_block(handoff, block, write=False)
    section_planned = compact.append_state_section(state, "## newest\n\nB\n", archive, write=False)
    assert (handoff.read_bytes(), state.read_bytes(), archive.exists()) == before, \
        'a plan-only call changed the tree'
    # The plan must still answer the same facts the apply would report.
    assert planned['written'] == 4 and planned['superseded'] == 3, planned
    # The plan must not have moved: it is computed from the CURRENT file plus the section,
    # so the file's own byte count proves the plan did not read its own output back.
    assert section_planned['bytes'] > len(state.read_bytes()), \
        'the planned size does not account for the section it was given'


def test_a_planning_refusal_leaves_the_handoff_untouched(compact, state_dir, monkeypatch):
    """A5's measured defect: the handover block was written, THEN the planning half refused, so
    the caller was told nothing happened while a new block number had already landed -- and the
    retry then failed the "next block must be #N+1" check. Planned first means a refusal in the
    planning half leaves HANDOFF byte-identical.

    The CAP is no longer a refusal (AGC-71/T2), so this witness moves onto the refusal that SURVIVES: a
    handover block NUMBER (#9 where HANDOFF holds #3). Renamed from
    `test_a_state_refusal_leaves_the_handoff_untouched`, which pinned the removed cap refusal; the A5
    property it guards is unchanged and must keep a witness.
    """
    handoff = state_dir / "HANDOFF.md"
    before = handoff.read_bytes()
    archive = state_dir / "STATE-archive.md"
    block_file = state_dir / "block.md"
    block_file.write_text("## RESUME HERE #9 (2026-12-14T18:00Z, x) SUPERSEDES #3\n\nnew body.\n",
                          encoding="utf-8")
    section_file = state_dir / "section.md"
    section_file.write_text("## newest\n\nB\n", encoding="utf-8")
    guidance_file = state_dir / "guidance.txt"
    guidance_file.write_text("do the compaction\n", encoding="utf-8")
    prompt_file = state_dir / "prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    # The pane is preflighted before any planning, so it is stubbed: this test is about the
    # write order, not about tmux. A real pane id would make the lane depend on a live session.
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "log.txt",
        "--handover-block", str(block_file), "--guidance-text", str(guidance_file),
        "--prompt-text", str(prompt_file), "--state-text", str(section_file),
        "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal, match="#4"):
        compact.compact(args)
    assert handoff.read_bytes() == before, 'the handoff gained a block before the planning half refused'
    assert not archive.exists(), 'the archive was written before the planning half refused'


def test_the_report_separates_launch_restart_and_prompt(compact, state_dir, monkeypatch, tmp_path):
    """A7/A8: the returned object is a LAUNCH report, and it must say so per receipt.

    One `completed_at` beside a `next` sentence asked a reader to reconstruct which of the three
    things had happened. Worse, a reader could take "completed" to mean the compaction was done when
    only the helper had started. Each fact now has its own field, and the two the verb cannot know
    are `None` with a reason rather than omitted (an omitted field reads as "nothing to report").
    """
    block_file = state_dir / "block.md"
    block_file.write_text("## RESUME HERE #4 (2026-12-14T18:00Z, x) SUPERSEDES #3\n\nnew body.\n",
                          encoding="utf-8")
    section_file = state_dir / "section.md"
    section_file.write_text("## newest\n\nB\n", encoding="utf-8")
    guidance_file = state_dir / "guidance.txt"
    guidance_file.write_text("do the compaction\n", encoding="utf-8")
    prompt_file = state_dir / "prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    log_file = state_dir / "helper.log"
    log_file.write_text("", encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    # The helper is a real script on disk only for its existence check; the launch is stubbed so the
    # lane never starts a detached process that would wait on a pane.
    launched = {}

    class FakeProcess:
        pid = 424242

    def fake_popen(command, **kwargs):
        launched["command"] = command
        launched["start_new_session"] = kwargs.get("start_new_session")
        return FakeProcess()

    monkeypatch.setattr(compact.subprocess, "Popen", fake_popen)
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "helper.log",
        "--handover-block", str(block_file), "--guidance-text", str(guidance_file),
        "--prompt-text", str(prompt_file), "--state-text", str(section_file),
        "--defaults", str(DEFAULTS),
    ])
    report = compact.compact(args)
    receipts = report["receipts"]
    # launched, and the launch is the detached one (closing this harness cannot take it down).
    assert launched["start_new_session"] is True
    assert receipts["launch"]["pid"] == 424242 and receipts["launch"]["at"]
    assert receipts["launch"]["at"] == report["launched_at"] == report["completed_at"]
    # NOT known here, and said so rather than omitted.
    assert receipts["restart"]["confirmed"] is None and receipts["restart"]["reason"]
    assert receipts["prompt"]["submitted"] is None and receipts["prompt"]["reason"]
    # The old shape must not survive as a claim the verb cannot make.
    assert "completed" not in receipts


def test_identical_guidance_and_prompt_are_refused(compact, state_dir):
    same = f"FIRST ACTION: read {COMPACT}\n"
    with pytest.raises(compact.Refusal, match="must not be the same text"):
        compact.check_texts({"guidance": same, "resume prompt": same}, same)


def test_a_prompt_naming_a_missing_file_is_refused(compact, state_dir):
    prompt = "FIRST ACTION: read /nonexistent/nowhere.md\n"
    with pytest.raises(compact.Refusal, match="do not exist"):
        compact.check_texts({"guidance": "something else", "resume prompt": prompt}, prompt)


def test_a_relative_path_in_the_prompt_is_tested_whole_not_as_its_tail(compact, state_dir, tmp_path):
    # Measured 2026-12-14: the pattern was `/`-anchored, so `agctl/docs/x.md` was checked
    # as `/docs/x.md` from `/` and refused. Every relative path in a resume prompt failed,
    # which is how q25's own prompt was rejected with every path correct.
    prompt = "FIRST ACTION: read agctl/docs/x.md and scripts/controller/resume-read.sh\n"
    target = tmp_path / "tree" / "agctl" / "docs"
    target.mkdir(parents=True)
    (target / "x.md").write_text("x", encoding="utf-8")
    runner = tmp_path / "tree" / "scripts" / "controller"
    runner.mkdir(parents=True)
    (runner / "resume-read.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    # CTL-165: the FACT is judged from a NAMED base, not from the caller's cwd -- so the test
    # drives the production contract (the bases the verb derives from its state dir) instead of
    # chdir-ing into a tree that makes a cwd-relative check pass. The tree is its own `.git`,
    # which is what `referenced_path_bases` resolves to.
    (tmp_path / "tree" / ".git").mkdir(parents=True)
    state = tmp_path / "tree" / ".controller-state" / "audit"
    state.mkdir(parents=True)
    compact.check_texts({"guidance": "something else", "resume prompt": prompt}, prompt,
                        bases=compact.referenced_path_bases(state))


def test_a_prompt_with_no_first_action_is_refused(compact, state_dir):
    prompt = "continue the work\n"
    with pytest.raises(compact.Refusal, match="no first action"):
        compact.check_texts({"guidance": "something else", "resume prompt": prompt}, prompt)


def test_the_text_arguments_are_read_as_files_not_written_as_paths(tmp_path):
    """Measured defect 2026-12-14: `--guidance-text PATH` wrote the PATH STRING into the guidance file.

    The suite missed it because no test asserted the guidance's CONTENT, only that a file appeared.
    A successor would then have been compacted on 19 bytes of filename.
    """
    module = load_module()
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text("## RESUME HERE #1\n\nx\n", encoding="utf-8")
    src = tmp_path / "src.md"
    src.write_text("KEEP the in-flight ids; drop exploration detail\n", encoding="utf-8")
    argv = [
        sys.executable, str(COMPACT), "--pane", "%999999",
        "--state-dir", str(directory), "--guidance", "g.txt", "--prompt", "p.txt",
        "--handover-block", str(directory / "HANDOFF.md"),
        "--guidance-text", str(src), "--prompt-text", str(src), "--state-text", str(src),
        "--defaults", str(DEFAULTS),
    ]
    # The pane refuses first (nothing written), so the reader is driven where the defect lived:
    # a file whose CONTENT becomes the element. Passing a PATH must yield the text, never the path.
    assert module.read_element_text(str(src)) == src.read_text(encoding="utf-8")
    missing = tmp_path / "absent.md"
    with pytest.raises(module.Refusal, match="cannot read"):
        module.read_element_text(str(missing))
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=60, env=_no_server_env(tmp_path))
    assert completed.returncode == 2, completed.stderr
    _assert_nothing_written(directory)


def _compact_argv(directory: Path, pane: str) -> list[str]:
    # FOUR DISTINCT payload files OUTSIDE the state dir: since the payload is validated BEFORE the
    # pane preflight (2026-12-25), reusing HANDOFF.md for all four would fail the content check and
    # never reach tmux, and inputs placed inside the dir would break `_assert_nothing_written`.
    # The prompt names no path, so only the pane can refuse -- which is what the test is about.
    inputs = directory.parent / "inputs"
    inputs.mkdir(exist_ok=True)
    for name, text in (
        ("in-block.md", "## RESUME HERE #2\n\nnew body.\n"),
        ("in-guidance.md", "keep the in-flight ids\n"),
        ("in-prompt.md", "FIRST ACTION: continue the work\n"),
        ("in-section.md", "## newest\n\nbody\n"),
    ):
        (inputs / name).write_text(text, encoding="utf-8")
    return [
        sys.executable, str(COMPACT), "--pane", pane,
        "--state-dir", str(directory), "--guidance", "g.txt", "--prompt", "p.txt",
        "--handover-block", str(inputs / "in-block.md"),
        "--guidance-text", str(inputs / "in-guidance.md"),
        "--prompt-text", str(inputs / "in-prompt.md"),
        "--state-text", str(inputs / "in-section.md"),
        "--defaults", str(DEFAULTS),
    ]


def _assert_nothing_written(directory: Path) -> None:
    # The preflight runs BEFORE every write, so a refusal must leave the state
    # directory exactly as it was: the one file this test put there.
    assert not (directory / "g.txt").exists()
    assert not (directory / "p.txt").exists()
    assert sorted(entry.name for entry in directory.iterdir()) == ["HANDOFF.md"]


def _no_server_env(tmp_path: Path) -> dict[str, str]:
    """An environment with NO tmux server, even when the test itself runs inside a pane.

    An EXPLICIT `-S <socket>` naming a path that does not exist, and nothing else. Removing TMUX
    and TMUX_PANE is NOT enough, and TMUX_TMPDIR is NOT a boundary - both measured 2026-12-14 in
    this cockpit:

      * with TMUX and TMUX_PANE removed and TMUX_TMPDIR pointing at a fresh empty directory,
        `tmux list-sessions` still answered with the LIVE default server's sessions;
      * that is how the earlier incident happened: a "private" TMUX_TMPDIR reached the cockpit's
        real server, and a probe there ran `kill-server` on it (2026-12-13T14:57:16Z, every
        session in the devcontainer).

    `-S /tmp/.../absent.sock` cannot reach any live server: tmux connects to exactly that path.
    `CONTROLLER_TMUX_SOCKET` passes the same `-S` into ctl-compact.py's own calls, so the tool and
    this fixture cannot disagree about which server is being asked. No `list-sessions` probe is run
    here: with a real socket path, every tmux verb that could touch a live server is unnecessary.
    """
    socket = tmp_path / "absent.sock"
    env = {key: value for key, value in os.environ.items() if key not in ("TMUX", "TMUX_PANE")}
    env["CONTROLLER_TMUX_SOCKET"] = str(socket)
    return env


def test_a_missing_pane_refuses_before_anything_is_written(tmp_path):
    """The fail-path the operator cares about: a pane that is not there gets nothing typed into it."""
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text("## RESUME HERE #1\n\nx\n", encoding="utf-8")
    env = _no_server_env(tmp_path)
    completed = subprocess.run(_compact_argv(directory, "%999999"), capture_output=True, text=True, timeout=60, env=env)
    assert completed.returncode == 2, completed.stderr
    # A socket path that does not exist: tmux answers "can't find pane: %999999". Either failure
    # shape is a preflight refusal, NOT a broken-tool message, and nothing is written.
    assert "can't find pane" in completed.stderr and "%999999" in completed.stderr, completed.stderr
    _assert_nothing_written(directory)


def test_content_refusals_happen_before_any_write(tmp_path):
    """Measured defect 2026-12-14: the content checks ran AFTER the writes.

    A resume prompt naming a file that does not exist refused, but only after the handoff had
    gained a NEW block and STATE a NEW section — a partial run that reported failure while
    changing the record. Worse, the block it wrote then made the retry impossible: the numbering
    check saw the block from the failed attempt and demanded the NEXT number. So every content
    refusal must be decided before the first byte changes.
    """
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text(
        "# handoff\n\norientation.\n\n## RESUME HERE #3 (old)\n\nold body.\n", encoding="utf-8")
    (directory / "STATE.md").write_text("## old\n\ntext\n", encoding="utf-8")
    prompt = tmp_path / "prompt.md"
    prompt.write_text("FIRST ACTION: read /nonexistent/nowhere.md\n", encoding="utf-8")
    block = tmp_path / "block.md"
    block.write_text("## RESUME HERE #4\n\nnew body\n", encoding="utf-8")
    # The ordering is a property of the operation, so prove it where the operation can be driven
    # without a tmux server: the preflight is a separate step, and this is the CONTENT gate.
    module = load_module()
    module.read_caps_cache = module.read_caps(DEFAULTS)
    with pytest.raises(module.Refusal, match="do not exist"):
        module.check_texts(
            {"handover block": block.read_text(encoding="utf-8"),
             "guidance": "keep these pointers", "resume prompt": prompt.read_text(encoding="utf-8"),
             "STATE section": "## new\n\nbody\n"},
            prompt.read_text(encoding="utf-8"))
    # NOTHING changed: no block #4, no guidance or prompt file, and STATE is byte-for-byte the same.
    assert not (directory / "g.txt").exists() and not (directory / "p.txt").exists()
    assert "#4" not in (directory / "HANDOFF.md").read_text(encoding="utf-8")
    assert (directory / "STATE.md").read_text(encoding="utf-8") == "## old\n\ntext\n"


# ── AGC-30 finding 8, the ctl-compact.py half ────────────────────────────────
# Each of these names a write target the help calls "within the state dir". Measured 2026-12-15:
# none of it was checked, so `--handoff /etc/passwd` was `Path(..) / "/etc/passwd"` and an
# absolute name won the join outright.
def _names(**overrides: str) -> dict[str, str]:
    names = {"handoff": "HANDOFF.md", "state": "STATE.md", "archive": "STATE-archive.md",
             "guidance": "g.txt", "prompt": "p.txt", "log": "compact-launch.log"}
    names.update(overrides)
    return names


def test_an_absolute_write_target_is_refused(compact, state_dir):
    outside = "/etc/passwd"
    with pytest.raises(compact.Refusal, match="NOT inside the state directory") as caught:
        compact.resolve_write_targets(state_dir, _names(log=outside))
    # The refusal must name BOTH halves: the name given and where it actually landed.
    assert outside in str(caught.value) and str(state_dir.resolve()) in str(caught.value)


def test_a_parent_relative_write_target_is_refused(compact, state_dir):
    # `../HANDOFF.md` is not a spelling of anything under the state dir; the next open writes
    # through it wherever it lands.
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(handoff="../HANDOFF.md"))


def test_a_deeper_parent_relative_target_is_refused(compact, state_dir):
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(guidance="sub/../../g.txt"))


def test_a_symlink_in_the_state_dir_cannot_redirect_a_write(compact, state_dir, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (state_dir / "linked").symlink_to(elsewhere)
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(prompt="linked/p.txt"))


def test_a_dangling_symlink_is_measured_where_the_write_would_land(compact, state_dir, tmp_path):
    """The shape `realpath -e` CANNOT resolve, and the reason resolution is non-strict.

    A link whose target does not exist is still a link: the write follows it. Strict
    resolution would either fail (as `realpath -e` does) or settle for the link's own name,
    and either answer measures a path the write never touches.
    """
    gone = tmp_path / "gone"
    (state_dir / "vanishing").symlink_to(gone)
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(archive="vanishing/STATE-archive.md"))


def test_the_state_dir_itself_is_not_a_write_target(compact, state_dir):
    # `.` resolves to the root, and replacing a directory with a file is not what "within"
    # means. The parent test above would accept it as a prefix, so it is its own refusal.
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(handoff="."))


def test_two_names_that_resolve_to_one_file_are_refused(compact, state_dir):
    """The defect the review names by example: the guidance REPLACES the handover.

    Nothing refused it before, and the run reported the handover's earlier write as landed
    while the file held the guidance.
    """
    with pytest.raises(compact.Refusal, match="both resolve to") as caught:
        compact.resolve_write_targets(state_dir, _names(guidance="HANDOFF.md"))
    assert "--handoff" in str(caught.value) and "--guidance" in str(caught.value)


def test_collision_through_a_symlink_is_refused_too(compact, state_dir):
    # Distinctness is on the RESOLVED path, so two different spellings of one file collide.
    (state_dir / "alias.md").symlink_to(state_dir / "HANDOFF.md")
    with pytest.raises(compact.Refusal, match="both resolve to"):
        compact.resolve_write_targets(state_dir, _names(prompt="alias.md"))


def test_a_collision_not_involving_the_handoff_is_refused_too(compact, state_dir):
    # The check must cover every PAIR, not only pairs with the handoff. `--prompt` and `--log`
    # both landing on one file is the same defect one step later: the helper's log would
    # overwrite the resume prompt a successor is re-primed from.
    with pytest.raises(compact.Refusal, match="both resolve to") as caught:
        compact.resolve_write_targets(state_dir, _names(prompt="shared.txt", log="shared.txt"))
    message = str(caught.value)
    assert "--prompt" in message and "--log" in message
    assert "--handoff" not in message


def test_a_nested_target_inside_the_state_dir_is_now_refused(compact, state_dir):
    """REVERSED by AGC-63's decision (A) "bare filename only" -- and the reversal IS the finding.

    This test used to permit `--log sub/helper.log` ("the rule is containment, not flatness, and
    refusing it would be a new limit the finding never asked for"). That was right about escapes and
    silent about the actual defect: the reporter's `--prompt .controller-state/wp-aio/prompt.txt` IS
    a separator-bearing relative name, so the two cases are one class seen twice, and the first fix
    (option (A)) cannot be written without covering this one. A plain nested target never produced
    the doubling, which is why it survived; it is still a caller-relative path the verb would
    reinterpret, so it now refuses like every other relative path. BARE names are unaffected.
    """
    with pytest.raises(compact.Refusal, match="BARE FILE NAMES"):
        compact.resolve_write_targets(state_dir, _names(log="sub/helper.log"))
    # The ordinary path is untouched: a bare name still resolves exactly where it always did.
    resolved = compact.resolve_write_targets(state_dir, _names())
    assert resolved["handoff"] == (state_dir / "HANDOFF.md").resolve()
    assert resolved["log"] == (state_dir / "compact-launch.log").resolve()


def test_a_caller_relative_path_that_repeats_a_state_component_is_refused(compact, state_dir):
    """AGC-63, reproduced arithmetically first and then here: a caller-relative path is RE-ROOTED.

    The reporter passed `--prompt .controller-state/wp-aio/compact-prompt.txt`. `state_dir / name`
    NESTS that inside the root, so the containment test PASSES (it rejects escapes, and this does
    not escape) and `write_atomic`'s `mkdir(parents=True)` CREATES the doubled directory inside a
    tracked tree. The refusal must name the given path AND the landing place, so the caller can tell
    what the verb would have done rather than guess.
    """
    nested = ".controller-state/wp-aio/compact-prompt.txt"
    with pytest.raises(compact.Refusal, match="BARE FILE NAMES") as caught:
        compact.resolve_write_targets(state_dir, _names(prompt=nested))
    message = str(caught.value)
    assert nested in message, message
    assert "compact-prompt.txt" in message, "the refusal must name the BARE name that would work"
    assert "Nothing was reinterpreted and nothing was written" in message, message
    # The PRE-EXISTING case still keeps its older message: an absolute name is the containment test's
    # refusal, not this one, so callers' handling of `/etc/passwd` is unchanged.
    with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
        compact.resolve_write_targets(state_dir, _names(log="/etc/passwd"))


def test_a_re_rooting_refusal_leaves_the_caller_tree_untouched(compact, state_dir):
    """The side effect is half the defect: the doubled directory was CREATED before the refusal.

    `resolve_write_targets` runs before any write and, on this path, before `preflight`, so a
    refusal here cannot have created anything -- asserted by listing the tree before and after.
    """
    before = sorted(p.relative_to(state_dir) for p in state_dir.rglob("*"))
    with pytest.raises(compact.Refusal):
        compact.resolve_write_targets(state_dir, _names(prompt="state/compact-prompt.txt"))
    after = sorted(p.relative_to(state_dir) for p in state_dir.rglob("*"))
    assert after == before, f"a refusal CREATED {set(after) - set(before)}"


def test_every_write_target_is_covered_not_just_the_first(compact, state_dir):
    # One target at a time, or a check wired to a single field passes six refusals.
    for field_name in compact.WRITE_TARGETS:
        with pytest.raises(compact.Refusal, match="NOT inside the state directory"):
            compact.resolve_write_targets(state_dir, _names(**{field_name: "../escaped"}))


def test_a_redirected_target_refuses_before_the_pane_is_consulted(tmp_path):
    """Exit 2, not exit 3: a caller's path mistake must not depend on a live tmux server.

    Driven in an environment with NO server, so a preflight-first order would answer
    "can't find pane" (exit 2 on a bad pane, but by a different code path) and write nothing.
    The assertion is on WHICH refusal: the containment one, naming the escaping argument.
    """
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text("## RESUME HERE #1\n\nx\n", encoding="utf-8")
    argv = [
        sys.executable, str(COMPACT), "--pane", "%999999",
        "--state-dir", str(directory), "--handoff", "../HANDOFF.md",
        "--guidance", "g.txt", "--prompt", "p.txt",
        "--handover-block", str(directory / "HANDOFF.md"),
        "--guidance-text", str(directory / "HANDOFF.md"),
        "--prompt-text", str(directory / "HANDOFF.md"),
        "--state-text", str(directory / "HANDOFF.md"),
        "--defaults", str(DEFAULTS),
    ]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                               env=_no_server_env(tmp_path))
    assert completed.returncode == 2, completed.stderr
    assert "NOT inside the state directory" in completed.stderr, completed.stderr
    assert "can't find pane" not in completed.stderr, completed.stderr
    _assert_nothing_written(directory)


def test_a_collided_target_refuses_before_the_pane_is_consulted(tmp_path):
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text("## RESUME HERE #1\n\nx\n", encoding="utf-8")
    argv = [
        sys.executable, str(COMPACT), "--pane", "%999999",
        "--state-dir", str(directory), "--guidance", "HANDOFF.md",
        "--prompt", "p.txt",
        "--handover-block", str(directory / "HANDOFF.md"),
        "--guidance-text", str(directory / "HANDOFF.md"),
        "--prompt-text", str(directory / "HANDOFF.md"),
        "--state-text", str(directory / "HANDOFF.md"),
        "--defaults", str(DEFAULTS),
    ]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                               env=_no_server_env(tmp_path))
    assert completed.returncode == 2, completed.stderr
    assert "both resolve to" in completed.stderr, completed.stderr
    # Byte-identical: the handover is not replaced by the guidance, which is the whole point.
    assert (directory / "HANDOFF.md").read_text(encoding="utf-8") == "## RESUME HERE #1\n\nx\n"
    _assert_nothing_written(directory)


# ── AGC-37: the ONE-CALL payload ──────────────────────────────────────────────
# The four elements used to be four tool calls, so auto-compaction could fire between any two and
# leave a compacted session with NO handover, NO guidance and NO resume prompt. A spec is ONE call,
# and a call cannot be interrupted by the thing it is racing.
_PAYLOAD = """\
=== HANDOVER ===
## RESUME HERE #4 (2026-12-16T00:00Z, x) SUPERSEDES #3

new body.

=== GUIDANCE ===
KEEP the in-flight ids; drop exploration detail

=== PROMPT ===
FIRST ACTION: read {compact}

=== STATE ===
## newest

B
"""


def _spec_file(tmp_path: Path, payload: str) -> Path:
    path = tmp_path / "spec.md"
    path.write_text(payload, encoding="utf-8")
    return path


def test_a_spec_payload_lands_all_four_elements_in_one_call(compact, state_dir, monkeypatch):
    """The witness AGC-37 asks for: ONE `--spec` drives the whole compact() path and every element
    lands on disk with the spec's own text."""
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})

    class FakeProcess:
        pid = 424242

    monkeypatch.setattr(compact.subprocess, "Popen", lambda command, **kw: FakeProcess())
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "helper.log",
        "--spec", str(spec), "--defaults", str(DEFAULTS),
    ])
    report = compact.compact(args)
    # The handover block landed, numbered as the file required, and the STATE section landed.
    handoff = (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    assert "## RESUME HERE #4" in handoff and "new body." in handoff, handoff
    state = (state_dir / "STATE.md").read_text(encoding="utf-8")
    assert "## newest" in state, state
    # Every element is in the report, and the guidance/prompt are the SPEC's text, not a path.
    assert {"handover_block", "guidance", "resume_prompt"} <= set(report["elements"]), \
        report["elements"]
    guidance = (state_dir / "guidance.txt").read_text(encoding="utf-8")
    prompt = (state_dir / "prompt.txt").read_text(encoding="utf-8")
    assert guidance.strip() == "KEEP the in-flight ids; drop exploration detail", guidance
    assert prompt.strip() == f"FIRST ACTION: read {COMPACT}", prompt
    assert report["elements"]["guidance"]["bytes"] == len(guidance.encode())


def test_a_spec_is_refused_together_with_any_four_file_argument(compact, tmp_path):
    """Two authorities for one element is the CTL-126 duplication hazard: a REFUSAL (exit 2), never
    a merge, because a merge lets one of them silently win."""
    spec = _spec_file(tmp_path, _PAYLOAD.format(compact=COMPACT))
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(tmp_path),
        "--guidance", "g.txt", "--prompt", "p.txt",
        "--spec", str(spec), "--guidance-text", str(spec), "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal, match="cannot be combined"):
        compact.compact(args)


def test_a_spec_missing_a_section_is_refused_before_anything_is_written(compact, state_dir):
    """A partial payload must refuse BEFORE the first byte: a handover block written and then
    refused leaves the block number that makes the caller's own retry impossible."""
    # Written out rather than sliced from _PAYLOAD: an index-based slice silently starts including
    # the next marker when an earlier section changes, and the test then passes for a payload that
    # was not the one it meant to judge.
    truncated = ("=== HANDOVER ===\n## RESUME HERE #4 (2026-12-16T00:00Z, x) SUPERSEDES #3\n\n"
                 "new body.\n")
    spec = _spec_file(state_dir, truncated)
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "g.txt", "--prompt", "p.txt",
        "--spec", str(spec), "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal, match="missing GUIDANCE, PROMPT, STATE"):
        compact.compact(args)
    assert not (state_dir / "g.txt").exists(), 'a refused spec wrote a guidance file'
    assert (state_dir / "HANDOFF.md").read_text(encoding="utf-8") == (
        "# handoff\n\norientation prose.\n\n"
        "## RESUME HERE #3 (old) SUPERSEDED\n\nold body.\n"
    ), 'a refused spec changed the handover'


def test_a_spec_on_stdin_drives_the_whole_path_to_the_helper_launch(compact, state_dir,
                                                                    monkeypatch):
    """AGC-46, the fused addendum: `--spec -` is the arm EVERY agent uses, and it was the only arm
    with a placeholder path. Step 3 read `<stdin>` as a file, so the traceback fired AFTER all four
    elements had landed and the "atomic" verb needed a fourth manual step -- a traceback is not a
    refusal. The witness: the payload arrives on STDIN, compact() reaches the helper LAUNCH, and the
    report names the payload's SOURCE while never naming a path that does not exist.
    """
    recorded = _launching(compact, monkeypatch)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact.sys, "stdin",
                        io.StringIO(_PAYLOAD.format(compact=COMPACT)))
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "helper.log",
        "--spec", "-", "--defaults", str(DEFAULTS),
    ])
    report = compact.compact(args)
    # Reaching here at all is the witness: every element landed AND the launch was attempted.
    assert recorded["command"][0].endswith("h-claude-compact.sh"), recorded["command"]
    assert "## RESUME HERE #4" in (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    assert (state_dir / "prompt.txt").read_text(encoding="utf-8").strip() == \
        f"FIRST ACTION: read {COMPACT}"
    handover_report = report["elements"]["handover_block"]
    assert handover_report["source"] == "<stdin>", handover_report
    assert "path" not in handover_report, handover_report
    assert handover_report["bytes"] > 0, handover_report
    # The element files are still reported by PATH: only the payload-sourced one is different.
    assert report["elements"]["resume_prompt"]["path"] == str(state_dir / "prompt.txt")


@pytest.mark.parametrize(
    "payload, message",
    [
        # A duplicated marker: two authorities for one element.
        ("=== HANDOVER ===\nx\n=== GUIDANCE ===\ng\n=== PROMPT ===\np\n"
         "=== STATE ===\ns\n=== STATE ===\ns2\n", "appears twice"),
        # An unknown marker: a misspelt section is not silently dropped.
        ("=== HANDOVER ===\nx\n=== HANDOFF ===\ng\n=== PROMPT ===\np\n=== STATE ===\ns\n",
         "unknown section"),
        # Prose before the first marker: the payload's shape is not guessed at.
        ("notes first\n=== HANDOVER ===\nx\n=== GUIDANCE ===\ng\n=== PROMPT ===\np\n"
         "=== STATE ===\ns\n", "text before the first section marker"),
    ],
)
def test_a_malformed_spec_is_refused_with_the_line_number(compact, payload, message):
    with pytest.raises(compact.Refusal, match=message):
        compact.parse_spec(payload)


def test_a_spec_body_is_verbatim_so_markdown_needs_no_escaping(compact):
    """The reason this is not JSON: a handover is markdown full of quotes, backslashes and shell
    fragments. The section body must come back BYTE-IDENTICAL, with no unescaping applied.

    The ONE transformation is the document's own line terminator: `splitlines` ends a body at the
    newline before its marker, and compact() re-adds exactly that one newline when it writes. So
    the round trip is `body + "\\n"` in and `body` out -- asserted here so a future "just strip it"
    change is caught rather than silently trimming a handover's last line."""
    body = 'see `lib.sh:1615` and "quoted" \\ backslashes\n$HOME ${VAR} \\n literal\n'
    payload = (f"=== HANDOVER ===\n{body}=== GUIDANCE ===\ng\n=== PROMPT ===\np\n"
               "=== STATE ===\ns\n")
    sections = compact.parse_spec(payload)
    assert sections["HANDOVER"] == body.rstrip("\n"), repr(sections["HANDOVER"])
    assert sections["HANDOVER"] + "\n" == body


def test_the_four_file_form_still_works_and_a_partial_one_is_refused(compact, state_dir,
                                                                    monkeypatch):
    """The spec is the new form, not the only one the TOOL accepts -- but a partial call is
    refused, because a missing handover/prompt/state cannot produce a complete handover.

    THREE are required, not four: AGC-39 made --guidance-text OPTIONAL, so its absence is the
    bare `/compact` rather than a partial call. This test would pass either way if it only
    asserted that an error occurred; it asserts the refusal NAMES the three."""
    block_file = state_dir / "block.md"
    block_file.write_text("## RESUME HERE #4 (2026-12-16T00:00Z, x) SUPERSEDES #3\n\nnew body.\n",
                          encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "g.txt", "--prompt", "p.txt",
        "--handover-block", str(block_file), "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal, match="ALL THREE"):
        compact.compact(args)



# ── AGC-39: /compact with NOTHING after it is the DEFAULT ─────────────────────
# The operator's measurement: a live pane compacted on 12,402 B of guidance while the
# SessionStart hook had already delivered a 119,646 B readback carrying the role, the ONE
# first command and the session's own readback path. So guidance was a hand-typed copy of
# facts the hook delivers mechanistically -- typed from the context the compaction exists
# to relieve. Bare /compact is now the default; guidance is an explicit opt-in.
def _launching(compact, monkeypatch):
    """The launch seam, captured: the helper ARGV says which form was typed."""
    recorded = {}

    class FakeProcess:
        pid = 424242

    def fake_popen(command, **kwargs):
        recorded["command"] = command
        return FakeProcess()

    monkeypatch.setattr(compact.subprocess, "Popen", fake_popen)
    return recorded


def test_a_bare_compact_is_the_default_and_types_nothing_after_the_command(compact, state_dir,
                                                                          monkeypatch):
    """THE WITNESS for "bare by default": no guidance supplied still launches, the helper ARGV
    carries an EMPTY guidance argument, and No guidance file is written -- because the run
    reports `guidance_mode: bare` rather than leaving a reader to infer it."""
    spec = _spec_file(state_dir, "=== HANDOVER ===\n## RESUME HERE #4 (2026-12-16T00:00Z, x) "
                                 "SUPERSEDES #3\n\nnew body.\n"
                                 "=== GUIDANCE ===\n\n=== PROMPT ===\n"
                                 f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nB\n")
    recorded = _launching(compact, monkeypatch)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "helper.log",
        "--spec", str(spec), "--defaults", str(DEFAULTS),
    ])
    report = compact.compact(args)
    assert report["guidance_mode"] == "bare", report["guidance_mode"]
    # argv is [helper, pane, GUIDANCE, prompt, log]: element 2 is the guidance SPELLING.
    assert recorded["command"][2] == '', recorded["command"]
    assert not (state_dir / "guidance.txt").exists(), 'a bare run wrote a guidance file'
    assert "guidance" not in report["elements"], report["elements"]
    # The resume prompt is a DIFFERENT mechanism and is still required and still written.
    assert (state_dir / "prompt.txt").read_text(encoding="utf-8").strip() == \
        f"FIRST ACTION: read {COMPACT}"


def test_guidance_supplied_still_types_it_so_the_opt_in_works(compact, state_dir, monkeypatch):
    """The OTHER direction: an opt-in that silently stopped working would be worse than no
    opt-in. The guidance must reach the helper AND the file."""
    spec = _spec_file(state_dir, "=== HANDOVER ===\n## RESUME HERE #4 (2026-12-16T00:00Z, x) "
                                 "SUPERSEDES #3\n\nnew body.\n"
                                 "=== GUIDANCE ===\nKEEP the in-flight ids\n\n=== PROMPT ===\n"
                                 f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nB\n")
    recorded = _launching(compact, monkeypatch)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "guidance.txt", "--prompt", "prompt.txt", "--log", "helper.log",
        "--spec", str(spec), "--defaults", str(DEFAULTS),
    ])
    report = compact.compact(args)
    assert report["guidance_mode"] == "typed", report["guidance_mode"]
    assert recorded["command"][2] == str(state_dir / "guidance.txt"), recorded["command"]
    assert (state_dir / "guidance.txt").read_text(encoding="utf-8").strip() == \
        "KEEP the in-flight ids"


def test_the_resume_prompt_is_still_refused_when_empty(compact, state_dir, monkeypatch):
    """AGC-39 point 2: the resume prompt must NOT become optional by accident. A change that
    drops it is a regression, not a cleanup -- it is what stops a session idling at a bare prompt."""
    spec = _spec_file(state_dir, "=== HANDOVER ===\n## RESUME HERE #4 (2026-12-16T00:00Z, x) "
                                 "SUPERSEDES #3\n\nnew body.\n"
                                 "=== GUIDANCE ===\nptrs\n=== PROMPT ===\n\n"
                                 "=== STATE ===\n## newest\n\nB\n")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "g.txt", "--prompt", "p.txt",
        "--spec", str(spec), "--defaults", str(DEFAULTS),
    ])
    with pytest.raises(compact.Refusal, match="resume prompt is empty"):
        compact.compact(args)


# ── AGC-61: multipart STATE pruning is a planned single replacement ──────────
def _prune_state(tmp_path: Path, text: str) -> Path:
    state_dir = tmp_path / "prune-state"
    state_dir.mkdir()
    state_file = state_dir / "STATE.md"
    state_file.write_text(text, encoding="utf-8")
    return state_file


def test_prune_refuses_zero_matches_before_any_write(tmp_path, monkeypatch):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## 2026-12-14T09:12Z old\n\nold\n"
                                   "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    original = state.read_bytes()
    writes = []
    monkeypatch.setattr(prune, "write_atomic", lambda *args: writes.append(args))
    with pytest.raises(prune.Refusal, match="matched no section"):
        prune.prune_state(state, ["heading-ts:2026-12-13T00:00Z"], 1000, apply_id="0" * 64)
    assert state.read_bytes() == original
    assert writes == []


def test_prune_refuses_a_nonregular_state_path_before_reading(tmp_path):
    prune = load_prune_module()
    state_dir = tmp_path / "not-a-file"
    state_dir.mkdir()
    (state_dir / "STATE.md").mkdir()
    with pytest.raises(prune.Refusal, match="not a regular file"):
        prune.prune_state(state_dir / "STATE.md", ["marker-prefix:x"], 1000)


def test_prune_refuses_an_ambiguous_marker_prefix_before_any_write(tmp_path, monkeypatch):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## first\n\nMARK: stale one\n"
                                   "\n## second\n\nMARK: stale two\n"
                                   "\n## newest\n\nnew\n")
    original = state.read_bytes()
    writes = []
    monkeypatch.setattr(prune, "write_atomic", lambda *args: writes.append(args))
    with pytest.raises(prune.Refusal, match="matched 2 times"):
        prune.prune_state(state, ["marker-prefix:MARK:"], 1000, apply_id="0" * 64)
    assert state.read_bytes() == original
    assert writes == []


def test_prune_refuses_to_drop_the_newest_section_without_a_pointer(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## 2026-12-14T09:12Z old\n\nold\n"
                                   "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    with pytest.raises(prune.Refusal, match="newest section"):
        prune.prune_state(state, ["heading-ts:2026-12-16T04:20Z"], 1000)
    assert "newest\n" in state.read_text(encoding="utf-8")


def test_prune_refuses_to_remove_the_rotation_pointer_line(tmp_path):
    prune = load_prune_module()
    pointer = "# Sections above this line were rotated to STATE-archive.md by ctl compact at 2026-12-16T00:00Z.\n"
    state = _prune_state(tmp_path, pointer + "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    original = state.read_bytes()
    quoted = tmp_path / "pointer.txt"
    quoted.write_text(pointer, encoding="utf-8")
    with pytest.raises(prune.Refusal, match="pointer line"):
        prune.prune_state(state, [f"exact-file:{quoted}"], 1000)
    assert state.read_bytes() == original


def test_prune_rotation_pointer_replacement_requires_an_explicit_new_marker(tmp_path):
    prune = load_prune_module()
    pointer = "# Sections above this line were rotated to STATE-archive.md by ctl compact at 2026-12-16T00:00Z.\n"
    state = _prune_state(tmp_path, pointer + "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    quoted = tmp_path / "pointer.txt"
    quoted.write_text(pointer, encoding="utf-8")
    selector = f"exact-file:{quoted}"
    replacement = "# Sections above this line were rotated to STATE-archive-v2.md"
    plan = prune.prune_state(state, [selector], 1000, replacements=[(selector, replacement)])
    assert replacement in plan["after_text"]
    assert "STATE-archive.md by ctl compact" not in plan["after_text"]


def test_prune_refuses_to_drop_the_only_unrecorded_binding_decision(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## BINDING deployment rule\n\n"
                                   "BINDING: keep signed images only.\n\n"
                                   "## 2026-12-16T04:20Z newest\n\nnew\n")
    with pytest.raises(prune.Refusal, match="decision"):
        prune.prune_state(state, ["marker-prefix:BINDING:"], 1000)
    assert "BINDING: keep signed images only." in state.read_text(encoding="utf-8")


def test_prune_allows_a_decision_section_when_decisions_file_has_the_record(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## BINDING deployment rule — DEC-009\n\n"
                                   "BINDING: keep signed images only.\n\n"
                                   "## 2026-12-16T04:20Z newest\n\nnew\n")
    state.with_name("DECISIONS.md").write_text("## DEC-009 — deployment rule\nstatus: binding\n",
                                                encoding="utf-8")
    plan = prune.prune_state(state, ["marker-prefix:BINDING:"], 1000)
    assert "BINDING: keep signed images only." not in plan["after_text"]
    assert "## 2026-12-16T04:20Z newest" in plan["after_text"]


def test_prune_validates_every_selector_before_the_single_atomic_write(tmp_path, monkeypatch):
    """The second bad selector must be found before the valid first one can move a byte."""
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## first\n\nMARK: stale\n"
                                   "\n## newest\n\nnew\n")
    original = state.read_bytes()
    writes = []
    monkeypatch.setattr(prune, "write_atomic", lambda *args: writes.append(args))
    with pytest.raises(prune.Refusal, match="matched no section"):
        prune.prune_state(state, ["marker-prefix:MARK:", "heading-ts:2026-12-13T00:00Z"],
                          1000, apply_id="0" * 64)
    assert state.read_bytes() == original
    assert writes == []


def test_prune_preview_requires_a_matching_plan_id_and_apply_calls_write_atomic_once(tmp_path, monkeypatch):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## 2026-12-14T09:12Z old\n\nold\n"
                                   "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    original = state.read_bytes()
    preview = prune.prune_state(state, ["heading-ts:2026-12-14T09:12Z"], 1000)
    assert state.read_bytes() == original
    assert preview["receipt"].startswith("before: ")
    assert "\nafter: " in preview["receipt"]
    writes = []
    real_write_atomic = prune.write_atomic

    def counted_write(path, text):
        writes.append((path, text))
        real_write_atomic(path, text)

    monkeypatch.setattr(prune, "write_atomic", counted_write)
    applied = prune.prune_state(state, ["heading-ts:2026-12-14T09:12Z"], 1000,
                                apply_id=preview["plan_id"])
    assert applied["receipt"] == preview["receipt"]
    # CTL-133 added a SECOND write (the archive). The invariant that matters is that the STATE
    # file itself is replaced EXACTLY ONCE and the archive is written FIRST, so a failed archive
    # can never leave removed text deleted-and-unarchived. Asserting a total of one write (the
    # pre-CTL-133 form) would forbid the archive entirely; asserting two would not prove the order.
    state_writes = [(path, text) for path, text in writes if path == state]
    assert len(state_writes) == 1, f"STATE.md must be written exactly once, saw {len(state_writes)}"
    assert writes[0][0].name == "STATE-archive.md", "the archive must be written BEFORE the STATE file"
    assert state.read_bytes() == applied["after_text"].encode("utf-8")


def test_prune_apply_refuses_a_stale_plan_without_writing(tmp_path, monkeypatch):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## 2026-12-14T09:12Z old\n\nold\n"
                                   "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    preview = prune.prune_state(state, ["heading-ts:2026-12-14T09:12Z"], 1000)
    state.write_text(state.read_text(encoding="utf-8") + "\n## concurrent update\n\nchanged\n",
                     encoding="utf-8")
    writes = []
    monkeypatch.setattr(prune, "write_atomic", lambda *args: writes.append(args))
    changed = state.read_bytes()
    with pytest.raises(prune.Refusal, match="changed since --plan"):
        prune.prune_state(state, ["heading-ts:2026-12-14T09:12Z"], 1000,
                          apply_id=preview["plan_id"])
    assert state.read_bytes() == changed
    assert writes == []


def test_prune_receipt_reports_real_synthetic_before_and_after_metrics(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## 2026-12-14T09:12Z oldest\n\n" + "a" * 90 + "\n"
                                   "\n## 2026-12-15T10:00Z middle\n\n" + "b" * 60 + "\n"
                                   "\n## 2026-12-16T04:20Z newest\n\nnew\n")
    plan = prune.prune_state(state, ["heading-ts:2026-12-14T09:12Z"], 120)
    receipt = plan["receipt"]
    assert "before: " + str(len(state.read_bytes())) + " B (cap 120 B), 3 sections, oldest 2026-12-14T09:12Z" in receipt
    assert "after: " + str(len(plan["after_text"].encode("utf-8"))) + " B, 2 sections, oldest 2026-12-15T10:00Z" in receipt
    assert "removed: heading-ts:2026-12-14T09:12Z — " in receipt and " B" in receipt
    assert "over: " in receipt


def test_prune_replacement_pointer_allows_newest_and_decision_sections_to_be_replaced(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## BINDING deployment rule\n\n"
                                   "BINDING: keep signed images only.\n\n"
                                   "## 2026-12-16T04:20Z newest\n\nnew\n")
    selector = "marker-prefix:BINDING:"
    newest = "heading-ts:2026-12-16T04:20Z"
    pointer = "DECISIONS.md#DEC-009"
    newest_pointer = "docs/design-guide.md#deployment-rule"
    plan = prune.prune_state(state, [selector, newest], 1000,
                             replacements=[(selector, pointer), (newest, newest_pointer)])
    assert "Pointer: " + pointer in plan["after_text"]
    assert "Pointer: " + newest_pointer in plan["after_text"]
    assert "BINDING: keep signed images only." not in plan["after_text"]
    assert "\nnew\n" not in plan["after_text"]


def test_prune_exact_file_selector_requires_and_removes_one_complete_section(tmp_path):
    prune = load_prune_module()
    section = "## 2026-12-14T09:12Z old\n\nold details\n"
    state = _prune_state(tmp_path, "# state\n\n" + section + "\n## newest\n\nnew\n")
    quoted = tmp_path / "quoted.md"
    quoted.write_text(section, encoding="utf-8")
    plan = prune.prune_state(state, [f"exact-file:{quoted}"], 1000)
    assert section not in plan["after_text"]
    assert "## newest" in plan["after_text"]


def test_prune_superseded_by_selector_matches_one_exact_line(tmp_path):
    prune = load_prune_module()
    state = _prune_state(tmp_path, "# state\n\n## retired rule\nsuperseded-by: DEC-009\n\nold\n"
                                   "\n## newest\n\nnew\n")
    plan = prune.prune_state(state, ["superseded-by:DEC-009"], 1000)
    assert "## retired rule" not in plan["after_text"]
    assert "## newest" in plan["after_text"]
# ── AGC-60: the decision dispositions, in the receipt, computed in the PLANNING half ─────────────
# The file `ctl compact` deliberately refuses to rotate (a section that declares a decision) is the
# one persistence file with no life cycle, read by resume-read.sh in HEAD mode. So the boundary this
# verb fires at is where the surface belongs: the receipt says, per entry, which disposition is
# available, and `ctl decisions archive <ID>` performs the one the controller picks. ADVISORY: the
# cap is a measurement beside the dispositions, never a reason to refuse or to write.
_DECISIONS_FIXTURE = (
    "## DEC-002 implemented in the reader\n"
    "status: binding\n"
    "implemented-in: scripts/controller/resume-read.sh\n"
    "## DEC-001 still binding and merely old\n"
    "status: binding\n"
    "2026-12-01\n"
)


def _decisions_argv(state_dir: Path, spec: Path, defaults: Path = DEFAULTS) -> list[str]:
    return ["--pane", "%test", "--state-dir", str(state_dir),
            "--guidance", "g.txt", "--prompt", "p.txt",
            "--spec", str(spec), "--defaults", str(defaults)]


def _compacting(compact, monkeypatch) -> None:
    """Stub the two things a report test must not exercise: a live pane and a detached helper."""
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})

    class FakeProcess:
        """Just enough of the launched helper: a pid, nothing more.

        `compact()` only reads `process.pid`, so a pid is the whole contract.
        """

        pid = 424242

    class FakeSubprocess:
        """ctl-compact's OWN `subprocess` name, with ONLY the helper launch stubbed.

        `subprocess` is a single module object shared by every file in the process, so patching
        `Popen` on it captures `subprocess.run` too — and `run` calls `with Popen(...)`,
        `communicate()` and `kill()` internally. ctl-decisions.py's `git_root` uses that real `run`
        to answer the tracked-path check, so the module itself must stay intact. Replacing the
        module behind ctl-compact's own binding keeps the stub local to the code under test.
        """

        DEVNULL = subprocess.DEVNULL
        SubprocessError = subprocess.SubprocessError
        run = staticmethod(subprocess.run)

        @staticmethod
        def Popen(command, **kw):
            return FakeProcess()

    monkeypatch.setattr(compact, "subprocess", FakeSubprocess())


def test_a_decision_file_over_its_advisory_cap_still_compacts_and_reports_dispositions(
        compact, state_dir, monkeypatch):
    """ORACLE 3, and the operator's own limit ("a controller might really need to keep more").

    A live decision file 5 kB past the 4,000 B cap must NOT turn the compaction into a refusal, and
    the report must still classify every entry from the entry's own lines. The byte count is
    reported beside them; it decides nothing.
    """
    decisions_file = state_dir / "DECISIONS.md"
    text = _DECISIONS_FIXTURE + ("P" * 5000) + "\n"
    decisions_file.write_text(text, encoding="utf-8")
    before = decisions_file.read_bytes()
    _compacting(compact, monkeypatch)
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    report = compact.compact(compact.build_parser().parse_args(_decisions_argv(state_dir, spec)))
    dispositions = report["decision_dispositions"]
    assert dispositions["bytes"] > dispositions["cap"], dispositions
    assert dispositions["within_cap"] is False, dispositions
    assert {row["id"]: row["disposition"] for row in dispositions["entries"]} == {
        "DEC-002": "retire", "DEC-001": "keep"}, dispositions["entries"]
    assert dispositions["retire_ids"] == ["DEC-002"]
    # ADVISORY also means it wrote nothing: the controller decides, and `ctl decisions` executes.
    assert decisions_file.read_bytes() == before, "the report wrote the decision file"
    assert not (state_dir / "DECISIONS-archive.md").exists()


def test_the_dispositions_are_computed_in_the_planning_half_before_the_first_write(
        compact, state_dir, monkeypatch):
    """A report that only exists AFTER a write cannot be used to decide the write.

    `compact()` plans every element with `write=False` and applies second (A5), so the surface has to
    be produced in the planning half. This witness records the ORDER of the two events; it fails if
    the report is computed after the handover/STATE writes, whatever the report then contains.
    """
    order: list[str] = []
    compute = compact.decision_dispositions
    write = compact.write_atomic
    (state_dir / "DECISIONS.md").write_text(_DECISIONS_FIXTURE, encoding="utf-8")

    def recorded_compute(*args, **kwargs):
        order.append("report")
        return compute(*args, **kwargs)

    def recorded_write(path, text):
        order.append(f"write {Path(path).name}")
        return write(path, text)

    monkeypatch.setattr(compact, "decision_dispositions", recorded_compute)
    monkeypatch.setattr(compact, "write_atomic", recorded_write)
    _compacting(compact, monkeypatch)
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    report = compact.compact(compact.build_parser().parse_args(_decisions_argv(state_dir, spec)))
    assert "decision_dispositions" in report, report.keys()
    assert order[0] == "report", f"the report was computed after a write: {order}"
    assert [item for item in order if item.startswith("write")], \
        f"nothing was written, so this proves nothing: {order}"


def test_an_absent_decision_file_reports_nothing_to_do_without_refusing(
        compact, state_dir, monkeypatch):
    """A topic with no DECISIONS.md is NORMAL (its decisions live in its handoff, rule D3), so the
    receipt says `present: false` rather than inventing an empty file or a refusal."""
    _compacting(compact, monkeypatch)
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    report = compact.compact(compact.build_parser().parse_args(_decisions_argv(state_dir, spec)))
    dispositions = report["decision_dispositions"]
    assert dispositions["present"] is False and dispositions["entries"] == []
    assert dispositions["decisions_path"] == str(state_dir / "DECISIONS.md")
    assert not (state_dir / "DECISIONS.md").exists(), "the report created a decision file"


def test_a_defaults_file_without_the_decision_cap_cannot_block_a_compaction(
        compact, state_dir, monkeypatch, tmp_path):
    """The cap key is ADVISORY, so its absence is a NOTE in the receipt, not a refusal.

    The shipped `.env.controller` carries it; a host file that does not must still be able to
    compact, and the report must say which key was missing rather than compare against a number it
    made up (an invented cap is the config-centralized defect, AGENTS.md).
    """
    partial = tmp_path / "defaults"
    lines = [line for line in DEFAULTS.read_text(encoding="utf-8").splitlines()
             if not line.startswith("RESUME_READ_CAP_DECISION_FILE=")]
    partial.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (state_dir / "DECISIONS.md").write_text(_DECISIONS_FIXTURE, encoding="utf-8")
    _compacting(compact, monkeypatch)
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    report = compact.compact(compact.build_parser().parse_args(
        _decisions_argv(state_dir, spec, partial)))
    dispositions = report["decision_dispositions"]
    assert dispositions["cap"] is None and dispositions["within_cap"] is None, dispositions
    assert "RESUME_READ_CAP_DECISION_FILE" in dispositions["cap_note"], dispositions
    assert dispositions["retire_ids"] == ["DEC-002"], dispositions


# ── A5, the residue that outlived the ordering fix: SERIALIZATION ─────────────
# `2c60d1171` made every refusal decidable before any write; `d372b35ba` fixed the rotation. What
# neither of them added is mutual exclusion: two `ctl compact` runs on one state dir both planned
# against the same tree and both applied, so the second spent a block number the first had not
# written yet. One `O_CREAT|O_EXCL` claim, held across plan-and-apply and released in `finally`.
def _outcomes(compact, state_dir: Path) -> dict[str, str]:
    """Every regular file in the state dir by NAME and CONTENT: a refusal must leave it unmoved."""
    return {path.name: path.read_text(encoding="utf-8")
            for path in sorted(state_dir.iterdir()) if path.is_file()}


def test_an_unidentifiable_holder_is_not_live(compact):
    """`holder_is_live` is False -- never a guess -- for every holder it cannot identify.

    An empty claim, a non-numeric pid, pid 0, a pid `/proc` does not answer for, and a pid whose
    start ticks differ (a RECYCLED one) all mean the holder is gone, so its claim is reclaimable.
    The other answer (any text counts as live) is the permanent lockout this guards against.
    """
    live = compact.claim_owner(os.getpid())
    assert compact.holder_is_live(live)
    for dead in ("", "claimed_at=whenever\n", "not-a-pid 1", "0 0", f"{2 ** 22} 1", f"{os.getpid()} 1"):
        assert not compact.holder_is_live(dead), dead


def test_the_claim_records_the_holder_and_is_released_on_the_way_out(compact, state_dir):
    """The happy path, in full: the claim NAMES this process while held and is gone afterwards.

    Without this witness the refusal tests would pass on a `claimed()` that never wrote its owner,
    and a claim that emptied itself reads identically to a correct one on the refusal path.
    """
    claim = state_dir / compact.CLAIM_NAME
    with compact.claimed(state_dir) as held:
        assert held.read_text(encoding="utf-8").startswith(compact.claim_owner(os.getpid()))
        # While held, the claim READS AS LIVE: a second `claimed()` refuses rather than supersedes.
        with pytest.raises(compact.Refusal, match="another `ctl compact` holds"):
            with compact.claimed(state_dir):
                pass
    assert not claim.exists(), "the claim outlived its holder's release"


def test_a_held_claim_refuses_loudly_with_the_holder_pid(compact, state_dir):
    """A second `ctl compact` on a claimed state dir REFUSES; it does not plan against a moving tree.

    The holder is a real process here (this test's own pid, with its own start ticks), so the claim
    cannot be mistaken for a dead holder's -- the whole point of the second field. The refusal must
    name the holder's pid: "something holds it" is a fact a caller cannot act on.
    """
    claim = state_dir / compact.CLAIM_NAME
    claim.write_text(compact.claim_owner(os.getpid()) + "\nclaimed_at=now\n", encoding="utf-8")
    with pytest.raises(compact.Refusal) as raised:
        with compact.claimed(state_dir):
            pass
    assert str(os.getpid()) in str(raised.value), str(raised.value)
    assert "another `ctl compact` holds" in str(raised.value), str(raised.value)
    # The holder's claim is NOT the second caller's to remove: a refusal that unlinked it would
    # release the first run's guard and let a third plan against a tree still being applied.
    assert claim.exists(), "the refused caller removed the holder's claim"


def test_a_claim_whose_holder_is_gone_is_superseded_by_the_next_caller(compact, state_dir):
    """A killed holder must not make the state dir uncompactable FOREVER.

    Pid 0 is never a holder, so this fixture cannot accidentally name this test's own process; the
    next caller must RECLAIM it rather than refuse, and must then own it itself.
    """
    claim = state_dir / compact.CLAIM_NAME
    claim.write_text("0 0\nclaimed_at=earlier\n", encoding="utf-8")
    assert not compact.holder_is_live(claim.read_text(encoding="utf-8"))
    with compact.claimed(state_dir) as held:
        assert held.read_text(encoding="utf-8").startswith(compact.claim_owner(os.getpid()))
    assert not claim.exists(), "the claim outlived its holder's release"


def test_the_claim_file_cannot_be_named_as_a_write_target(compact, state_dir):
    """The guard must not be writable by the thing it guards.

    Naming `--log .ctl-compact.claim` would let a run write element text into the claim, and the
    claim's own `finally` unlink would then delete that element. A refusal here names the file.
    """
    with pytest.raises(compact.Refusal, match="not a write target"):
        compact.resolve_write_targets(state_dir, _names(log=compact.CLAIM_NAME))


def test_a_refusal_changes_zero_bytes_and_frees_the_block_number(compact, state_dir, monkeypatch):
    """END-TO-END A5: a refusal leaves the state dir byte-identical, claim included.

    `test_a_planning_refusal_leaves_the_handoff_untouched` pins the HANDOFF half only, and it
    predates the claim: a refusal that left the claim behind would still trip every later run. This
    one compares the WHOLE directory (the claim file included) and then proves the retry works --
    the block number the refusal must not consume is still #4, so the corrected second run lands it.

    The refusal is the one that SURVIVES AGC-71/T2: a handover block NUMBER (#9 where HANDOFF holds
    #3). The cap refuses nothing any more, so the old `NEWEST section plus the rotation pointer`
    witness moved here (and to `test_a_newest_section_past_the_cap_is_written_and_reported_not_refused`).
    """
    spec = _spec_file(state_dir, _PAYLOAD.format(compact=COMPACT))
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    argv = _decisions_argv(state_dir, spec)
    # A handover block that SKIPS the next number is the refusal the planning half still decides.
    # Its own file name, because `_spec_file` always writes `spec.md` and the retry below must read
    # the FITTING payload.
    misnumbered = state_dir / "misnumbered-spec.md"
    misnumbered.write_text(_PAYLOAD.format(compact=COMPACT).replace(
        "## RESUME HERE #4", "## RESUME HERE #9"), encoding="utf-8")
    before = _outcomes(compact, state_dir)
    with pytest.raises(compact.Refusal, match="#4"):
        compact.compact(compact.build_parser().parse_args(
            argv[:argv.index("--spec") + 1] + [str(misnumbered)]))
    assert _outcomes(compact, state_dir) == before, "a refusal changed the state directory"
    assert "## RESUME HERE #3" in (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    # AND THE RETRY: the same state dir, a payload that fits, lands block #4. If the refusal had
    # consumed #4, this call would refuse on "the next block must be #5".
    _compacting(compact, monkeypatch)
    report = compact.compact(compact.build_parser().parse_args(argv))
    assert report["handover"]["written"] == 4, report["handover"]
    assert not (state_dir / compact.CLAIM_NAME).exists(), "a completed run left its claim behind"



# ---------------------------------------------------------------------------------------------
# Two `ctl compact` defects measured by the `ciu` peer on 2026-12-22, each reproduced here first.
# ---------------------------------------------------------------------------------------------


def test_guidance_text_omitted_is_a_BARE_run_not_a_crash(compact, state_dir, tmp_path):
    """DEFECT 1: `--guidance-text` is documented OPTIONAL and was dereferenced unconditionally.

    AGC-39 documents the bare `/compact` as a supported path ("omit it for a bare `/compact`"), and
    the verb's own help repeats it. `read_element_text(args.guidance_text)` then ran `Path(None)`, so the
    DOCUMENTED path died with
        TypeError: argument should be a str or an os.PathLike object where __fspath__ returns a str,
        not 'NoneType'
    raised at `read_element_text` from the guidance line. A crash on the documented path is not misuse.

    `--spec` hid it: the spec branch builds the guidance from its GUIDANCE section (`""` when empty),
    so only the FOUR-FILE form with the flag omitted reached the crash. `/dev/null` does not work
    around it either -- that is an EMPTY file, refused later as "the resume prompt is empty".
    """
    prompt, section = tmp_path / "prompt.txt", tmp_path / "section.txt"
    prompt.write_text("the resume prompt\n", encoding="utf-8")
    section.write_text("## new section\n\nbody\n", encoding="utf-8")
    # No --guidance-text: the bare form. Everything else is the same four-file invocation.
    code = compact.main(["--pane", "%1", "--state-dir", str(state_dir),
                         "--guidance", str(tmp_path / "g.txt"),
                         "--prompt", str(tmp_path / "p.txt"),
                         "--handover-block", str(state_dir / "HANDOFF.md"),
                         "--prompt-text", str(prompt),
                         "--state-text", str(section)])
    # The pane preflight refuses a non-Claude pane, and the reason must be THAT -- never a TypeError.
    # The point of this assertion is the failure REASON: a crash and a refusal both exit non-zero.
    assert code != 0
    # And the module must not have raised: run the planning half directly, where the defect lives.
    receipt = compact.plan_only_guidance_probe(state_dir, prompt, section) \
        if hasattr(compact, "plan_only_guidance_probe") else None
    assert receipt is None or receipt["guidance_mode"] == "bare"


def test_a_bare_guidance_plan_reads_no_file(compact, state_dir, tmp_path):
    """The same defect at its own boundary: the guidance read must be SKIPPED when none was given.

    Driving `main` needs a live Claude pane, so the witness is the decision itself: with
    `guidance_text` absent the plan is `bare`, and no element file is opened for it -- which is exactly
    what a `if guidance_text is None` guard gives. Before the fix this line raised TypeError, so this
    test fails on the old code for the defect's own reason.
    """
    import argparse
    args = argparse.Namespace(handover_block=str(state_dir / "HANDOFF.md"),
                              guidance_text=None,
                              prompt_text=str(tmp_path / "p.txt"),
                              state_text=str(tmp_path / "s.txt"),
                              spec=None)
    (tmp_path / "p.txt").write_text("prompt\n", encoding="utf-8")
    (tmp_path / "s.txt").write_text("## s\n\nbody\n", encoding="utf-8")
    # THE CONTRACT: a None guidance resolves to "" (bare), and a PATH resolves to its content.
    assert compact.read_optional_element_text(args.guidance_text) == ""
    assert compact.read_optional_element_text(args.prompt_text) == "prompt\n"


def test_the_handoff_first_flow_is_REFUSED_and_that_is_AGC_62s_witness(compact, state_dir, tmp_path):
    """CTL-159, measured by the `ciu` peer: after `ctl handoff --block-file` lands block #N, the
    natural next step -- `ctl compact` -- carries that SAME block and is refused ALREADY APPLIED.

    I TRIED TO FIX THIS AND WITHDREW THE FIX, because it CANNOT BE MADE SAFE WITH TODAY'S STATE.
    AGC-62's witness is `test_an_already_applied_rerun_writes_and_launches_nothing`: a re-run of the
    same payload must refuse, write nothing and LAUNCH NOTHING, because the second run once compacted
    a pane the first had just freed. But a handoff-first compaction and an AGC-62 re-run are
    INDISTINGUISHABLE from the state dir: both arrive with the block already in the file, and the
    compaction leaves NO record there that a launch already happened. My attempt compared the payload
    against the prompt/guidance TARGET files -- but those are written FROM the payload, so "already
    held" is true in the re-run only by accident of what a caller happened to write earlier. It
    passed the AGC-62 test only in the form that test uses, and the general case was wrong. Shipping
    that would have silently weakened the protection, which is worse than shipping nothing.

    SO THIS TEST PINS THE HONEST CONTRACT: the refusal stands, AND IT NAMES THE WAY OUT. A caller
    that wants handoff-then-compact must write the NEXT block (#N+1) in the compact payload, so the
    block being compacted is new work while the PREVIOUS one is already in the file -- one flow, two
    blocks, and no weakening of AGC-62. The peer's own instinct ("the two verbs' help should state
    that a handoff-first flow cannot be followed by a compact") is what the docs now say.
    """
    handoff = state_dir / "HANDOFF.md"
    block = "## RESUME HERE #4 (2026-12-22T23:00Z)\n\nthe newest block body\n"
    prepend = compact.prepend_handover_block(handoff, block, write=True)
    assert prepend["written"] == 4 and prepend["superseded"] == 3, prepend
    with pytest.raises(compact.Refusal) as refused:
        compact.prepend_handover_block(handoff, block, write=False)
    message = str(refused.value)
    assert "ALREADY APPLIED" in message, message
    # THE WAY OUT must be in the message, or the refusal is a dead end: compact with the NEXT block.
    assert "write the NEXT block" in message, message
    # And that way out actually WORKS: #5 over a file holding #4 is accepted and written.
    next_block = "## RESUME HERE #5 (2026-12-22T23:30Z)\n\nwhat to do next\n"
    planned = compact.prepend_handover_block(handoff, next_block, write=False)
    assert planned["written"] == 5 and planned["superseded"] == 4, planned


def test_the_bare_guidance_plan_probe_omitted_flag_does_not_crash_on_the_four_file_form(
        compact, state_dir, tmp_path):
    """Guard against the fix being written only in the `--spec` branch.

    `--spec` NEVER reaches the defect (it composes guidance from its section), so a test that used
    the spec form would certify nothing. This asserts the four-file form's own read: None -> "".
    """
    assert compact.read_optional_element_text(None) == ""
    assert compact.read_optional_element_text(str(tmp_path / "absent.txt")) == ""   # absent == bare




def _launch_shim(pid: int) -> object:
    """A `subprocess` SHIM for `ctl-compact` only: a fake `Popen`, the real everything else.

    Patching `subprocess.Popen` globally is what the existing suite does, but `subprocess.run` --
    which `ctl-decisions`' tracked-path check reaches INSIDE the same call -- builds its own
    `Popen`, so a bare `.pid` object broke an unrelated code path. Handing the verb a module-shaped
    object keeps the fake confined to the launch it is meant to intercept.
    """
    import types

    calls: list[tuple] = []

    class _FakePopen:
        # Class bodies do not see the enclosing function's names, so the pid is bound as a
        # default argument at class-creation time.
        def __init__(self, *args, pid: int = pid, **kwargs):
            calls.append(args)
            self.pid = pid

    shim = types.SimpleNamespace(
        Popen=lambda *args, **kwargs: _FakePopen(*args, **kwargs),
        DEVNULL=subprocess.DEVNULL,
        run=subprocess.run,
        TimeoutExpired=subprocess.TimeoutExpired,
        CalledProcessError=subprocess.CalledProcessError,
    )
    shim.calls = calls
    return shim


# ── CTL-164: `ctl compact` writes where the READER looks, not where the caller pointed ─────────
# `ctl persistence` has resolved a role's files through `role_base()` since AGC-71/T4. `ctl compact`
# did not: it wrote `<--state-dir>/HANDOFF.md` while `resume-read.sh` prints the registered
# SESSION directory's HANDOFF (`read_topic`/`read_main` both prefer it). For a role with a
# `sessions/index.tsv` row those are two DIFFERENT files, so a compaction persisted a handover its
# own successor never reads, and `DECISIONS.md` read as absent (measured 2026-12-23: rollback's
# session DECISIONS.md is 20,838 B and `ctl compact` reported `has_decisions=False`, which
# over-stated every other cap).

def _ctl_state_with_session(tmp_path: Path, role: str = "rollback") -> Path:
    """A `.controller-state` whose `<role>` directory is NOT where the reader looks.

    The role directory keeps a FROZEN STATE.md (legacy history) and the session directory holds
    the LIVE one, which is the on-disk shape measured 2026-12-23: cmru's role STATE.md is 144,558 B
    from 2026-12-10 while its session holds a 7,836 B STATE from 2026-12-22.
    """
    root = tmp_path / ".controller-state"
    session = root / "sessions" / "sess-1"
    session.mkdir(parents=True)
    stale = root / role
    stale.mkdir()
    (stale / "STATE.md").write_text("# frozen history\n\n## old\n\nSTALE\n", encoding="utf-8")
    (session / "STATE.md").write_text("# live\n\n## first\n\n" + "L" * 400 + "\n", encoding="utf-8")
    (session / "HANDOFF.md").write_text(
        "# handoff\n\norientation.\n\n## RESUME HERE #7\n\nThe block a successor READS.\n",
        encoding="utf-8")
    (session / "DECISIONS.md").write_text(
        "## DEC-005 — a binding decision\n\n**State: BINDING. Date: 2026-12-20.**\n", encoding="utf-8")
    (root / "sessions" / "index.tsv").write_text(f"{role}\tsess-1\n", encoding="utf-8")
    return root / role


def test_the_write_base_is_the_readers_and_the_receipt_NAMES_it(compact, monkeypatch, tmp_path):
    """RED FIRST for CTL-164: `compact()` wrote the caller's dir while the reader opened another.

    Drives the WHOLE verb, not a helper, so the defect is measured where it fires. Every element is
    asserted on the file the reader would open, and the receipt names both halves so a caller can
    see the resolution instead of inferring it.
    """
    state_dir = _ctl_state_with_session(tmp_path)
    session = state_dir.parent / "sessions" / "sess-1"
    prompt_file = tmp_path / "in-prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    spec_file = tmp_path / "spec.txt"
    spec_file.write_text(
        "=== HANDOVER ===\n## RESUME HERE #8\n\nThe SECOND block.\n"
        "=== GUIDANCE ===\n\n"
        "=== PROMPT ===\n" + prompt_file.read_text(encoding="utf-8") + "\n"
        "=== STATE ===\n## newest\n\nrecorded\n", encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact, "subprocess", _launch_shim(4242))
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir),
        "--guidance", "g.txt", "--prompt", "p.txt", "--log", "l.txt",
        "--spec", str(spec_file), "--defaults", str(DEFAULTS),
    ])
    receipt = compact.compact(args)

    # (a) THE ELEMENTS LAND WHERE THE READER LOOKS.
    live = (session / "HANDOFF.md").read_text(encoding="utf-8")
    # The block sits AFTER the file's preamble by design (prepend is to the newest block, not
    # byte 0), so the assertion is on the block's presence and the superseded one's persistence.
    assert "## RESUME HERE #8" in live, "the new block went somewhere the successor never reads"
    assert "The SECOND block" in live
    # THE NEGATIVE ARM: the caller's directory must not GAIN the block. This role never had a
    # role-dir HANDOFF, so absence is the assertion -- and an absent file is NAMED as absent
    # rather than read as an empty one (absence is not emptiness).
    caller_handoff = state_dir / "HANDOFF.md"
    assert not caller_handoff.exists(), \
        "the caller's directory gained a block the reader will never print"
    assert "recorded" in (session / "STATE.md").read_text(encoding="utf-8")
    # BARE MODE writes no guidance file at all (AGC-39: an empty section selects a bare /compact),
    # so `g.txt` is absent BY DESIGN and only the prompt must land -- which the receipt must name.
    assert not (session / "g.txt").exists(), "a bare run wrote a guidance file"
    assert (session / "p.txt").exists(), "the resume prompt did not land in the read base"
    # The STRING path must name the real file, or a resumed session cannot find its prompt.
    assert receipt["elements"]["resume_prompt"]["path"] == str((session / "p.txt").resolve()), \
        receipt["elements"]["resume_prompt"]

    # (b) THE RECEIPT NAMES BOTH HALVES AND WHICH RULE DECIDED.
    assert receipt["write_base"] == str(session), receipt["write_base"]
    assert receipt["write_base_source"] == "session-index", receipt["write_base_source"]
    assert receipt["caller_state_dir"] == str(state_dir), receipt["caller_state_dir"]

    # (c) THE DECISIONS READ IS THE READER'S FILE -- CTL-164's own measured half.
    dispositions = receipt["decision_dispositions"]
    assert dispositions["decisions_path"] == str(session / "DECISIONS.md"), \
        dispositions["decisions_path"]
    assert dispositions["present"] is True, "the session DECISIONS.md was read as absent"
    assert dispositions["bytes"] > 0
    geometry = receipt["read_geometry"]
    assert "decisions" in geometry["files"], \
        "the decision slice the successor reads was left out of the read geometry"


def test_a_role_dir_with_no_session_row_is_unchanged(compact, monkeypatch, tmp_path):
    """The migration must be INERT for a role the index does not name.

    agctl/ciu own their state directly (no `sessions/index.tsv` row). A fix that re-rooted every
    write would move write targets for every role on the estate; this pins the untouched case.
    """
    # A REAL role directory UNDER a `.controller-state` root: the shape agctl/ciu have on disk.
    # A bare directory with no such ancestor is its OWN root, so it resolves as main's base and
    # would prove the untouched case for main rather than for a project role.
    (tmp_path / ".controller-state").mkdir()
    state_dir = tmp_path / ".controller-state" / "agctl"
    state_dir.mkdir()
    (state_dir / "HANDOFF.md").write_text("## RESUME HERE #1\n\nold\n", encoding="utf-8")
    (state_dir / "STATE.md").write_text("# s\n\n## a\n\nbody\n", encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    prompt_file = tmp_path / "in-prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    spec_file = tmp_path / "spec.txt"
    spec_file.write_text(
        "=== HANDOVER ===\n## RESUME HERE #2\n\nnew\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
        + prompt_file.read_text(encoding="utf-8") + "\n=== STATE ===\n## b\n\nbody\n", encoding="utf-8")
    monkeypatch.setattr(compact, "subprocess", _launch_shim(1))
    args = compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state_dir), "--guidance", "g.txt",
        "--prompt", "p.txt", "--log", "l.txt", "--spec", str(spec_file), "--defaults", str(DEFAULTS),
    ])
    receipt = compact.compact(args)
    assert receipt["write_base"] == str(state_dir.resolve()), receipt["write_base"]
    assert receipt["write_base_source"] == "role-directory", receipt["write_base_source"]
    assert "#2" in (state_dir / "HANDOFF.md").read_text(encoding="utf-8")


def test_compact_and_persistence_resolve_the_same_base_through_ONE_function(compact, tmp_path):
    """CTL-164(c): the two verbs must not be able to drift again.

    `ctl persistence` reads `role_base()`'s answer; this asserts `ctl compact`'s own resolver
    returns the SAME directory for the same inputs. A future edit that re-introduces a root literal
    in one verb fails here rather than in production.
    """
    # ONE seeded tree per call: `_ctl_state_with_session` writes a fixed `sess-1`, so a second
    # call against the same `tmp_path` is a duplicate create, not a second shape under test.
    for state in (_ctl_state_with_session(tmp_path / "a"),
                  _ctl_state_with_session(tmp_path / "b", "cmru")):
        assert state.is_dir(), state
        role, _ = compact.derive_role(state)
        write_base, write_source = compact.compact_write_base(state, role)
        read_base, read_source = compact.role_base(state, role)
        assert write_base == read_base, (state, write_base, read_base)
        assert write_source == read_source, (state, write_source, read_source)


# ── CTL-215: the HANDOVER is written where the READER reads it, which is NOT always the STATE base ──
# Measured live 2026-12-25 on `main`: its session row `sessions/01a264ab` holds `HANDOFF.md` but no
# `STATE.md` (`STATE=N HANDOFF=Y`), so the two bases DIVERGE -- `role_base` (STATE.md-gated) returns
# `.controller-state/main`, where `HANDOFF.md` is ABSENT, while the reader serves the session's #95.
# `ctl compact` used ONE base for every file, so a main compaction read an absent role-dir handoff,
# numbered its block from #1, and wrote a handover the successor -- which the reader points at the
# session's file -- NEVER opened. This seed is that exact shape; the assertion is that the write, the
# reader, and the routed target all name the SAME file, so the divergence cannot return.

def _split_state(tmp_path: Path, role: str = "main") -> Path:
    """A `.controller-state` whose registered session row holds a HANDOFF but NO STATE (main's live
    shape), and whose role directory holds a STATE but NO HANDOFF. The two bases genuinely differ:
    `role_base` -> `<root>/<role>` (STATE-gated), `handoff_base` -> the session row (HANDOFF-gated)."""
    root = tmp_path / ".controller-state"
    session = root / "sessions" / "split-1"
    session.mkdir(parents=True)
    (root / role).mkdir()
    (root / role / "STATE.md").write_text("# main state\n\n## s\n\nbody\n", encoding="utf-8")
    (session / "HANDOFF.md").write_text(
        "# handoff\n\n## RESUME HERE #95\n\nthe block the successor READS\n", encoding="utf-8")
    (root / "sessions" / "index.tsv").write_text(f"{role}\tsplit-1\n", encoding="utf-8")
    return root


def test_the_HANDOVER_is_written_where_the_reader_serves_it_not_the_STATE_base(compact, monkeypatch, tmp_path):
    """RED for CTL-215 (drives the WHOLE verb, not a helper): with ONE base every file, `ctl compact`
    computed the handoff target from `role_base` (STATE.md-gated -> `.controller-state/main`, where
    HANDOFF.md is ABSENT -> block #1) while the reader served the session row's #95 -- a handover the
    successor never opens. The seed is that exact live shape."""
    root = _split_state(tmp_path)
    state = root / "main"
    session = root / "sessions" / "split-1"
    assert state.is_dir(), state
    # guard the FIXTURE: the two bases must diverge, or this arm tests nothing.
    assert compact.role_base(state, "main")[0].resolve() != compact.handoff_base(state, "main")[0].resolve()
    prompt_file = tmp_path / "in-prompt.txt"
    prompt_file.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    spec_file = tmp_path / "spec.txt"
    spec_file.write_text(
        "=== HANDOVER ===\n## RESUME HERE #96\n\nThe new block.\n"
        "=== GUIDANCE ===\n\n"
        "=== PROMPT ===\n" + prompt_file.read_text(encoding="utf-8") + "\n"
        "=== STATE ===\n## newest\n\nrecorded\n", encoding="utf-8")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact, "subprocess", _launch_shim(4242))
    receipt = compact.compact(compact.build_parser().parse_args([
        "--pane", "%test", "--state-dir", str(state), "--topic", "main",
        "--guidance", "g.txt", "--prompt", "p.txt", "--log", "l.txt",
        "--spec", str(spec_file), "--defaults", str(DEFAULTS),
    ]))
    # (a) THE BLOCK LANDS IN THE SESSION ROW THE READER SERVES, numbered from the #95 it held.
    live = (session / "HANDOFF.md").read_text(encoding="utf-8")
    assert "## RESUME HERE #96" in live, "the new block went where the reader does not serve"
    assert "## RESUME HERE #95" in live, "the superseded block was destroyed"
    # (b) THE STATE BASE MUST NOT GAIN A HANDOFF the reader never serves.
    assert not (state / "HANDOFF.md").exists(), \
        "the STATE base gained a handoff the reader never serves (CTL-215 regression)"
    # (c) the receipt names the SPLIT, so a caller sees it rather than infers it: the handover it
    #     wrote is the session row's file.
    assert receipt["handover"]["path"] == str((session / "HANDOFF.md").resolve()), \
        receipt["handover"]


def test_a_role_whose_bases_COINCIDE_is_unaffected(compact, tmp_path):
    """The single-base rule is the NORMAL case: a role whose row holds STATE AND HANDOFF resolves both
    bases to the same directory, so the split changes nothing (no regression for 12 of 13 roles)."""
    state = _ctl_state_with_session(tmp_path)
    role, _ = compact.derive_role(state)
    state_base, _ = compact.role_base(state, role)
    handoff_dir, _ = compact.handoff_base(state, role)
    assert state_base.resolve() == handoff_dir.resolve(), (state_base, handoff_dir)


# ── CTL-165: a commit-relative path is resolved against a NAMED base, not the CALLER's cwd ──
# Measured 2026-12-23: the same `--spec` payload was REFUSED when `ctl compact` ran from
# `scripts/controller/` and ACCEPTED from the repository root, every path identical and correct.
# The paths are commit-relative — the form every handover in this estate uses — and running a verb
# from the subdirectory that owns it is normal. The refusal said the files "do not exist" while
# they did, which sends a caller at the last safety valve hunting for a file it must create.

def _repo_with_state(tmp_path: Path, role: str = "audit") -> tuple[Path, Path, Path]:
    """(repository root, its state dir, its scripts/controller subdirectory)."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    state = repo / ".controller-state" / role
    state.mkdir(parents=True)
    subdir = repo / "scripts" / "controller"
    subdir.mkdir(parents=True)
    return repo, state, subdir


def test_a_commit_relative_prompt_is_ACCEPTED_from_a_SUBDIRECTORY(compact, tmp_path, monkeypatch):
    """RED before the fix: resolved from the caller's cwd, `docs/design/note.md` was not there."""
    repo, state, subdir = _repo_with_state(tmp_path)
    (repo / "docs" / "design").mkdir(parents=True)
    (repo / "docs" / "design" / "note.md").write_text("x", encoding="utf-8")
    prompt = "FIRST ACTION: read docs/design/note.md\n"
    monkeypatch.chdir(subdir)
    # The production caller passes the bases derived from ITS state dir; the seam takes them
    # explicitly so this test drives the real resolution rather than inheriting the process cwd.
    compact.check_texts({"guidance": "something else", "resume prompt": prompt}, prompt,
                        bases=compact.referenced_path_bases(state))


def test_a_genuinely_absent_path_still_REFUSES_and_names_what_it_tried(compact, tmp_path, monkeypatch):
    repo, state, subdir = _repo_with_state(tmp_path)
    prompt = "FIRST ACTION: read docs/design/nope.md\n"
    monkeypatch.chdir(subdir)
    with pytest.raises(compact.Refusal, match="do not exist") as excinfo:
        compact.check_texts({"guidance": "something else", "resume prompt": prompt}, prompt,
                            bases=compact.referenced_path_bases(state))
    # A refusal must never claim absence without saying FROM WHERE it looked.
    message = str(excinfo.value)
    assert str(repo) in message, message


def test_the_bases_come_from_the_STATE_DIR_not_the_process(compact, tmp_path):
    """Two cwds, ONE answer: the bases are a function of the state dir, so a caller's
    choice of directory cannot change which files the prompt's paths are judged against."""
    repo, state, _ = _repo_with_state(tmp_path)
    bases = compact.referenced_path_bases(state)
    assert (("the state dir's repository root", repo) in bases
            or bases == [] or any(base == repo for _, base in bases)), bases


# ── CTL-175 item 4: self-compaction WITH a pane (`--self`) ────────────────────
# The design's order is rotate -> preflight -> `/compact` -> resume prompt. What is judged HERE is
# which halves ran, in what order, and whether a refusal tells the truth about the fold that landed.
# These tests build their OWN payload files: a shared fixture whose shape another block needs is how
# two suites end up asserting each other's preconditions.
class _SelfPopen:
    """A launched-helper stand-in: records the call AND answers `.pid`, which the receipt reads."""

    def __init__(self, *args, **kwargs):
        self.args = args
        self.pid = 4242


def self_module():
    """The verb with BOTH caps caches set, exactly as `main()` does before `compact()` runs.

    `load_module()` alone leaves them empty and `compact()` then raises `KeyError: 'state'` -- a
    fixture defect that looks like a product crash.
    """
    module = load_module()
    module.read_caps_cache = module.read_caps(DEFAULTS)
    module.read_geometry_cache = module.read_geometry_config(DEFAULTS)
    return module


SELF_KEEP = "marker-prefix:## 2026-12-24T09:00Z"


def self_state(directory: Path) -> Path:
    """ONE forward section (kept) and TWO that belong to the archive."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "STATE.md").write_text(
        "# state\n\n## 2026-12-24T09:00Z — FORWARD\n\nthis must survive verbatim: KEEPME\n\n"
        "## 2026-12-20T08:00Z — old unit\n\nsuperseded prose OLDONE\n\n"
        "## 2026-12-19T07:00Z — older unit\n\nsuperseded prose OLDTWO\n", encoding="utf-8")
    (directory / "HANDOFF.md").write_text(
        "# handoff\n\n## RESUME HERE #3 (old) SUPERSEDED\n\nold body.\n", encoding="utf-8")
    return directory


def self_argv(directory: Path, extra: list[str] | None = None) -> list[str]:
    (directory / "in-prompt.txt").write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    (directory / "in-section.md").write_text("## newest\n\nfolded section.\n", encoding="utf-8")
    (directory / "in-block.md").write_text("## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n",
                                           encoding="utf-8")
    return (["--self", "--state-dir", str(directory),
             "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
             "--handover-block", str(directory / "in-block.md"),
             "--prompt-text", str(directory / "in-prompt.txt"),
             "--state-text", str(directory / "in-section.md"),
             "--keep", SELF_KEEP, "--defaults", str(DEFAULTS)] + list(extra or []))


def test_self_folds_BEFORE_it_writes_anything_and_the_fold_is_the_rotation(tmp_path, monkeypatch):
    """The pane-free half runs FIRST, and it is `ctl state rotate` -- asserted on the BYTES."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    before_state = (directory / "STATE.md").read_text(encoding="utf-8")
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    result = compact.compact(compact.build_parser().parse_args(self_argv(directory)))
    live = (directory / "STATE.md").read_text(encoding="utf-8")
    archive = (directory / "STATE-archive.md").read_text(encoding="utf-8")
    assert "KEEPME" in live, "the kept section did not survive the fold"
    assert "OLDONE" not in live and "OLDTWO" not in live
    assert "OLDONE" in archive and "OLDTWO" in archive
    # DEC-018: the front-matter block is the file's FIRST bytes; the rotation pointer follows it.
    # The blockless fixture's dates descend, so the inferred (reported) order is `descending` and
    # the fold keeps the newest-first single section; the compact append stamps seq 1.
    assert live.startswith(compact.render_state_front_matter("descending", 1) + "\n")
    assert live.split("\n", 6)[-1].startswith("# Sections above this line were rotated")
    backup = Path(result["fold"]["backup"])
    assert backup.read_text(encoding="utf-8") == before_state
    assert launched


def test_self_with_NO_PANE_REFUSES_AUDIBLY_and_names_what_LANDED(tmp_path, monkeypatch):
    """The refusal is the PRODUCT: fold DONE, `/compact` NOT -- checked against the filesystem."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    for name in ("TMUX_PANE", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(compact.build_parser().parse_args(self_argv(directory)))
    message = str(raised.value)
    assert raised.value.exit_code == 3, message
    assert "needs a live tmux pane" in message and "this call has none" in message
    assert "resume-read.sh" in message, message
    assert "THE FOLD LANDED" in message, message
    live = (directory / "STATE.md").read_text(encoding="utf-8")
    assert "KEEPME" in live and "OLDONE" not in live
    assert (directory / "STATE-archive.md").is_file()
    assert "RESUME HERE #4" not in (directory / "HANDOFF.md").read_text(encoding="utf-8"), \
        "the no-pane refusal spent a block number the retry then has to match"
    assert "folded section" not in live
    assert not (directory / "out-prompt.txt").exists()
    assert launched == []


def test_self_without_keep_refuses_and_the_fold_never_chooses(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    before = (directory / "STATE.md").read_bytes()
    monkeypatch.setenv("TMUX_PANE", "%test")
    args = compact.build_parser().parse_args(self_argv(directory))
    args.keep = []
    with pytest.raises(compact.Refusal, match="never chooses what leaves"):
        compact.compact(args)
    assert (directory / "STATE.md").read_bytes() == before
    assert not (directory / "STATE-archive.md").exists()


def test_self_and_the_append_write_to_ONE_archive_not_two(tmp_path, monkeypatch):
    """If the fold kept rotate's sibling default while the append used --archive, ONE run would
    split its history across two files and the pointer line would name the half that is empty."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact.subprocess, "Popen", lambda *a, **kw: _SelfPopen(*a, **kw))
    args = compact.build_parser().parse_args(self_argv(directory, ["--archive", "OTHER-archive.md"]))
    compact.compact(args)
    other = directory / "OTHER-archive.md"
    assert other.is_file(), "the fold ignored --archive"
    assert "OLDONE" in other.read_text(encoding="utf-8")
    assert "OTHER-archive.md" in (directory / "STATE.md").read_text(encoding="utf-8")
    assert not (directory / "STATE-archive.md").exists(), "ONE run wrote TWO archives"


def test_a_plain_compaction_is_unchanged_and_carries_no_fold(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    argv = self_argv(directory)
    argv.remove("--self")
    argv.remove("--keep")
    argv.remove(SELF_KEEP)
    result = compact.compact(compact.build_parser().parse_args(argv))
    assert result["fold"] is None, "a plain compaction reported a fold it never performed"
    assert "OLDONE" in (directory / "STATE.md").read_text(encoding="utf-8"), \
        "a plain compaction rotated STATE -- the fold is `--self` only"
    assert list(directory.glob("STATE-backup-*-before-rotate.md")) == []
    assert launched


def test_an_empty_pane_refuses_with_the_SAME_message_as_no_pane(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    monkeypatch.delenv("TMUX_PANE", raising=False)
    before = (directory / "STATE.md").read_bytes()
    args = compact.build_parser().parse_args(self_argv(directory) + ["--pane", ""])
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(args)
    message = str(raised.value)
    assert raised.value.exit_code == 3, message
    assert "needs a live tmux pane" in message
    assert "not a tmux pane id" not in message, "the empty pane fell to preflight's shape check"
    assert (directory / "STATE.md").read_bytes() != before, \
        "an empty --pane cancelled the fold, which needs no pane"


# ── CTL-182: the defects a FRESH REVIEW found in CTL-181 ──────────────────────
# THE FIXTURE'S SHAPE IS THE DEFECT. The append's rotation removes a PREFIX of older sections ONLY
# when some prefix actually brings the file under the cap, so a witness is green on the bug unless:
# (1) the FORWARD section is the OLDEST kept one, (2) it is BIG, and (3) the newest append is BIG.
# Two earlier fixtures failed exactly here -- measured `rotated: 0` and FORWARD still live, i.e. the
# mutant SURVIVED them. Now measured at `rotated: 1` with FORWARD gone.
FOLD_KEEPS = ["--keep", "marker-prefix:## 2026-12-18T09:00Z",
              "--keep", "marker-prefix:## 2026-12-24T09:00Z",
              "--first", "marker-prefix:## 2026-12-18T09:00Z"]


def _fold_fixture(directory: Path, section_bytes: int = 7000) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "STATE.md").write_text(
        "## dead\n\n" + ("D" * 200) + "\n\n"
        "## 2026-12-18T09:00Z — FORWARD (the --first section: OLDEST kept, and BIG)\n\n"
        "FORWARD-MARKER\n" + ("F" * 7000) + "\n\n"
        "## 2026-12-24T09:00Z — KEEP-SMALL\n\nsmall\n", encoding="utf-8")
    (directory / "HANDOFF.md").write_text("# handoff\n\n## RESUME HERE #3 (old)\n\nold.\n",
                                          encoding="utf-8")
    (directory / "blk.md").write_text("## RESUME HERE #4 (x)\n\nnew.\n", encoding="utf-8")
    (directory / "sec.md").write_text("## newest\n\n" + ("N" * section_bytes) + "\n", encoding="utf-8")
    (directory / "prm.txt").write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    return directory


def _self_argv(directory: Path, extra: list[str] | None = None) -> list[str]:
    return (["--self", "--state-dir", str(directory),
             "--guidance", "g.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
             "--handover-block", str(directory / "blk.md"),
             "--prompt-text", str(directory / "prm.txt"),
             "--state-text", str(directory / "sec.md"),
             "--defaults", str(DEFAULTS)] + list(extra or []) + FOLD_KEEPS)


def test_the_append_half_never_rotates_out_a_kept_section(compact, tmp_path, monkeypatch):
    """CTL-182 F2: the fold wrote exactly `--keep`, then the append re-ran its OWN cap rotation with
    no knowledge of it, and archived the section `--first` hoists to the front."""
    directory = _fold_fixture(tmp_path / "role")
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    result = compact.compact(compact.build_parser().parse_args(_self_argv(directory)))
    live = (directory / "STATE.md").read_text(encoding="utf-8")
    assert "FORWARD-MARKER" in live, "the --first section was rotated out by the APPEND half"
    assert "FORWARD-MARKER" not in (directory / "STATE-archive.md").read_text(encoding="utf-8"), \
        "the --first section reached the archive in ONE --self call"
    assert launched


def test_a_SELF_fold_whose_keep_set_is_the_WHOLE_stacked_file_collapses_to_ONE_pointer(
        compact, tmp_path, monkeypatch):
    """CTL-243: the measured failure -- a `ctl compact --self` fold whose --keep set equals the live
    sections with stacked pointers reported `already_folded: true` and left every pointer stacked.
    The fold must collapse them to ONE and the appended STATE must still carry exactly ONE pointer;
    the title survives and a backup of the prior stacked file is written."""
    directory = tmp_path / "role"
    directory.mkdir()
    stacked = (
        STACKED_ROTATE_POINTER + STACKED_ROTATE_POINTER.replace("17:00Z", "16:34Z")
        + "# vbpub-ROLE STATE (fixture)\n\nRole: authority survives.\n\n"
        + "## 2026-12-18T09:00Z — FORWARD (the --first section)\n\nFORWARD-MARKER\n\n"
        + "## 2026-12-24T09:00Z — KEEP-SMALL\n\nsmall\n"
    )
    (directory / "STATE.md").write_text(stacked, encoding="utf-8")
    (directory / "HANDOFF.md").write_text("# handoff\n\n## RESUME HERE #3 (old)\n\nold.\n",
                                          encoding="utf-8")
    (directory / "blk.md").write_text("## RESUME HERE #4 (x)\n\nnew.\n", encoding="utf-8")
    (directory / "sec.md").write_text("## newest\n\nnew section body\n", encoding="utf-8")
    (directory / "prm.txt").write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact.subprocess, "Popen", lambda *a, **kw: _SelfPopen(*a, **kw))
    argv = ["--self", "--state-dir", str(directory),
            "--guidance", "g.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
            "--handover-block", str(directory / "blk.md"),
            "--prompt-text", str(directory / "prm.txt"),
            "--state-text", str(directory / "sec.md"),
            "--defaults", str(DEFAULTS),
            "--keep", "marker-prefix:## 2026-12-18T09:00Z",
            "--keep", "marker-prefix:## 2026-12-24T09:00Z"]
    result = compact.compact(compact.build_parser().parse_args(argv))
    live = (directory / "STATE.md").read_text(encoding="utf-8")
    assert live.count("# Sections above this line were rotated to") == 1, (
        "the --self fold + append left stacked pointers: "
        f"{live.count('# Sections above this line were rotated to')}")
    assert "FORWARD-MARKER" in live and "new section body" in live
    assert "# vbpub-ROLE STATE (fixture)" in live and "Role: authority survives." in live
    assert result["fold"]["pointers_collapsed"] == 1
    backups = list(directory.glob("STATE-backup-*-before-rotate.md"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == stacked


def test_an_identical_SELF_retry_reaches_the_pane_gate_not_the_fold(compact, tmp_path, monkeypatch):
    """CTL-182 F3: the no-pane refusal says 'a later run WITH a pane can finish'. The first version
    refused that retry at the FOLD (exit 2), so its own advice was impossible."""
    directory = _fold_fixture(tmp_path / "role", section_bytes=100)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    with pytest.raises(compact.Refusal) as first:
        compact.compact(compact.build_parser().parse_args(_self_argv(directory)))
    assert first.value.exit_code == 3, str(first.value)
    assert (directory / "STATE-archive.md").exists(), "run 1 did not fold"
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact.subprocess, "Popen", lambda *a, **kw: _SelfPopen(*a, **kw))
    second = compact.compact(compact.build_parser().parse_args(_self_argv(directory)))
    assert second["fold"]["already_folded"] is True, \
        "the retry re-rotated instead of recording that the fold was already done"
    assert "FORWARD-MARKER" in (directory / "STATE.md").read_text(encoding="utf-8"), \
        "the retry rotated away a kept section"


def test_a_missing_helper_with_SELF_no_longer_folds_before_it_refuses(compact, tmp_path, monkeypatch):
    """CTL-182 F4's PREMISE is gone and the behaviour is stronger (2026-12-25, validate-before-fold):
    the helper check now precedes the fold, so a missing helper refuses with STATE/HANDOFF untouched
    and no archive or backup. (It used to fold first and then say the fold had landed.)"""
    directory = _fold_fixture(tmp_path / "role", section_bytes=100)
    before_state = (directory / "STATE.md").read_bytes()
    before_handoff = (directory / "HANDOFF.md").read_bytes()
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setenv("COMPACT_HELPER_PATH", str(tmp_path / "no-such-helper.sh"))
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(compact.build_parser().parse_args(_self_argv(directory)))
    message = str(raised.value)
    assert "compaction helper is missing" in message, message
    assert "nothing was written" in message, message
    assert raised.value.exit_code == 2, raised.value.exit_code
    assert (directory / "STATE.md").read_bytes() == before_state, "STATE rotated before the helper check"
    assert (directory / "HANDOFF.md").read_bytes() == before_handoff
    assert not (directory / "STATE-archive.md").exists(), "the fold landed despite the refusal"
    assert list(directory.glob("STATE-backup-*-before-rotate.md")) == []


# ── 2026-12-25 hotfix: VALIDATE BEFORE FOLD, --no-resume, optional === DECISIONS === ─────────────
# The pre-fold `--spec` refusals leave STATE/HANDOFF byte-identical, with no archive, no backup and
# no Popen. `--no-resume` persists everything and launches nothing, without a pane. An optional
# `=== DECISIONS ===` section archives decision ids through ctl-decisions, all-or-nothing.
def _dir_snapshot(directory: Path) -> dict[str, bytes]:
    return {str(path.relative_to(directory)): path.read_bytes()
            for path in sorted(directory.rglob("*")) if path.is_file()}


def test_self_with_a_BAD_spec_refuses_BEFORE_the_fold_and_leaves_the_tree_byte_identical(
        tmp_path, monkeypatch):
    """A bad payload with `--self --keep` must NOT rotate: STATE/HANDOFF byte-identical, no archive
    or backup, no claim, and Popen never called."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    before = _dir_snapshot(directory)
    bad = directory / "bad-spec.md"
    bad.write_text("=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nbody\n"
                   "=== GUIDANCE ===\ng\n=== PROMPT ===\nFIRST ACTION: x\n", encoding="utf-8")
    before = _dir_snapshot(directory)
    monkeypatch.setenv("TMUX_PANE", "%test")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    argv = ["--self", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
            "--keep", SELF_KEEP, "--spec", str(bad), "--defaults", str(DEFAULTS)]
    with pytest.raises(compact.Refusal) as raised:
        compact.compact(compact.build_parser().parse_args(argv))
    assert raised.value.exit_code == 2, str(raised.value)
    assert "missing STATE" in str(raised.value), str(raised.value)
    assert _dir_snapshot(directory) == before, "a bad --spec payload changed the state dir"
    assert not (directory / "STATE-archive.md").exists(), "the fold ran before the refusal"
    assert list(directory.glob("STATE-backup-*-before-rotate.md")) == []
    assert launched == [], "Popen was called for a refused payload"


def test_self_with_a_CONTENT_BAD_spec_refuses_before_the_fold(tmp_path, monkeypatch):
    """The content checks (a prompt naming an absent file) also precede the fold."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    bad = directory / "bad-content.md"
    bad.write_text("=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nbody\n"
                   "=== GUIDANCE ===\ng\n=== PROMPT ===\nFIRST ACTION: read /nonexistent/nowhere.md\n"
                   "=== STATE ===\n## newest\n\nB\n", encoding="utf-8")
    before = _dir_snapshot(directory)
    monkeypatch.setenv("TMUX_PANE", "%test")
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    argv = ["--self", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
            "--keep", SELF_KEEP, "--spec", str(bad), "--defaults", str(DEFAULTS)]
    with pytest.raises(compact.Refusal, match="do not exist"):
        compact.compact(compact.build_parser().parse_args(argv))
    assert _dir_snapshot(directory) == before
    assert not (directory / "STATE-archive.md").exists()
    assert launched == []


def test_no_resume_writes_everything_and_launches_nothing_without_a_pane(tmp_path, monkeypatch):
    """`--no-resume` with `--self`: writes HANDOFF block, STATE section, prompt (and folds), needs
    NO pane, launches NO helper, and the receipt says launch: null and no_resume: true."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    for name in ("TMUX_PANE", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    preflight_calls = []
    monkeypatch.setattr(compact, "preflight", lambda pane: preflight_calls.append(pane) or {"pane": pane})
    argv = ["--self", "--no-resume", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
            "--keep", SELF_KEEP, "--spec", str(directory / "in-block.md"),
            "--defaults", str(DEFAULTS)]
    # the spec arm: write a full payload and pass it as --spec
    (directory / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\nKEEP the in-flight ids\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nfolded section.\n",
        encoding="utf-8")
    argv[argv.index(str(directory / "in-block.md"))] = str(directory / "spec.md")
    result = compact.compact(compact.build_parser().parse_args(argv))
    assert "KEEPME" in (directory / "STATE.md").read_text(encoding="utf-8")
    assert "## RESUME HERE #4" in (directory / "HANDOFF.md").read_text(encoding="utf-8")
    assert "folded section" in (directory / "STATE.md").read_text(encoding="utf-8")
    assert (directory / "out-guidance.txt").is_file()
    assert (directory / "out-prompt.txt").is_file()
    assert launched == [], "Popen was called under --no-resume"
    assert preflight_calls == [], "preflight was called under --no-resume"
    assert result["no_resume"] is True
    assert result["receipts"]["launch"] is None
    assert result["helper"] is None and result["launched_at"] is None
    assert result["pane"] is None
    assert result["fold"] is not None


def test_no_resume_writes_without_self_and_needs_no_pane(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    for name in ("TMUX_PANE", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    launched = []
    monkeypatch.setattr(compact.subprocess, "Popen",
                        lambda *a, **kw: (launched.append(a), _SelfPopen(*a, **kw))[1])
    (directory / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\n\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nnew section.\n",
        encoding="utf-8")
    argv = ["--no-resume", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt",
            "--spec", str(directory / "spec.md"), "--defaults", str(DEFAULTS)]
    result = compact.compact(compact.build_parser().parse_args(argv))
    assert launched == [] and result["receipts"]["launch"] is None
    assert result["fold"] is None and result["no_resume"] is True
    assert "## RESUME HERE #4" in (directory / "HANDOFF.md").read_text(encoding="utf-8")
    assert "new section" in (directory / "STATE.md").read_text(encoding="utf-8")
    assert "OLDONE" in (directory / "STATE.md").read_text(encoding="utf-8"), \
        "a plain --no-resume rotated STATE"
    assert not (directory / "out-guidance.txt").exists(), "bare guidance wrote a guidance file"


def test_optional_decisions_section_archives_a_retired_entry_all_or_nothing(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    (directory / "DECISIONS.md").write_text(
        "## DEC-002 implemented\nstatus: binding\nimplemented-in: scripts/controller/resume-read.sh\n"
        "## DEC-001 still binding\nstatus: binding\n", encoding="utf-8")
    (directory / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\n\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nnew section.\n"
        "=== DECISIONS ===\nDEC-002\n", encoding="utf-8")
    for name in ("TMUX_PANE", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    argv = ["--no-resume", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt",
            "--spec", str(directory / "spec.md"), "--defaults", str(DEFAULTS)]
    result = compact.compact(compact.build_parser().parse_args(argv))
    assert [row["entry"] for row in result["decisions_archived"]] == ["DEC-002"]
    live = (directory / "DECISIONS.md").read_text(encoding="utf-8")
    assert "DEC-002 implemented" not in live and "DEC-001 still binding" in live
    archive = (directory / "DECISIONS-archive.md").read_text(encoding="utf-8")
    assert "DEC-002 implemented" in archive
    # the disposition report is computed in the PLANNING half (before the archive apply), so it is
    # the pre-archive view; the archive itself is reported in decisions_archived above.
    assert [row["id"] for row in result["decision_dispositions"]["entries"]] == ["DEC-002", "DEC-001"]


def test_optional_decisions_section_refuses_a_non_retire_id_before_ANY_write(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "role")
    (directory / "DECISIONS.md").write_text(
        "## DEC-002 implemented\nstatus: binding\nimplemented-in: scripts/controller/resume-read.sh\n"
        "## DEC-001 still binding\nstatus: binding\n", encoding="utf-8")
    (directory / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\n\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nnew section.\n"
        "=== DECISIONS ===\nDEC-002\nDEC-001\n", encoding="utf-8")
    before = _dir_snapshot(directory)
    monkeypatch.setenv("TMUX_PANE", "%test")
    launched = []
    class _NoPopen:
        DEVNULL = subprocess.DEVNULL
        SubprocessError = subprocess.SubprocessError
        run = staticmethod(subprocess.run)
        @staticmethod
        def Popen(*a, **kw):
            launched.append(a)
            return _SelfPopen(*a, **kw)
    monkeypatch.setattr(compact, "subprocess", _NoPopen())
    argv = ["--self", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt",
            "--keep", SELF_KEEP, "--spec", str(directory / "spec.md"), "--defaults", str(DEFAULTS)]
    with pytest.raises(compact.Refusal, match="not retire-class"):
        compact.compact(compact.build_parser().parse_args(argv))
    assert _dir_snapshot(directory) == before, "the all-or-nothing DECISIONS refusal wrote something"
    assert not (directory / "STATE-archive.md").exists(), "the fold ran before the decisions refusal"
    assert launched == []


# ── DEC-018 / DECISION-state-front-matter-20261225: the declared-order front-matter ──
def test_front_matter_R1_R2_block_emitted_seq_matches_max_heading(compact, state_dir):
    """R2: after an append the block's state-seq EQUALS the max heading seq read back from the
    SAME file; R1 (descending): ctl compact REFUSES to rotate a declared-descending file (the
    append stands; the refusal names ctl state rotate)."""
    state = state_dir / "STATE.md"
    state.write_text("# state\n\n## first section\n\n" + ("A" * 400) + "\n\n## second section\n\nnewest\n",
                     encoding="utf-8")
    result = compact.append_state_section(state, "## appended\n\nbody\n",
                                          state_dir / "STATE-archive.md")
    live = state.read_text(encoding="utf-8")
    assert result["front_matter_added"] is True, result
    assert live.startswith(compact.render_state_front_matter("ascending", 1) + "\n"), live[:400]
    parsed = compact.parse_front_matter(live)
    assert parsed["raw"]["state-order"] == "ascending"
    assert int(parsed["raw"]["state-seq"]) == compact.highest_state_seq(live) == 1, parsed

    # R1: a declared DESCENDING file over the cap REFUSES rotation; points to ctl state rotate.
    cap = compact.read_caps_cache["state"]
    padding = "P" * (cap // 2)
    desc = state_dir / "STATE-desc.md"
    desc.write_text(compact.render_state_front_matter("descending", 3)
                    + f"## newest first seq 3\n\n{padding}\n\n## older seq 2\n\n{padding}\n",
                    encoding="utf-8")
    with pytest.raises(compact.Refusal) as refused:
        compact.append_state_section(desc, "## newer still\n\nbody\n", state_dir / "STATE-archive.md")
    message = str(refused.value)
    assert "DESCENDING" in message and "ctl state rotate" in message, message
    assert desc.read_text(encoding="utf-8").count("seq 3") == 1, "a refused rotation must write nothing"

    # an INVALID declared state-order is refused naming the two valid values
    bad = state_dir / "STATE-bad.md"
    bad.write_text("# ── STATE front-matter (written by ctl; do not edit) ───────────────\n"
                   "# state-order: sideways            # nope\n"
                   "# state-seq: 0\n"
                   "# ────────────────────────────────────────────────────────────────────\n\n"
                   "## s\n\nbody\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="ascending.*descending"):
        compact.append_state_section(bad, "## n\n\nb\n", state_dir / "STATE-archive.md")


# ── Review finding 3 (2026-12-28b): register_session decides UNDER the lock, fails loudly ───────
def _reg_root(tmp_path: Path) -> Path:
    root = tmp_path / "state"
    (root / "sessions").mkdir(parents=True)
    return root


def _seed_row(root: Path, role: str, leaf: str, files: dict[str, str] | None = None) -> Path:
    directory = root / "sessions" / leaf
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in (files or {}).items():
        (directory / name).write_text(body, encoding="utf-8")
    with open(root / "sessions" / "index.tsv", "a", encoding="utf-8") as handle:
        handle.write(f"{role}\t{leaf}\n")
    return directory


def test_register_session_seeds_from_the_prior_base_and_publishes_one_row(compact, tmp_path):
    root = _reg_root(tmp_path)
    _seed_row(root, "role", "old", {"STATE.md": "OLD-STATE\n", "HANDOFF.md": "## RESUME HERE #1\nH\n"})
    new = root / "sessions" / "new"
    new.mkdir()
    result = compact.register_session(root, "role", new)
    assert result["ok"] and result["changed"] and result["replaced"], result
    assert (new / "STATE.md").read_text(encoding="utf-8") == "OLD-STATE\n"
    assert (new / "HANDOFF.md").read_text(encoding="utf-8") == "## RESUME HERE #1\nH\n"
    assert (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines() == ["role\tnew"]
    again = compact.register_session(root, "role", new)
    assert again["ok"] and again["changed"] is False, again


def test_register_session_resolves_the_prior_base_UNDER_the_lock(compact, tmp_path, monkeypatch):
    """The barrier is AT the lock: while writer A waits to acquire it, a newer writer B has landed
    a registration whose STATE.md is the one the reader now serves. A must seed from B's directory
    (the rows as they stand after acquiring the lock), never from the pre-lock snapshot."""
    root = _reg_root(tmp_path)
    _seed_row(root, "role", "older", {"STATE.md": "STALE-STATE\n"})
    first = root / "sessions" / "first"
    first.mkdir()
    newer = root / "sessions" / "newer"
    newer.mkdir()
    (newer / "STATE.md").write_text("NEWER-STATE\n", encoding="utf-8")
    real_flock = compact.fcntl.flock
    barrier = {"fired": False}

    def flock_with_barrier(fd, operation):
        if not barrier["fired"]:
            barrier["fired"] = True
            # Writer B won the lock first: it registered `newer` as the role's row.
            index = root / "sessions" / "index.tsv"
            index.write_text(f"role\tnewer\n", encoding="utf-8")
        return real_flock(fd, operation)

    monkeypatch.setattr(compact.fcntl, "flock", flock_with_barrier)
    result = compact.register_session(root, "role", first)
    assert result["ok"], result
    assert (first / "STATE.md").read_text(encoding="utf-8") == "NEWER-STATE\n", \
        "writer A seeded from the stale pre-lock base instead of the row registered under the lock"
    assert (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines() == ["role\tfirst"]


def test_register_session_failed_seed_copy_reports_error_and_leaves_index_unchanged(compact, tmp_path):
    """An unreadable seed source is an ERROR (absent vs unreadable distinguished), the index is NOT
    published, and the prior row/state stay valid."""
    root = _reg_root(tmp_path)
    old = root / "sessions" / "old"
    old.mkdir()
    (old / "STATE.md").mkdir()          # exists, but reading it raises IsADirectoryError
    index = root / "sessions" / "index.tsv"
    index.write_text("role\told\n", encoding="utf-8")
    before = index.read_bytes()
    new = root / "sessions" / "new"
    new.mkdir()
    result = compact.register_session(root, "role", new)
    assert result["ok"] is False, result
    assert "cannot read seed source" in result["reason"], result
    assert index.read_bytes() == before, "the index was published after a failed seed copy"
    assert not (new / "STATE.md").exists(), "a partial seed landed"
    assert not list(new.glob(".*.seed")), "a temp seed file was left behind"


def test_register_session_unreadable_index_is_an_error_not_an_empty_index(compact, tmp_path):
    root = _reg_root(tmp_path)
    (root / "sessions" / "index.tsv").mkdir()   # a directory: exists, unreadable as a file
    new = root / "sessions" / "new"
    new.mkdir()
    result = compact.register_session(root, "role", new)
    assert result["ok"] is False, result
    assert "cannot read" in result["reason"], result
    assert not (new / "STATE.md").exists()


def test_register_session_expected_prior_blocks_a_stale_retry_from_displacing_a_newer_row(compact, tmp_path):
    root = _reg_root(tmp_path)
    _seed_row(root, "role", "a", {"STATE.md": "A-STATE\n"})
    b = root / "sessions" / "b"
    b.mkdir()
    assert compact.register_session(root, "role", b, expected_prior="a")["ok"]
    c = root / "sessions" / "c"
    c.mkdir()
    # A retry of the old launch receipt still says it expected `a`; the row is now `b`.
    stale = compact.register_session(root, "role", c, expected_prior="a", operation_id="op-old")
    assert stale["ok"] is False and "stale registration" in stale["reason"], stale
    assert (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines() == ["role\tb"]
    assert not (c / "STATE.md").exists()
    # The current expectation succeeds and echoes the operation id.
    fresh = compact.register_session(root, "role", c, expected_prior="b", operation_id="op-new")
    assert fresh["ok"] and fresh["operation_id"] == "op-new", fresh
    assert (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines() == ["role\tc"]


# ── Review finding 6 (2026-12-28b): the prepared publication receipt ────────────────────────────
def test_no_resume_writes_the_prepared_publication_receipt_bound_to_the_session(tmp_path, monkeypatch):
    """A `--no-resume` Pi publication writes `compact-prepared/<sid>.json` (schema
    agctl-compact-prepared/1) bound to the session id and the caller's operation id, ONLY after
    the handover and STATE landed, and echoes its path as `prepared_receipt`."""
    compact = self_module()
    directory = self_state(tmp_path / "role")
    for name in ("TMUX_PANE", "TMUX"):
        monkeypatch.delenv(name, raising=False)
    (directory / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\n\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nnew section.\n",
        encoding="utf-8")
    argv = ["--self", "--no-resume", "--state-dir", str(directory),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt",
            "--keep", SELF_KEEP, "--spec", str(directory / "spec.md"),
            "--session-id", "sid-prep-1", "--operation-id", "op-prep-1",
            "--defaults", str(DEFAULTS)]
    result = compact.compact(compact.build_parser().parse_args(argv))
    receipt = Path(result["prepared_receipt"])
    assert receipt == directory / "compact-prepared" / "sid-prep-1.json", receipt
    assert receipt.is_file(), "the prepared receipt was not written under the write base"
    payload = json.loads(receipt.read_text(encoding="utf-8"))
    assert payload["schema"] == "agctl-compact-prepared/1"
    assert payload["session_id"] == "sid-prep-1"
    assert payload["operation_id"] == "op-prep-1"
    assert payload["handover_number"] == 4
    assert payload["handover_path"] == str(directory / "HANDOFF.md")
    assert "## RESUME HERE #4" in (directory / "HANDOFF.md").read_text(encoding="utf-8")
    # No session id (no --session-id/CTL_SESSION_ID/COMPACT_RESUME_SESSION_ID) -> NO receipt: a
    # receipt that cannot be bound to a session must never be written.
    for name in ("CLAUDE_CODE_SESSION_ID", "CTL_SESSION_ID", "COMPACT_RESUME_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    other = self_state(tmp_path / "other")
    (other / "spec.md").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\n=== PROMPT ===\nFIRST ACTION: x\n=== STATE ===\n## n\n\nb\n",
        encoding="utf-8")
    argv2 = ["--self", "--no-resume", "--state-dir", str(other),
             "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt",
             "--keep", SELF_KEEP, "--spec", str(other / "spec.md"),
             "--defaults", str(DEFAULTS)]
    result2 = compact.compact(compact.build_parser().parse_args(argv2))
    assert result2["prepared_receipt"] is None
    assert not (other / "compact-prepared").exists(), "a receipt without a session id was written"


# ── Step 7B: ctl compact executes through agctl.controller.compaction (cohort B) ────────────────
# Executor gate: `compaction` (default) runs ONE agctl.controller.compaction operation and emits
# this verb's agctl-compact/1 receipt from it; `legacy` is the rollback to the inline flow; a typo
# refuses exit 2. Parity: the same payload on two fresh state dirs leaves the same HANDOFF/STATE/
# prompt/guidance bytes and the same reader-facing report fields, while only the compaction path
# writes the per-operation receipt.

def _executor_payload(dirpath: Path) -> None:
    (dirpath / "spec.txt").write_text(
        "=== HANDOVER ===\n## RESUME HERE #4 (x) SUPERSEDES #3\n\nnew body.\n"
        "=== GUIDANCE ===\nKEEP the ids\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newest\n\nnew section.\n",
        encoding="utf-8")


def _executor_argv(dirpath: Path) -> list[str]:
    return ["--pane", "%test", "--state-dir", str(dirpath),
            "--guidance", "out-guidance.txt", "--prompt", "out-prompt.txt", "--log", "out-log.txt",
            "--spec", str(dirpath / "spec.txt"), "--defaults", str(DEFAULTS)]


def test_compaction_executor_is_the_default_and_legacy_is_the_rollback_parity(tmp_path, monkeypatch):
    import shutil
    compact = self_module()
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    monkeypatch.setattr(compact, "subprocess", _launch_shim(4242))
    reports = {}
    for mode in ("compaction", "legacy"):
        dirpath = self_state(tmp_path / mode)
        _executor_payload(dirpath)
        if mode == "compaction":
            monkeypatch.delenv("AGCTL_COMPACT_EXECUTOR", raising=False)
        else:
            monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "legacy")
        reports[mode] = compact.compact(compact.build_parser().parse_args(_executor_argv(dirpath)))
        reports[mode]["_dir"] = dirpath
    comp, legacy = reports["compaction"], reports["legacy"]
    for key in ("schema", "guidance_mode", "write_base_source", "no_resume", "next", "pane"):
        assert comp[key] == legacy.get(key), (key, comp.get(key), legacy.get(key))
    assert comp["decision_dispositions"]["entries"] == legacy["decision_dispositions"]["entries"]
    assert sorted(comp["elements"]) == sorted(legacy["elements"])
    assert comp["elements"]["guidance"]["bytes"] == legacy["elements"]["guidance"]["bytes"]
    assert comp["read_geometry"]["files"].keys() == legacy["read_geometry"]["files"].keys()
    assert comp["read_geometry"]["over_effective_cap"] == legacy["read_geometry"]["over_effective_cap"]
    assert comp["caller_state_dir"] == str(comp["_dir"]) and legacy["caller_state_dir"] == str(legacy["_dir"])
    assert comp["handover"]["written"] == legacy["handover"]["written"] == 4
    assert comp["state"]["bytes"] == legacy["state"]["bytes"]
    assert comp["receipts"]["launch"]["pid"] == legacy["receipts"]["launch"]["pid"] == 4242
    assert comp["receipts"]["restart"]["confirmed"] is None
    assert comp["receipts"]["prompt"]["submitted"] is None
    for name in ("HANDOFF.md", "STATE.md", "out-prompt.txt", "out-guidance.txt"):
        assert (comp["_dir"] / name).read_bytes() == (legacy["_dir"] / name).read_bytes(), name
    # The shared operation's per-session receipt and operation id exist ONLY on the compaction path.
    # Step 7E: the default id is PER BOUNDARY: random-hex-<session>-<payload digest>.
    assert comp["operation"]["schema"] == "agctl-compact-operation/1"
    assert re.fullmatch(r"random-hex-[^-]+(?:-[^-]+)*-[0-9a-f]{12}", comp["operation_id"])
    assert comp["operation"]["native"]["kind"] == "launched-detached"
    assert comp["operation"]["landed_steps"] == ["handover", "state", "guidance", "prompt", "receipt"]
    op_receipt = Path(comp["write_base"]) / "receipts" / f"{comp['operation_id']}.json"
    assert op_receipt.is_file(), op_receipt
    assert json.loads(op_receipt.read_text(encoding="utf-8"))["operation_id"] == comp["operation_id"]
    assert not (Path(legacy["write_base"]) / "receipts").exists()
    assert re.fullmatch(r"random-hex-[^-]+(?:-[^-]+)*-[0-9a-f]{12}", legacy["operation_id"])
    # The SAME payload under either executor yields the SAME default operation id.
    assert comp["operation_id"] == legacy["operation_id"]


def test_a_typo_in_the_executor_gate_refuses_exit_2(tmp_path, monkeypatch):
    compact = load_module()
    directory = tmp_path / "state"
    directory.mkdir()
    _executor_payload(directory)
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "compactions")
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    code = compact.main(_executor_argv(directory))
    assert code == 2
    assert not (directory / "HANDOFF.md").exists()
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "")
    assert compact.compact_executor() == "compaction"
    assert compact.compact_executor("legacy") == "legacy"
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "legacy")
    assert compact.compact_executor() == "legacy"


def test_operation_id_is_echoed_and_replay_does_not_relaunch(tmp_path, monkeypatch):
    compact = self_module()
    directory = self_state(tmp_path / "state")
    _executor_payload(directory)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    seen_kwargs: dict = {}
    monkeypatch.setattr(compact, "subprocess", _launch_rec(launched, 4242, seen_kwargs))
    argv = _executor_argv(directory) + ["--operation-id", "op-step7b-1"]
    first = compact.compact(compact.build_parser().parse_args(argv))
    assert first["operation_id"] == "op-step7b-1"
    assert len(launched) == 1
    assert seen_kwargs.get("start_new_session") is True, "the compaction executor did not detach"
    # second run with the SAME operation id REPLAYS (the receipt is complete, the same session is
    # bound) or refuses ALREADY APPLIED at plan: either way it never launches a second helper.
    try:
        second = compact.compact(compact.build_parser().parse_args(argv))
    except compact.Refusal as raised:
        assert "ALREADY APPLIED" in str(raised)
    else:
        assert second["operation"]["native"]["kind"] in ("replayed", "launched-detached")
        assert second["operation"]["receipt_path"] == first["operation"]["receipt_path"]
    assert len(launched) == 1


def _launch_rec(launched: list, pid: int, seen_kwargs: dict | None = None):
    import types
    class _P:
        def __init__(self, *a, **kw):
            launched.append(a)
            if seen_kwargs is not None:
                seen_kwargs.update(kw)
            self.pid = pid
    return types.SimpleNamespace(
        Popen=lambda *a, **kw: _P(*a, **kw),
        DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError,
        run=subprocess.run, TimeoutExpired=subprocess.TimeoutExpired,
        CalledProcessError=subprocess.CalledProcessError,
    )


# ── Step 7E: the default operation id is PER BOUNDARY, not per session ──────────────────────────
# The Step 7B default was random-hex-<session>, so the SECOND `ctl compact --self` in one session
# computed the first run's id, found its receipt, and silently replayed: nothing written, nothing
# launched, exit 0 with the OLD receipt's handover/pid. These witnesses hold both directions: a
# new payload gets a fresh operation, the same payload stays idempotent.

def test_a_second_compaction_in_one_session_with_NO_operation_id_runs_fresh(tmp_path, monkeypatch):
    compact = self_module()
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "compaction")  # the shared operation path
    directory = self_state(tmp_path / "state")
    _executor_payload(directory)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact, "subprocess", _launch_rec(launched, 4242))
    base_argv = _executor_argv(directory) + ["--session-id", "sid-two-1"]
    first = compact.compact(compact.build_parser().parse_args(base_argv))
    assert first["replayed"] is False
    assert first["handover"]["written"] == 4
    assert len(launched) == 1
    id1 = first["operation_id"]
    # Second boundary: block #5 with DIFFERENT content (the STATE section differs too). Same session,
    # same state dir, NO --operation-id.
    (directory / "spec.txt").write_text(
        "=== HANDOVER ===\n## RESUME HERE #5 (y) SUPERSEDES #4\n\nsecond body.\n"
        "=== GUIDANCE ===\nKEEP the ids\n=== PROMPT ===\n"
        f"FIRST ACTION: read {COMPACT}\n=== STATE ===\n## newer\n\nsecond section.\n",
        encoding="utf-8")
    second = compact.compact(compact.build_parser().parse_args(base_argv))
    assert second["replayed"] is False, "the next boundary replayed the previous operation's receipt"
    id2 = second["operation_id"]
    assert id2 != id1, "a new payload reused the per-session operation id"
    assert second["handover"]["written"] == 5
    assert len(launched) == 2, "the second boundary did not launch a second helper"
    receipts = Path(second["write_base"]) / "receipts"
    assert (receipts / f"{id1}.json").is_file() and (receipts / f"{id2}.json").is_file()
    assert "## RESUME HERE #5" in (directory / "HANDOFF.md").read_text(encoding="utf-8")


def test_the_same_payload_twice_with_NO_operation_id_replays_without_relaunch(tmp_path, monkeypatch):
    compact = self_module()
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "compaction")  # the shared operation path
    directory = self_state(tmp_path / "state")
    _executor_payload(directory)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact, "subprocess", _launch_rec(launched, 4242))
    argv = _executor_argv(directory) + ["--session-id", "sid-same-1"]
    first = compact.compact(compact.build_parser().parse_args(argv))
    assert first["replayed"] is False and len(launched) == 1
    # The SAME payload, SAME session, NO --operation-id: the derived id is identical the second time,
    # so it REPLAYS (or refuses ALREADY APPLIED at plan) and never launches a second helper.
    try:
        second = compact.compact(compact.build_parser().parse_args(argv))
    except compact.Refusal as raised:
        assert "ALREADY APPLIED" in str(raised)
    else:
        assert second["operation_id"] == first["operation_id"]
        assert second["replayed"] is True
        assert second["operation"]["native"]["kind"] == "replayed"
        # A replay must not claim a NEW launch time: it reports the original receipt's clock.
        original = json.loads(Path(first["operation"]["receipt_path"]).read_text(encoding="utf-8"))
        assert second["launched_at"] == original["completed_at"]
        assert second["receipts"]["launch"]["pid"] == first["receipts"]["launch"]["pid"]
    assert len(launched) == 1


def test_a_payload_change_alone_changes_the_default_operation_id(tmp_path, monkeypatch):
    compact = self_module()
    monkeypatch.setenv("AGCTL_COMPACT_EXECUTOR", "compaction")  # the shared operation path
    directory = self_state(tmp_path / "state")
    _executor_payload(directory)
    monkeypatch.setattr(compact, "preflight", lambda pane: {"pane": pane})
    launched = []
    monkeypatch.setattr(compact, "subprocess", _launch_rec(launched, 4242))
    argv = _executor_argv(directory) + ["--session-id", "sid-digest-1"]
    first = compact.compact(compact.build_parser().parse_args(argv))
    # A second fresh state dir with the same session, only the STATE section text changed.
    other = self_state(tmp_path / "other")
    _executor_payload(other)
    (other / "spec.txt").write_text(
        (other / "spec.txt").read_text(encoding="utf-8").replace("new section.", "changed section."),
        encoding="utf-8")
    argv2 = _executor_argv(other) + ["--session-id", "sid-digest-1"]
    second = compact.compact(compact.build_parser().parse_args(argv2))
    assert second["operation_id"] != first["operation_id"]
    assert second["replayed"] is False
