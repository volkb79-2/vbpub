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
import os
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
PERSISTENCE = Path(os.environ.get("CTL_PERSISTENCE_SCRIPT") or (CONTROLLER / "ctl-persistence.py"))
DEFAULTS = CONTROLLER / ".env.controller"

PLAN_KEY = "later"
STATE_HEADING = "2026-11-01 old events"
# The three sections CTL-153's fixture moves and then releases, in the order they move. Distinct
# heading TEXTS, because that is the identifier `ctl persistence` resolves and the archive restates.
MOVED_HEADINGS = ("2026-11-01 old events", "2026-11-02 later events", "2026-11-03 latest events")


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


def effective_cap_of(slice_name: str) -> int:
    """The EFFECTIVE cap the reader applies to `<slice_name>` for a role WITH a DECISIONS.md.

    Imported rather than restated: `ctl-compact.py` owns the arithmetic (`fit_caps`/`effective_cap`
    is mirrored ONCE, in one place) and a test that re-derives it is a second copy that drifts.
    """
    compact = load_compact()
    compact.read_caps_cache = compact.read_caps(DEFAULTS)
    compact.read_geometry_cache = compact.read_geometry_config(DEFAULTS)
    cap = compact.effective_cap(slice_name, "topic", True)   # a role with a DECISIONS.md, as make_role
    assert cap is not None, f"the defaults file declares no effective {slice_name} cap"
    return cap


def effective_state_cap() -> int:
    """The effective STATE cap (the fixture's own slice); kept as a name so its callers read plainly."""
    return effective_cap_of("state")


def load_compact():
    """Load `ctl-compact.py` (the cap authority) the same by-path way the verb itself does."""
    spec = importlib.util.spec_from_file_location("ctl_compact_caps", CONTROLLER / "ctl-compact.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ctl_compact_caps"] = module
    spec.loader.exec_module(module)
    return module


def make_role(tmp_path: Path) -> Path:
    """A role directory shaped as the reader expects: `.controller-state/agctl/` with a plan,
    a STATE, a HANDOFF block and a DECISIONS.md (so every cap is the SCALED one the reader prints).

    The plan is larger than its 1,312 B effective cap and the STATE is larger than its 12,250 B
    one, which is the measured geometry: a move must bring each live file under its cap as a
    CONSEQUENCE of relocating content, never by cutting any.

    THE NUMBERS ARE READ FROM THE DEFAULTS, NOT SPELLED HERE (CTL-158, found while writing CTL-153's
    witnesses). These literals were 13,125 / 15,000 and the caps moved to 12,250 / 14,000, so this
    whole module failed on `main` before any test ran — a test asserting a CAP CONSTANT is a test of
    the defaults file, not of the verb, and it breaks every time the cap is legitimately retuned.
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
        f"## {STATE_HEADING}\n\n" + ("s" * (effective_state_cap() + 500)) + "\n",
        encoding="utf-8")
    (role / "HANDOFF.md").write_text(
        "# handoff\n\n## RESUME HERE #3\n\nsmall orienting block\n", encoding="utf-8")
    (role / "DECISIONS.md").write_text(
        "## DEC-001 - a rule\nstatus: binding\n\nDO-NOT-BREAK-THIS\n", encoding="utf-8")
    return role


def run(module, capsys, role: Path, *args: str) -> tuple[int, dict, str]:
    """Run the verb. An argparse refusal (an option that does not exist) is an EXIT CODE like any
    other: catching SystemExit is what lets a test assert the REFUSAL MESSAGE rather than crash on
    it — and it is how CTL-153's witnesses fail before `--release` exists, naming the real obstacle."""
    try:
        code = module.main(["--state-dir", str(role), "--defaults", str(DEFAULTS), *args])
    except SystemExit as exit_error:            # argparse: usage error, exit 2, message on stderr
        code = exit_error.code if isinstance(exit_error.code, int) else 2
    out, err = capsys.readouterr()
    body = json.loads(out) if out.strip() else {}
    return code, body, err


