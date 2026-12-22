#!/usr/bin/env python3
"""``ctl persistence`` — the operator's actual ask (AGC-71/T2): MOVE, never shave.

The cap is ADVISORY (DEC-001/DEC-002). What must be MECHANICAL is the DISPOSITION: a controller
names a block, ONE call moves it WHOLE into an archive beside the file, the exact text lands there,
a pointer names it, and the live file comes back under its effective cap AS A CONSEQUENCE. No
refusal on a byte count, and nothing here ever chooses what leaves — the controller does.

Why this file exists at all: the controller hand-trimmed a handover block 4,253 -> 2,974 B across
eleven edits to fit a 3,000 B cap when the honest move was to relocate the content. That is the
behaviour this verb removes.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
PERSISTENCE = CONTROLLER / "ctl-persistence.py"
DEFAULTS = CONTROLLER / ".env.controller"

PLAN_KEY = "later"
STATE_HEADING = "2026-11-01 old events"


def load_module():
    """Load the verb by path, registered BEFORE exec (the module loads its sibling by name)."""
    spec = importlib.util.spec_from_file_location("ctl_persistence", PERSISTENCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ctl_persistence"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop("ctl_persistence", None)
        raise
    return module


def tree_bytes(*paths: Path) -> dict[str, bytes | None]:
    """Every path by NAME and CONTENT, or None when it does not exist (a refusal writes nothing)."""
    return {str(path): path.read_bytes() if path.exists() else None for path in paths}


def make_role(tmp_path: Path) -> Path:
    """A role directory shaped as the reader expects: `.controller-state/agctl/` with a plan,
    a STATE, a HANDOFF block and a DECISIONS.md (so every cap is the SCALED one the reader prints).

    The plan is larger than its 1,312 B effective cap and the STATE is larger than its 13,125 B
    one, which is the measured geometry: a move must bring each live file under its cap as a
    CONSEQUENCE of relocating content, never by cutting any.
    """
    root = tmp_path / ".controller-state"
    role = root / "agctl"
    role.mkdir(parents=True)
    plan = role / "plan.yaml"
    plan.write_text(
        "updated: 2026-12-18\nrole: agctl\n\n"
        "goal: keep the reader truthful\n"
        "in_flight:\n  - one small item\n\n"
        f"{PLAN_KEY}:\n  - PLAN-LATER-BODY-" + ("p" * 2600) + "\n",
        encoding="utf-8")
    state = role / "STATE.md"
    state.write_text(
        "# state\n\n## now\n\nCURRENT-SECTION\n\n"
        f"## {STATE_HEADING}\n\n" + ("s" * 13500) + "\n",
        encoding="utf-8")
    (role / "HANDOFF.md").write_text(
        "# handoff\n\n## RESUME HERE #3\n\nsmall orienting block\n", encoding="utf-8")
    (role / "DECISIONS.md").write_text(
        "## DEC-001 - a rule\nstatus: binding\n\nDO-NOT-BREAK-THIS\n", encoding="utf-8")
    return role


def run(module, capsys, role: Path, *args: str) -> tuple[int, dict, str]:
    code = module.main(["--state-dir", str(role), "--defaults", str(DEFAULTS), *args])
    out, err = capsys.readouterr()
    body = json.loads(out) if out.strip() else {}
    return code, body, err


def test_one_call_moves_a_named_plan_block_and_state_section_whole(tmp_path, capsys):
    """THE ORACLE (AGC-71 DoD 1): ONE call, TWO named dispositions, both WHOLE and LOSSLESS.

    The archive's text is byte-identical to what left the live file, each live file keeps a pointer
    that names the archive, and each live file is back under its EFFECTIVE cap as a consequence —
    the cap is never a precondition and never a reason to refuse.
    """
    module = load_module()
    role = make_role(tmp_path)
    plan, state = role / "plan.yaml", role / "STATE.md"
    plan_archive, state_archive = role / "plan-archive.yaml", role / "STATE-archive.md"
    before_plan, before_state = plan.read_text(encoding="utf-8"), state.read_text(encoding="utf-8")
    # The block boundaries are the file's own: a column-0 key opens a plan block; a `## ` heading
    # opens a STATE section. Nothing inside is parsed or rewritten.
    moved_plan = before_plan[before_plan.index("\nlater:") + 1:]
    moved_state = before_state[before_state.index("\n## " + STATE_HEADING) + 1:]
    assert moved_plan.startswith("later:") and moved_state.startswith("## " + STATE_HEADING)

    code, body, err = run(module, capsys, role,
                          "--role", "agctl",
                          "--move", f"plan:{PLAN_KEY}",
                          "--move", f"state:{STATE_HEADING}")
    assert code == 0, (code, err)
    assert len(body["moves"]) == 2, body["moves"]
    # The geometry the controller reads BEFORE the move names the files that are over.
    assert body["read_geometry"]["files"]["plan"]["effective_cap"] == 1312, body["read_geometry"]
    assert body["read_geometry"]["files"]["state"]["effective_cap"] == 13125, body["read_geometry"]
    assert body["over_effective_cap"] == ["plan", "state"], body
    # ARCHIVE: the exact text that left the live file, byte for byte.
    plan_archive_text = plan_archive.read_text(encoding="utf-8")
    state_archive_text = state_archive.read_text(encoding="utf-8")
    assert moved_plan in plan_archive_text, "the plan block did not land in the archive verbatim"
    assert moved_state in state_archive_text, "the STATE section did not land in the archive verbatim"
    assert body["moves"][0]["bytes"] == len(moved_plan.encode()), body["moves"]
    assert body["moves"][1]["bytes"] == len(moved_state.encode()), body["moves"]
    # POINTER: the live file names the archive, and the heading stays so a successor knows it existed.
    after_plan, after_state = plan.read_text(encoding="utf-8"), state.read_text(encoding="utf-8")
    assert f"# {PLAN_KEY}: moved to plan-archive.yaml" in after_plan
    assert f"## {STATE_HEADING}" in after_state
    assert "Pointer: moved to STATE-archive.md" in after_state
    # CONSEQUENCE, not precondition: each live file is now inside the cap the reader applies.
    assert body["after_files"]["plan"]["within_cap"] is True, body["after_files"]
    assert body["after_files"]["state"]["within_cap"] is True, body["after_files"]
    assert len(after_plan.encode()) <= 1312 and len(after_state.encode()) <= 13125
    # And the moved text is GONE from the live files (a pointer is a pointer, not a copy).
    assert "PLAN-LATER-BODY" not in after_plan
    assert "s" * 13500 not in after_state


def test_plan_only_previews_every_disposition_and_writes_nothing(tmp_path, capsys):
    """A preview is a PREVIEW: same named moves resolved, zero bytes changed anywhere."""
    module = load_module()
    role = make_role(tmp_path)
    paths = [role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml",
             role / "STATE-archive.md", role / "HANDOFF.md", role / "DECISIONS.md"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role,
                          "--role", "agctl",
                          "--move", f"plan:{PLAN_KEY}",
                          "--move", f"state:{STATE_HEADING}",
                          "--plan-only")
    assert code == 0, err
    assert len(body["moves"]) == 2, body["moves"]
    assert body["archives"] == {}, "a preview wrote an archive"
    assert tree_bytes(*paths) == before, "a preview changed a byte"


def test_a_selector_that_names_nothing_refuses_and_changes_nothing(tmp_path, capsys):
    """The controller names the disposition. An absent key is refused, and with it the whole call:
    plan-then-apply decides every selector before the first byte changes."""
    module = load_module()
    role = make_role(tmp_path)
    paths = [role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml",
             role / "STATE-archive.md", role / "HANDOFF.md", role / "DECISIONS.md"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role, "--role", "agctl",
                          "--move", "plan:no_such_block")
    assert code == 2, (code, err)
    assert "matched no top-level block" in err, err
    assert tree_bytes(*paths) == before, "a refusal changed a byte"


def test_an_ambiguous_state_heading_refuses_and_changes_nothing(tmp_path, capsys):
    """Two sections under one heading cannot be told apart; the verb refuses rather than choosing.
    A second valid selector in the SAME call must not move either (every selector is decided first)."""
    module = load_module()
    role = make_role(tmp_path)
    state = role / "STATE.md"
    state.write_text(
        "# state\n\n## dup\n\nfirst\n\n## dup\n\nsecond\n\n## now\n\nnewest\n", encoding="utf-8")
    paths = [role / "plan.yaml", state, role / "plan-archive.yaml", role / "STATE-archive.md"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role, "--role", "agctl",
                          "--move", f"plan:{PLAN_KEY}", "--move", "state:dup")
    assert code == 2, (code, err)
    assert "matched 2 sections" in err, err
    assert tree_bytes(*paths) == before, "a refusal before the first byte changed the tree"


def test_the_cap_is_advisory_a_move_is_not_required_to_fit(tmp_path, capsys):
    """Nothing in this verb refuses on a byte count: the report names what is over and goes on.
    A controller may keep more than a cap; the disposition is a MOVE it chooses, never a limit."""
    module = load_module()
    role = make_role(tmp_path)
    before = tree_bytes(role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml")
    # No --move at all: a pure geometry report over files that are BOTH over their effective caps.
    code, body, err = run(module, capsys, role, "--role", "agctl")
    assert code == 0, err
    assert body["over_effective_cap"] == ["plan", "state"], body
    assert body["read_geometry"]["files"]["plan"]["omitted_bytes"] > 0, body
    assert body["read_geometry"]["files"]["state"]["omitted_bytes"] > 0, body
    # The state is INSIDE its declared 15,000 B cap and OUTSIDE the reader's 13,125 B one: the exact
    # silent-invisibility case the old receipt certified as fine.
    assert body["inside_declared_outside_effective"] == ["state"], body
    assert tree_bytes(role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml") == before, \
        "a report-only call wrote something"
