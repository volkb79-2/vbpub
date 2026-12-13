#!/usr/bin/env python3
"""``ctl compact``'s mechanical half: caps, rotation, block numbering, and the checks.

The pane preflight is NOT judged here: it needs a live Claude Code pane, and the suite must not
depend on one. What is judged is everything that used to be hand-verified by an agent - the part
where a mistake costs a successor its history.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
COMPACT = HERE.parent / "ctl-compact.py"
DEFAULTS = HERE.parent / ".env.controller"


def load_module():
    spec = importlib.util.spec_from_file_location("ctl_compact", COMPACT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def compact():
    module = load_module()
    module.read_caps_cache = module.read_caps(DEFAULTS)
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


def test_the_block_is_prepended_and_must_be_the_next_number(compact, state_dir):
    block = state_dir / "block.md"
    block.write_text("## RESUME HERE #4 (new)\n\nFIRST ACTION: none.\n", encoding="utf-8")
    result = compact.prepend_handover_block(state_dir / "HANDOFF.md", block.read_text())
    merged = (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    assert result["superseded"] == 3 and result["written"] == 4
    # newest first, and the previous block is still there (supersede, never delete)
    assert merged.index("#4") < merged.index("#3")
    assert merged.startswith("# handoff")


def test_a_skipped_or_repeated_block_number_is_refused(compact, state_dir):
    block = state_dir / "block.md"
    block.write_text("## RESUME HERE #7\n\nbody\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="#4"):
        compact.prepend_handover_block(state_dir / "HANDOFF.md", block.read_text())


def test_a_block_without_a_resume_header_is_refused(compact, state_dir):
    with pytest.raises(compact.Refusal, match="RESUME HERE #N"):
        compact.prepend_handover_block(state_dir / "HANDOFF.md", "just some prose\n")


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
    assert "## second section" not in live


def test_a_newest_section_that_alone_exceeds_the_cap_is_refused(compact, state_dir):
    """Rotation removes OLDER sections; it must never be asked to cut the one being written.

    A fixture with an oversized OLDER section rotates it out and succeeds (see the rotation test).
    The refusal case is the NEW section alone being past the cap: there is then nothing to
    rotate, and truncating it would hand a successor half a section.
    """
    archive = state_dir / "STATE-archive.md"
    oversized = "## too big\n\n" + ("C" * 200000) + "\n"
    with pytest.raises(compact.Refusal, match="NEWEST section alone"):
        compact.append_state_section(state_dir / "STATE.md", oversized, archive)


def test_identical_guidance_and_prompt_are_refused(compact, state_dir):
    same = state_dir / "same.md"
    # It must pass the reference and first-action checks so the duplicate-detection is what fires.
    same.write_text(f"FIRST ACTION: read {COMPACT}\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="must not be the same text"):
        compact.check_elements({"guidance": same, "prompt": same}, same)


def test_a_prompt_naming_a_missing_file_is_refused(compact, state_dir):
    prompt = state_dir / "prompt.md"
    prompt.write_text("FIRST ACTION: read /nonexistent/nowhere.md\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="do not exist"):
        compact.check_elements({"guidance": state_dir / "HANDOFF.md", "prompt": prompt}, prompt)


def test_a_prompt_with_no_first_action_is_refused(compact, state_dir):
    prompt = state_dir / "prompt.md"
    prompt.write_text("continue the work\n", encoding="utf-8")
    with pytest.raises(compact.Refusal, match="no first action"):
        compact.check_elements({"guidance": state_dir / "HANDOFF.md", "prompt": prompt}, prompt)


def test_a_busy_or_foreign_pane_refuses_before_anything_is_written(tmp_path):
    """The fail-path the operator cares about: a busy pane must not be typed into."""
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text("## RESUME HERE #1\n\nx\n", encoding="utf-8")
    argv = [
        sys.executable, str(COMPACT), "--pane", "%999999",
        "--state-dir", str(directory), "--guidance", "g.txt", "--prompt", "p.txt",
        "--handover-block", str(directory / "HANDOFF.md"),
        "--guidance-text", str(directory / "HANDOFF.md"),
        "--prompt-text", str(directory / "HANDOFF.md"),
        "--state-text", str(directory / "HANDOFF.md"),
        "--defaults", str(DEFAULTS),
    ]
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    assert completed.returncode == 2, completed.stderr
    assert "can't find pane" in completed.stderr
    # nothing was written: the preflight runs BEFORE every write
    assert not (directory / "g.txt").exists()
    assert not (directory / "p.txt").exists()
    assert len(list(directory.iterdir())) == 1