def pointer_lines(text: str) -> list[str]:
    """Every line of a file that is a ctl-persistence pointer stub, authored or released."""
    return [line for line in text.splitlines()
            if line.startswith("Pointer: moved to ")
            or (line.startswith("# ") and ": moved to " in line and "resume-read.sh does not read" in line)]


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
                          "--topic", "agctl",
                          "--move", f"plan:{PLAN_KEY}",
                          "--move", f"state:{STATE_HEADING}")
    assert code == 0, (code, err)
    assert len(body["moves"]) == 2, body["moves"]
    # The geometry the controller reads BEFORE the move names the files that are over.
    # DERIVED, not restated: CTL-190 retired two PROGRAM slices and the plan's effective cap rose
    # 1,312 -> 1,438. A literal here would fail for a reason that is not this defect, which is why
    # the number comes from the same authority the verb used (`ctl-compact.py`, one arithmetic).
    assert body["read_geometry"]["files"]["plan"]["effective_cap"] == effective_cap_of("plan"), \
        body["read_geometry"]
    assert body["read_geometry"]["files"]["state"]["effective_cap"] == effective_state_cap(), \
        body["read_geometry"]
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
    assert len(after_plan.encode()) <= effective_cap_of("plan") \
        and len(after_state.encode()) <= effective_state_cap()
    # And the moved text is GONE from the live files (a pointer is a pointer, not a copy).
    assert "PLAN-LATER-BODY" not in after_plan
    assert "s" * (effective_state_cap() + 500) not in after_state


def test_move_of_a_declared_state_keeps_its_front_matter(tmp_path, capsys):
    """DEC-018: a STATE that declares an order front-matter keeps that block FIRST after a move.

    The block is the file's first bytes and is re-emitted from the declared order with the
    state-seq preserved (a move adds no section and removes none); a writer that drops it would
    hand the successor a file whose declared order vanished on the first persistence move."""
    module = load_module()
    role = make_role(tmp_path)
    state = role / "STATE.md"
    compact = load_compact()
    declared = (compact.render_state_front_matter("ascending", 1)
                + state.read_text(encoding="utf-8"))
    state.write_text(declared, encoding="utf-8")
    code, body, err = run(module, capsys, role, "--state-dir", str(role),
                          "--topic", "agctl", "--move", f"state:{STATE_HEADING}")
    assert code == 0, (code, err)
    live = state.read_text(encoding="utf-8")
    assert live.startswith(compact.render_state_front_matter("ascending", 1) + "\n"), live[:400]
    parsed = compact.parse_front_matter(live)
    assert parsed["present"] and parsed["raw"]["state-order"] == "ascending", parsed


def test_plan_only_previews_every_disposition_and_writes_nothing(tmp_path, capsys):
    """A preview is a PREVIEW: same named moves resolved, zero bytes changed anywhere."""
    module = load_module()
    role = make_role(tmp_path)
    paths = [role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml",
             role / "STATE-archive.md", role / "HANDOFF.md", role / "DECISIONS.md"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role,
                          "--topic", "agctl",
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
    code, body, err = run(module, capsys, role, "--topic", "agctl",
                          "--move", "plan:no_such_block")
    assert code == 2, (code, err)
    assert "matched no top-level block" in err, err
    assert tree_bytes(*paths) == before, "a refusal changed a byte"


def test_a_seq_stamped_heading_is_still_selectable_by_its_bare_text(tmp_path, capsys):
    """F5 (fresh review 2026-12-25): the CTL-223 ` seq N` marker broke `--move state:<heading>`.

    `ctl compact` stamps ` seq N` onto every heading it writes, so a selector an OPERATOR types by
    copying the section's visible title -- `state:2026-11-01 old events` -- stopped matching as soon
    as the section had passed through a compaction. The marker is tool bookkeeping, added AFTER the
    section was authored and bumped on every rewrite, so it is never something a caller would type.

    This drives the REAL `--move` path on a stamped heading and asserts it still resolves. The
    fixture is the shipped `make_role`, with the marker added by the SAME `stamp_state_seq` the
    writer uses -- so the witness cannot drift from the stamp's own shape.
    """
    module = load_module()
    role = make_role(tmp_path)
    state = role / "STATE.md"
    compact = load_compact()
    text = state.read_text(encoding="utf-8")
    stamped = compact.stamp_state_seq("## " + STATE_HEADING, 4)
    text = text.replace("## " + STATE_HEADING, stamped, 1)
    assert stamped != "## " + STATE_HEADING, "the fixture must actually carry a marker"
    state.write_text(text, encoding="utf-8")
    code, body, err = run(module, capsys, role, "--topic", "agctl",
                          "--move", f"state:{STATE_HEADING}")
    assert code == 0, (code, err)
    assert len(body["moves"]) == 1, body["moves"]
    # The move relocated the WHOLE section, marker and all, never a fragment of it.
    moved = [m for m in body["moves"] if m.get("selector", "").startswith("state:")]
    assert moved, body["moves"]
    after = (role / "STATE-archive.md").read_text(encoding="utf-8")
    assert stamped in after, (
        "the stamped section must move WHOLE, heading marker included; the archive lost the marker")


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
    code, body, err = run(module, capsys, role, "--topic", "agctl",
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
    code, body, err = run(module, capsys, role, "--topic", "agctl")
    assert code == 0, err
    assert body["over_effective_cap"] == ["plan", "state"], body
    assert body["read_geometry"]["files"]["plan"]["omitted_bytes"] > 0, body
    assert body["read_geometry"]["files"]["state"]["omitted_bytes"] > 0, body
    # The state is INSIDE its declared cap and OUTSIDE the reader's EFFECTIVE one: the exact
    # silent-invisibility case the old receipt certified as fine.
    assert body["inside_declared_outside_effective"] == ["state"], body
    assert tree_bytes(role / "plan.yaml", role / "STATE.md", role / "plan-archive.yaml") == before, \
        "a report-only call wrote something"


# ---------------------------------------------------------------------------------------------
# CTL-153 — RELEASE: the stub a `--move` leaves must be removable by a VERB, or it grows forever.
#
# The measured defect: after a series of legitimate `--move` calls this role's STATE carried 21
# pointer stubs costing 3,607 B of a 22,338 B file (16%), and `STATE-archive.md` held every one of
# their 78 bodies. `--move` again is a no-op (`already moved`), so the ONLY way to shed a stub was
# hand-editing the file — the operation this verb exists to replace.
#
# WHAT MAKES THE RELEASE MECHANICAL: the archive is the POSITIVE CONTROL. A stub is removable
# exactly when its body is provably in the archive — then the live bytes are a duplicate pointer
# and nothing is lost. A stub whose body is NOT in the archive is a refusal naming the obstacle:
# removing it would delete the only pointer to text that exists nowhere else, which is a
# CONTROLLER judgement (the operator's binding rule, DECISION-2026-12-22-state-is-judgement-not-quota).
# ---------------------------------------------------------------------------------------------


def archive_bodies(text: str) -> list[str]:
    """Every body an ctl-persistence header in a STATE archive declares, by its heading TEXT.

    The header is a `# section` line naming the heading in backticks, then `moved out of <file> by
    ctl persistence at <stamp> (<N> B; the exact text follows)`, and the source heading is what a
    state stub RESTATES. Matching on
    the heading text is what makes the positive control provable: the archive's own claim about
    what it holds, not a bytes-in-common heuristic.
    """
    return re.findall(r"^# section `(.+?)` moved out of ", text, re.MULTILINE)


def released_state(role: Path, capsys) -> None:
    """A STATE whose three moved sections carry pointer stubs, with all three bodies IN the archive.

    Built by the VERB, not by hand: three `--move` calls, exactly the sequence that produced the
    measured 21-stub accumulation. A fixture that fabricated the stubs would certify a stub shape
    the tool does not author (the reported trap: a fixture that INVENTS a field).
    """
    module = load_module()
    state = role / "STATE.md"
    state.write_text("# state\n\n## now\n\nCURRENT-SECTION\n\n" + "".join(
        f"## {heading}\n\nBODY-{index}-" + ("x" * 900) + "\n\n"
        for index, heading in enumerate(MOVED_HEADINGS, start=1)), encoding="utf-8")
    for heading in MOVED_HEADINGS:
        code = module.main(["--state-dir", str(role), "--defaults", str(DEFAULTS),
                            "--topic", "agctl", "--move", f"state:{heading}"])
        assert code == 0, f"could not move {heading}: exit {code}"
    # The three `--move` receipts are stdout this fixture CONSUMED, not output under test: a caller
    # that left them in the capture would make the next `run()` parse three JSON documents as one.
    capsys.readouterr()


def test_release_removes_provably_archived_stubs_and_keeps_every_body(tmp_path, capsys):
    """THE ORACLE (CTL-153): three moved sections, one `--release`, and the stubs are GONE —
    with every body still in the archive and the geometry report CLEAN afterwards.

    The witness is the ABSENCE OF STUBS, not their size: a fix that only shrank the pointer text
    would pass a byte count and still grow forever (the ticket's own warning).
    """
    module = load_module()
    role = make_role(tmp_path)
    released_state(role, capsys)
    state, archive = role / "STATE.md", role / "STATE-archive.md"
    before_state = state.read_text(encoding="utf-8")
    assert len(pointer_lines(before_state)) == len(MOVED_HEADINGS), \
        "the fixture must carry one pointer per moved section before the release"
    assert archive_bodies(archive.read_text(encoding="utf-8")) == list(MOVED_HEADINGS)

    code, body, err = run(module, capsys, role, "--topic", "agctl", "--release")
    assert code == 0, (code, err)
    # (1) NO pointer lines remain, and the headings that framed them went with them — a stub whose
    # heading stayed would be a section with no body and no pointer, i.e. still a lie in the file.
    after_state = state.read_text(encoding="utf-8")
    assert pointer_lines(after_state) == [], f"pointer stubs survived the release: {after_state[-2000:]}"
    for heading in MOVED_HEADINGS:
        assert f"## {heading}" not in after_state, f"the released stub's heading {heading!r} stayed"
    assert "CURRENT-SECTION" in after_state, "the release took a section it had not been asked about"
    # (2) EVERY body is still in the archive, byte for byte — the positive control still holds.
    for index in range(1, len(MOVED_HEADINGS) + 1):
        assert f"BODY-{index}-" in archive.read_text(encoding="utf-8"), \
            f"BODY-{index} vanished from the archive: the release deleted the only copy"
    # (3) The geometry report after the release is CLEAN: nothing left pointing at an archive.
    assert body["released"], body
    assert body["remaining_stubs"] == [], body
    assert body["after_files"]["state"]["bytes"] < len(before_state.encode()), body["after_files"]
    code, plan_body, plan_err = run(module, capsys, role, "--topic", "agctl", "--plan-only")
    assert code == 0, plan_err
    # --plan-only is a report; with no --move there is nothing to plan, and the file it reports on
    # is the released one. The CLEAN claim is that a second release finds nothing to do.
    code, second, second_err = run(module, capsys, role, "--topic", "agctl", "--release")
    assert code == 0, second_err
    assert second["released"] == [], "a second release found stubs: the first release did not release"


def test_release_refuses_a_stub_whose_body_is_not_in_the_archive(tmp_path, capsys):
    """A stub with NO archive body is a REFUSAL, not a deletion: nothing can prove the text is
    kept elsewhere, so removing the pointer would delete the only route to it. The operator's rule
    (DECISION-2026-12-22): the tool acts mechanically ONLY where obsolescence is PROVABLE.

    The whole call changes NOTHING — plan-then-apply is the same contract `--move` holds, so a
    refusal cannot leave half the stubs released."""
    module = load_module()
    role = make_role(tmp_path)
    released_state(role, capsys)
    state = role / "STATE.md"
    # Author a stub whose body the archive does NOT hold: the shape a hand-edited or partially
    # archived STATE carries. Written through the file, because `--move` always archives.
    broken = "UNARCHIVED-HEADING"
    state.write_text(state.read_text(encoding="utf-8")
                     + f"\n## {broken}\n\nPointer: moved to STATE-archive.md by ctl persistence at "
                       "2026-12-22T20:00Z (900 B, exact text there; resume-read.sh does not read "
                       "that archive - open it for this section)\n", encoding="utf-8")
    paths = [state, role / "STATE-archive.md", role / "plan.yaml"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role, "--topic", "agctl", "--release")
    assert code == 2, (code, err)
    assert broken in err, f"the refusal must NAME the section it could not prove: {err}"
    assert "archive" in err.lower(), f"the refusal must name the missing positive control: {err}"
    assert tree_bytes(*paths) == before, "a refusal released some stubs anyway"


def test_release_preview_writes_nothing(tmp_path, capsys):
    """`--release --plan-only` names what WOULD go and writes nothing — the preview form every
    disposition in this verb offers, so a controller can see the relief before taking it."""
    module = load_module()
    role = make_role(tmp_path)
    released_state(role, capsys)
    paths = [role / "STATE.md", role / "STATE-archive.md", role / "plan.yaml", role / "HANDOFF.md"]
    before = tree_bytes(*paths)
    code, body, err = run(module, capsys, role, "--topic", "agctl", "--release", "--plan-only")
    assert code == 0, err
    assert body["plan_only"] is True, body
    assert sorted(body["released"]) == sorted(MOVED_HEADINGS), \
        f"the preview must name every provable stub: {body['released']}"
    # THE PREVIEW REPORTS THE STATE THE CALL WOULD LEAVE, not the one it found: `remaining_stubs`
    # measured against the unmodified file named all three released stubs as remaining, which reads
    # as a failed release and is the one way a preview can lie while writing nothing.
    assert body["remaining_stubs"] == [], \
        f"the preview reported {body['remaining_stubs']} as still stubs after its own release"
    state_bytes = len((role / "STATE.md").read_bytes())
    assert body["after_files"]["state"]["bytes"] < state_bytes, \
        f"the preview's after-geometry still measures the pre-release file: {body['after_files']}"
    assert tree_bytes(*paths) == before, "a release preview changed a byte"
