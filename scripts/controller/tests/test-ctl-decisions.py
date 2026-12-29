#!/usr/bin/env python3
"""``ctl decisions`` — the decision file's life cycle (AGC-60).

WHY THESE WITNESSES EXIST. `ctl compact` rotates STATE.md by whole section and refuses to rotate a
section that declares a decision, which makes DECISIONS.md the one persistence file the tool
deliberately will not touch — so before this verb it was the one file with no lifecycle, read by
resume-read.sh in HEAD mode (a file past its cap loses the OLDEST entry's tail). The operator's two
constraints shape every test here:

  * the CONTROLLER decides, the VERB executes — `archive <ID>` rotates one named retire-class entry
    and `fold <ID> --rule-file PATH` folds one named fold-candidate entry to the controller-supplied
    rule plus a pointer; no form of either picks its own entrants or authors the rule text;
  * the cap is ADVISORY — a byte count is a measurement beside the dispositions, never a reason.

THE SINGLE MOST IMPORTANT WITNESS is `test_a_keep_entry_is_untouched_byte_for_byte`: DEC-001 §3.2
says age is never a removal reason, so the verb must be physically unable to shrink or drop a
still-binding entry, and a test that only asserted "the run succeeded" would not show that. Folding
must never touch a keep entry either (`test_fold_leaves_every_other_entry_byte_identical`).

SEAMS. Every path is injected (a fixture directory, `--decisions NAME`, `--repo DIR`) and the
tracked-path predicate is injectable, because a witness that hard-codes the repository's real
DECISIONS.md judges that file instead of the mechanism — its mutant survives while it stays green.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
DECISIONS_SCRIPT = Path(os.environ.get("CTL_DECISIONS_SCRIPT") or (HERE.parent / "ctl-decisions.py"))
DEFAULTS = HERE.parent / ".env.controller"
HYGIENE = HERE.parent / "ctl-hygiene.sh"
RESUME_READ = HERE.parent / "resume-read.sh"

# Three entries, newest first, the shape the file convention uses. DEC-002 has retired ITSELF by an
# `implemented-in:` LINE while its `status:` still says binding — the commonest real shape, and the
# one a parser that keeps a single field gets wrong.
LIVE = (
    "# Decisions (binding until revoked or changed)\n"
    "\n"
    "## DEC-003 newest, still binding\n"
    "status: binding\n"
    "2026-12-16\n"
    "LIVE-RULE-THREE: the cap is advisory and a controller may keep more.\n"
    "## DEC-002 implemented in the reader\n"
    "status: binding\n"
    "implemented-in: scripts/controller/resume-read.sh\n"
    "ARCHIVED-RULE-TEXT: decisions are read whole, in head mode.\n"
    "## DEC-001 old, still binding\n"
    "status: binding\n"
    "2020-01-01\n"
    "LIVE-RULE-ONE: a still-binding decision stays where it is.\n"
)

# An entry that names a TRACKED path and has NOT retired: the fold case, which the verb must not
# act on at all (report only).
FOLD = (
    "# Decisions\n"
    "\n"
    "## DEC-004 folded into a product doc\n"
    "status: binding\n"
    "2026-12-10\n"
    "The rule now lives in scripts/controller/docs/DESIGN-GUIDE.md, see the modes section.\n"
)

# Two retired entries and one keep, for the pointer-across-two-rotations witness.
TWO_RETIRED = (
    "# Decisions\n"
    "\n"
    "## DEC-008 done\n"
    "status: revoked\n"
    "RULE-EIGHT\n"
    "## DEC-007 done too\n"
    "implemented-in: scripts/controller/ctl\n"
    "RULE-SEVEN\n"
    "## DEC-006 still binding\n"
    "status: binding\n"
    "RULE-SIX\n"
)


def load_module():
    spec = importlib.util.spec_from_file_location("ctl_decisions_under_test", DECISIONS_SCRIPT)
    assert spec is not None and spec.loader is not None, DECISIONS_SCRIPT
    module = importlib.util.module_from_spec(spec)
    # The production contract, mirrored: register BEFORE executing. ctl-decisions.py loads
    # ctl-compact.py by path, which publishes itself under SHARED_MODULE_NAME during import.
    sys.modules["ctl_decisions_under_test"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def decisions():
    return load_module()


def write_state(tmp_path: Path, text: str, name: str = "state") -> tuple[Path, Path]:
    """(state dir, live decisions file) holding `text`; `name` keeps loop cases apart."""
    state = tmp_path / name
    state.mkdir(parents=True, exist_ok=True)
    live = state / "DECISIONS.md"
    live.write_text(text, encoding="utf-8")
    return state, live


def digest(path: Path) -> str | None:
    """Content digest, or None for a file that does not exist (so 'absent' is its own state)."""
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entry_text(module, text: str, entry_id: str) -> str:
    """The exact bytes of one entry, from the module's own parser (not a test-local copy)."""
    matches = [entry.text for entry in module.parse_entries(text) if entry.id == entry_id]
    assert len(matches) == 1, f"{entry_id} is not exactly one entry in the fixture"
    return matches[0]


def dispositions(report: dict) -> dict[str, str]:
    return {row["id"]: row["disposition"] for row in report["entries"]}


# ── the report: dispositions from the entry's own lines, never from age or the cap ──────────────
def test_every_entry_is_classified_from_its_own_lines(decisions, tmp_path):
    """`implemented-in:` beats `status: binding`, the old entry stays, and nothing else moves.

    The three dispositions in one report, so a classifier that collapses `status` and the retire
    KEY LINE into one field fails here: DEC-002's status is `binding` and its disposition is
    `retire`, which a single-field parser cannot express.
    """
    state, live = write_state(tmp_path, LIVE)
    report = decisions.report(live, 4000, tracked=lambda path: False)
    assert dispositions(report) == {"DEC-003": "keep", "DEC-002": "retire", "DEC-001": "keep"}
    assert report["counts"] == {"retire": 1, "fold-candidate": 0, "folded": 0, "keep": 2}
    assert report["retire_ids"] == ["DEC-002"]
    # The retire reason names the id the controller may rotate, i.e. the verb's own argument.
    retire = next(row for row in report["entries"] if row["id"] == "DEC-002")
    assert "implemented-in" in retire["reason"] and "DEC-002" in retire["reason"]


def test_an_old_entry_is_keep_and_the_reason_says_age_is_never_a_reason(decisions, tmp_path):
    """DEC-001 §3.2: age alone is never a removal reason — a 2020 entry still binding is KEEP."""
    state, live = write_state(tmp_path, LIVE)
    report = decisions.report(live, 4000, tracked=lambda path: False)
    old = next(row for row in report["entries"] if row["id"] == "DEC-001")
    assert old["disposition"] == "keep"
    assert old["date"] == "2020-01-01", "the parser must still see the date; it just may not retire on it"
    assert "age alone is never a reason" in old["reason"]


def test_a_tracked_path_in_the_body_is_a_fold_candidate_and_report_only(decisions, tmp_path):
    """The fold case is REPORTED, and `archive` refuses it: folding is the controller's judgement."""
    state, live = write_state(tmp_path, FOLD)
    report = decisions.report(live, 4000,
                              tracked=lambda path: path == "scripts/controller/docs/DESIGN-GUIDE.md")
    assert dispositions(report) == {"DEC-004": "fold-candidate"}
    row = report["entries"][0]
    assert "scripts/controller/docs/DESIGN-GUIDE.md" in row["reason"]


def test_a_tracked_path_is_detected_from_a_real_git_ls_files(decisions, tmp_path):
    """The injected predicate is a SEAM; this witness exercises the real `git ls-files` behind it."""
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "rule.md").write_text("the rule\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, timeout=60)
    subprocess.run(["git", "-C", str(repo), "add", "docs/rule.md"], check=True, timeout=60)
    decisions_file = repo / "DECISIONS.md"
    decisions_file.write_text(
        "## DEC-009 lives in a doc\nstatus: binding\nSee docs/rule.md for the wording.\n",
        encoding="utf-8")
    report = decisions.report(decisions_file, 4000, repo=repo)
    assert dispositions(report) == {"DEC-009": "fold-candidate"}
    assert report["fold_source"].startswith("git ls-files at"), report["fold_source"]


def test_no_repository_is_reported_as_unavailable_not_as_evidence_of_keep(decisions, tmp_path):
    """Absence-for-emptiness: "keep" because nothing is tracked is a DIFFERENT claim from
    "keep" because fold detection could not run, and the report must not fold the two together."""
    state, live = write_state(tmp_path, FOLD)
    report = decisions.report(live, 4000)
    assert dispositions(report) == {"DEC-004": "keep"}
    assert report["fold_source"].startswith("unavailable: no git repository contains"), \
        report["fold_source"]


def test_an_absent_decision_file_is_empty_not_an_error(decisions, tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    report = decisions.report(state / "DECISIONS.md", 4000)
    assert report["present"] is False and report["entries"] == []
    assert report["counts"] == {"retire": 0, "fold-candidate": 0, "folded": 0, "keep": 0}
    assert report["folded_ids"] == []
    assert report["error"] is None


def test_the_cap_is_a_measurement_beside_the_dispositions_never_a_disposition(decisions, tmp_path):
    """A file FAR over its advisory cap yields exactly the same dispositions as a small one.

    This is the "do not build a size-triggered pruner" witness at the report level: if any rule ever
    reads the byte count into a disposition, the over-cap file stops agreeing with the small one.
    """
    state, live = write_state(tmp_path, LIVE)
    small = dispositions(decisions.report(live, 4000, tracked=lambda path: False))
    padded = LIVE.replace("LIVE-RULE-ONE: a still-binding decision stays where it is.\n",
                          "LIVE-RULE-ONE: a still-binding decision stays where it is.\n"
                          + ("P" * 6000) + "\n")
    live.write_text(padded, encoding="utf-8")
    big = decisions.report(live, 4000, tracked=lambda path: False)
    assert big["bytes"] > 4000 and big["within_cap"] is False
    assert dispositions(big) == small, "the cap changed a disposition"
    assert "SYMPTOM" in big["advisory"]


def test_the_report_writes_nothing_it_reads(decisions, tmp_path):
    state, live = write_state(tmp_path, LIVE)
    archive = state / "DECISIONS-archive.md"
    before = (live.read_bytes(), live.stat().st_mtime_ns, digest(archive))
    decisions.report(live, 4000, tracked=lambda path: False)
    decisions.report(live, 4000, tracked=lambda path: False)
    after = (live.read_bytes(), live.stat().st_mtime_ns, digest(archive))
    assert after == before, "the report touched the tree"
    assert not archive.exists(), "a report-only call created the archive"


# ── the edit form: one named entry, whole, with a pointer ───────────────────────────────────────
def test_a_retired_entry_rotates_whole_into_the_archive_and_a_pointer_names_it(decisions, tmp_path):
    """ORACLE 1: the archive holds the entry's EXACT bytes, the live file no longer does, and the
    first line of the live file is a pointer naming the archive and the moved id."""
    state, live = write_state(tmp_path, LIVE)
    archive = state / "DECISIONS-archive.md"
    exact = entry_text(decisions, LIVE, "DEC-002")
    result = decisions.archive_entry(live, archive, "DEC-002", tracked=lambda path: False)
    assert result["entry"] == "DEC-002" and result["disposition"] == "retire"
    assert result["bytes"] == len(exact.encode()), "the receipt's byte count is not the entry's"
    archive_text = archive.read_text(encoding="utf-8")
    assert exact in archive_text, "the archive does not hold the entry's exact text"
    live_text = live.read_text(encoding="utf-8")
    assert exact not in live_text, "the live file still contains the rotated entry"
    first = live_text.splitlines()[0]
    assert first.startswith("# Decisions above this line were rotated to DECISIONS-archive.md by "
                            "ctl decisions at "), first
    assert "Moved: DEC-002." in first, first
    # The archive says what rotated it and that a successor does not read it, mirroring STATE's
    # archive header convention.
    assert "Rotated out of DECISIONS.md by ctl decisions at " in archive_text
    assert "resume-read.sh does not print this archive" in archive_text


def test_a_keep_entry_is_untouched_byte_for_byte(decisions, tmp_path):
    """ORACLE 2 and the DEC-001 guarantee: whatever happens to a neighbour, a still-binding entry
    keeps its exact bytes. Age, size and proximity to a retirement are none of them a reason."""
    state, live = write_state(tmp_path, LIVE)
    archive = state / "DECISIONS-archive.md"
    three = entry_text(decisions, LIVE, "DEC-003")
    one = entry_text(decisions, LIVE, "DEC-001")
    decisions.archive_entry(live, archive, "DEC-002", tracked=lambda path: False)
    live_text = live.read_text(encoding="utf-8")
    assert three in live_text, "a keep entry lost bytes next to the rotation"
    assert one in live_text, "a keep entry lost bytes next to the rotation"
    for marker in ("LIVE-RULE-THREE", "LIVE-RULE-ONE"):
        assert marker in live_text, marker
        assert marker not in archive.read_text(encoding="utf-8"), marker


def test_every_refusal_leaves_both_files_byte_identical(decisions, tmp_path):
    """ORACLE 4 (and the report-only guarantee): a refusal changes NOTHING, in either file.

    Four shapes, each refused for its own reason — an id the file does not hold, a keep entry, a
    fold candidate, and an id that appears twice (where rotating one would leave the other looking
    like the record).
    """
    cases = [
        (LIVE, "DEC-999", "no entry"),
        (LIVE, "DEC-003", "not retire-class"),
        (FOLD, "DEC-004", "not retire-class"),
        (TWO_RETIRED + "## DEC-006 still binding\nstatus: binding\nRULE-SIX-AGAIN\n", "DEC-006",
         "appears 2 times"),
    ]
    for index, (text, entry_id, message) in enumerate(cases):
        state, live = write_state(tmp_path, text, name=f"case{index}")
        archive = state / "DECISIONS-archive.md"
        before = (digest(live), digest(archive))
        with pytest.raises(decisions.Refusal, match=message):
            decisions.archive_entry(live, archive, entry_id,
                                    tracked=lambda path: False)
        assert (digest(live), digest(archive)) == before, f"{entry_id}: a refusal wrote a file"


def test_the_last_remaining_entry_is_refused_rather_than_emptying_the_file(decisions, tmp_path):
    """ORACLE 5: a live file with no entry reads as 'none were ever made', which is a lie about the
    record, so the rotation is refused instead."""
    state, live = write_state(tmp_path, "# Decisions\n\n## DEC-005 done\nstatus: revoked\nRULE-FIVE\n")
    archive = state / "DECISIONS-archive.md"
    before = (digest(live), digest(archive))
    with pytest.raises(decisions.Refusal, match="only entry"):
        decisions.archive_entry(live, archive, "DEC-005", tracked=lambda path: False)
    assert (digest(live), digest(archive)) == before
    assert not archive.exists()


def test_the_pointer_stays_one_line_and_carries_the_moved_ids(decisions, tmp_path):
    """Two rotations leave ONE pointer line naming both ids — the live file is read by every
    successor, so a stacked list of pointers would be paid for on every read."""
    state, live = write_state(tmp_path, TWO_RETIRED)
    archive = state / "DECISIONS-archive.md"
    decisions.archive_entry(live, archive, "DEC-008", tracked=lambda path: False)
    decisions.archive_entry(live, archive, "DEC-007", tracked=lambda path: False)
    live_text = live.read_text(encoding="utf-8")
    assert live_text.count("# Decisions above this line") == 1, live_text
    first = live_text.splitlines()[0]
    assert "Moved: DEC-008, DEC-007." in first, first
    assert "RULE-SIX" in live_text, "the third, still-binding entry left the live file"
    assert "RULE-SIX" not in archive.read_text(encoding="utf-8")


def test_a_second_rotation_appends_to_the_archive_rather_than_replacing_it(decisions, tmp_path):
    state, live = write_state(tmp_path, TWO_RETIRED)
    archive = state / "DECISIONS-archive.md"
    first = entry_text(decisions, TWO_RETIRED, "DEC-008")
    second = entry_text(decisions, TWO_RETIRED, "DEC-007")
    decisions.archive_entry(live, archive, "DEC-008", tracked=lambda path: False)
    decisions.archive_entry(live, archive, "DEC-007", tracked=lambda path: False)
    archive_text = archive.read_text(encoding="utf-8")
    assert first in archive_text and second in archive_text, archive_text
    assert archive_text.index(first) < archive_text.index(second), "the archive is not in order"


# ── CTL-241: `fold <ID> --rule-file PATH` shrinks ONE fold-candidate to rule + pointer ─────────
# Two-entry fixture: DEC-004 names a tracked path (fold-candidate) and DEC-001 is a keep.
FOLD_WITH_NEIGHBOUR = (
    "# Decisions\n"
    "\n"
    "## DEC-004 folded into a product doc\n"
    "status: binding\n"
    "2026-12-10\n"
    "The rule now lives in scripts/controller/docs/DESIGN-GUIDE.md, see the modes section.\n"
    "## DEC-001 old, still binding\n"
    "status: binding\n"
    "2020-01-01\n"
    "LIVE-RULE-ONE: a still-binding decision stays where it is.\n"
)
TRACKED_DOC = "scripts/controller/docs/DESIGN-GUIDE.md"
SHORT_RULE = "The rule lives in docs/DESIGN-GUIDE.md; read the modes section there.\n"


def tracked_doc(path: str) -> bool:
    return path == TRACKED_DOC


def test_fold_happy_path_keeps_rule_and_pointer_and_archives_the_full_original(decisions, tmp_path):
    """ORACLE 1 (CTL-241): the live entry becomes heading + metadata + the controller's rule + a
    fold pointer; DECISIONS-archive.md holds the ORIGINAL entry's exact bytes; `show` reports it
    `folded` (never fold-candidate again) and `folded_ids` names it."""
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    archive = state / "DECISIONS-archive.md"
    original = entry_text(decisions, FOLD_WITH_NEIGHBOUR, "DEC-004")
    result = decisions.fold_entry(live, archive, "DEC-004", SHORT_RULE, tracked=tracked_doc)
    assert result["entry"] == "DEC-004" and result["disposition"] == "fold-candidate"
    assert result["bytes_before"] == len(original.encode())
    archive_text = archive.read_text(encoding="utf-8")
    assert original in archive_text, "the archive does not hold the entry's exact original text"
    assert "Rotated out of DECISIONS.md by ctl decisions at " in archive_text
    live_text = live.read_text(encoding="utf-8")
    assert original not in live_text, "the full original is still in the live file"
    assert "## DEC-004 folded into a product doc\n" in live_text
    assert "status: binding\n" in live_text and "2026-12-10\n" in live_text
    assert SHORT_RULE.rstrip("\n") in live_text
    assert "Pointer: folded to DECISIONS-archive.md by ctl decisions at " in live_text
    assert "the exact original entry text is in DECISIONS-archive.md" in live_text
    report = decisions.report(live, 4000, tracked=tracked_doc)
    assert dispositions(report) == {"DEC-004": "folded", "DEC-001": "keep"}
    assert report["counts"] == {"retire": 0, "fold-candidate": 0, "folded": 1, "keep": 1}
    assert report["folded_ids"] == ["DEC-004"]


def test_fold_leaves_every_other_entry_byte_identical(decisions, tmp_path):
    """The DEC-001 guarantee extends to folding: a keep neighbour keeps its exact bytes and the
    archive never receives it."""
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    archive = state / "DECISIONS-archive.md"
    one = entry_text(decisions, FOLD_WITH_NEIGHBOUR, "DEC-001")
    decisions.fold_entry(live, archive, "DEC-004", SHORT_RULE, tracked=tracked_doc)
    live_text = live.read_text(encoding="utf-8")
    assert one in live_text, "a keep entry lost bytes next to the fold"
    assert "LIVE-RULE-ONE" not in archive.read_text(encoding="utf-8")


def test_fold_refusals_leave_both_files_byte_identical(decisions, tmp_path):
    """Every refusal shape names its own reason and touches NOTHING: keep entry, unknown id,
    duplicate id, retire entry, the only entry, empty rule, a rule that carries an entry heading
    or a fold pointer."""
    duplicate = FOLD_WITH_NEIGHBOUR + "## DEC-004 folded into a product doc\nstatus: binding\nSee " \
        + TRACKED_DOC + "\n"
    cases = [
        (FOLD_WITH_NEIGHBOUR, "DEC-001", SHORT_RULE, "not fold-candidate", tracked_doc),
        (FOLD_WITH_NEIGHBOUR, "DEC-999", SHORT_RULE, "no entry", tracked_doc),
        (duplicate, "DEC-004", SHORT_RULE, "appears 2 times", tracked_doc),
        (FOLD, "DEC-004", SHORT_RULE, "only entry", tracked_doc),
        (LIVE, "DEC-002", SHORT_RULE, "retire-class", tracked_doc),
        (FOLD_WITH_NEIGHBOUR, "DEC-004", "   \n\n", "empty", tracked_doc),
        (FOLD_WITH_NEIGHBOUR, "DEC-004", "## DEC-009 sneaked in\nbody\n", "entry heading", tracked_doc),
        (FOLD_WITH_NEIGHBOUR, "DEC-004",
         "rule\nPointer: folded to DECISIONS-archive.md by ctl decisions at T (the exact original "
         "entry text is in DECISIONS-archive.md; resume-read.sh does not print the archive).\n",
         "already carries a fold pointer", tracked_doc),
    ]
    for index, (text, entry_id, rule, message, predicate) in enumerate(cases):
        state, live = write_state(tmp_path, text, name=f"foldcase{index}")
        archive = state / "DECISIONS-archive.md"
        before = (digest(live), digest(archive))
        with pytest.raises(decisions.Refusal, match=message):
            decisions.fold_entry(live, archive, entry_id, rule, tracked=predicate)
        assert (digest(live), digest(archive)) == before, f"{entry_id}: a refusal wrote a file"
        assert not archive.exists()


def test_fold_refuses_a_keep_entry_by_name_and_leaves_it_untouched(decisions, tmp_path):
    """`keep` is explicitly REFUSED: folding is only for a fold-candidate."""
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    archive = state / "DECISIONS-archive.md"
    before = digest(live)
    with pytest.raises(decisions.Refusal, match="DEC-001 is not fold-candidate"):
        decisions.fold_entry(live, archive, "DEC-001", SHORT_RULE, tracked=tracked_doc)
    assert digest(live) == before and not archive.exists()


def test_a_folded_entry_is_not_archivable_and_a_second_fold_is_refused(decisions, tmp_path):
    """Folding is not retiring: after a fold the entry classifies `folded`, `archive` REFUSES it
    (not retire-class), and a second `fold` refuses already-folded; both refusals touch neither
    file."""
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    archive = state / "DECISIONS-archive.md"
    decisions.fold_entry(live, archive, "DEC-004", SHORT_RULE, tracked=tracked_doc)
    before = (digest(live), digest(archive))
    with pytest.raises(decisions.Refusal, match="not retire-class"):
        decisions.archive_entry(live, archive, "DEC-004", tracked=tracked_doc)
    with pytest.raises(decisions.Refusal, match="already folded"):
        decisions.fold_entry(live, archive, "DEC-004", SHORT_RULE, tracked=tracked_doc)
    assert (digest(live), digest(archive)) == before
    assert "The rule now lives in " + TRACKED_DOC not in live.read_text(encoding="utf-8")


def test_a_fold_with_a_front_matter_block_keeps_the_block_first(decisions, tmp_path):
    """CTL-233(5) shape: a file with a DECISIONS front-matter block keeps the block as its first
    bytes and the folded entry after it; the archive never receives block bytes."""
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    archive = state / "DECISIONS-archive.md"
    decisions.declare_front_matter(live, "descending")
    block = decisions.render_decisions_front_matter("descending")
    original = entry_text(decisions, FOLD_WITH_NEIGHBOUR, "DEC-004")
    decisions.fold_entry(live, archive, "DEC-004", SHORT_RULE, tracked=tracked_doc)
    live_text = live.read_text(encoding="utf-8")
    assert live_text.startswith(block + "\n"), live_text[:200]
    assert "Pointer: folded to DECISIONS-archive.md" in live_text
    fm = decisions.parse_front_matter(live_text)
    assert fm["present"] is True and fm["raw"]["decisions-order"] == "descending"
    assert original in archive.read_text(encoding="utf-8")
    assert "front-matter" not in archive.read_text(encoding="utf-8")


def git_tracked_repo(root: Path, paths: tuple[str, ...] = (TRACKED_DOC,)) -> Path:
    """A temporary git repo tracking `paths`: the CLI's tracked-path check needs a real `git ls-files`."""
    repo = root / "docrepo"
    for relative in paths:
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("the doc\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, timeout=60)
    subprocess.run(["git", "-C", str(repo), "add", *paths], check=True, timeout=60)
    return repo


def test_the_cli_fold_form_folds_one_named_entry_from_a_rule_file(decisions, tmp_path):
    """CLI: `fold DEC-004 --state-dir DIR --rule-file PATH` (and `-` for stdin); the rule comes by
    FILE, never as argv text; bare `fold` without an id is refused; empty rule file is refused."""
    repo = git_tracked_repo(tmp_path)
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    rule_file = tmp_path / "rule.txt"
    rule_file.write_text(SHORT_RULE, encoding="utf-8")
    completed = run_cli("fold", "DEC-004", "--state-dir", str(state), "--repo", str(repo),
                        "--rule-file", str(rule_file), "--defaults", str(DEFAULTS))
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["schema"] == "agctl-decisions-fold-plan/1"
    assert payload["entry"] == "DEC-004" and payload["disposition"] == "fold-candidate"
    assert SHORT_RULE.rstrip("\n") in live.read_text(encoding="utf-8")
    # bare fold without an id -> refused, nothing written
    state2, live2 = write_state(tmp_path, FOLD_WITH_NEIGHBOUR, name="bare")
    before = digest(live2)
    refused = run_cli("fold", "--state-dir", str(state2), "--repo", str(repo),
                      "--rule-file", str(rule_file), "--defaults", str(DEFAULTS))
    assert refused.returncode == 2 and "fold needs the entry id" in refused.stderr
    assert digest(live2) == before and not (state2 / "DECISIONS-archive.md").exists()
    # empty rule file -> refused
    empty = tmp_path / "empty-rule.txt"
    empty.write_text(" \n", encoding="utf-8")
    refused = run_cli("fold", "DEC-004", "--state-dir", str(state2), "--repo", str(repo),
                      "--rule-file", str(empty), "--defaults", str(DEFAULTS))
    assert refused.returncode == 2 and "empty" in refused.stderr
    assert digest(live2) == before
    # a name that leaves the state dir is refused by the same containment guard
    escaped = run_cli("fold", "DEC-004", "--state-dir", str(state2), "--repo", str(repo),
                      "--archive", "../escape.md", "--rule-file", str(rule_file),
                      "--defaults", str(DEFAULTS))
    assert escaped.returncode == 2 and "NOT inside the state directory" in escaped.stderr
    assert digest(live2) == before and not (tmp_path / "escape.md").exists()
    # a missing rule file is refused
    missing = run_cli("fold", "DEC-004", "--state-dir", str(state2), "--repo", str(repo),
                      "--rule-file", str(tmp_path / "nope.txt"), "--defaults", str(DEFAULTS))
    assert missing.returncode == 2 and "rule file does not exist" in missing.stderr
    assert digest(live2) == before


def test_the_cli_fold_form_accepts_stdin_as_the_rule(decisions, tmp_path):
    """`--rule-file -` reads the controller-supplied rule from stdin, never from argv."""
    repo = git_tracked_repo(tmp_path)
    state, live = write_state(tmp_path, FOLD_WITH_NEIGHBOUR)
    completed = subprocess.run(
        [sys.executable, str(DECISIONS_SCRIPT), "fold", "DEC-004", "--state-dir", str(state),
         "--repo", str(repo), "--rule-file", "-", "--defaults", str(DEFAULTS)],
        input=SHORT_RULE, capture_output=True, text=True, timeout=120)
    assert completed.returncode == 0, completed.stderr
    assert SHORT_RULE.rstrip("\n") in live.read_text(encoding="utf-8")


def test_the_fold_candidate_reason_names_the_fold_verb(decisions, tmp_path):
    """CTL-241(3): the fold-candidate reason names the verb that shrinks it."""
    state, live = write_state(tmp_path, FOLD)
    report = decisions.report(live, 4000, tracked=tracked_doc)
    row = report["entries"][0]
    assert row["disposition"] == "fold-candidate"
    assert "ctl decisions fold DEC-004" in row["reason"], row["reason"]
    assert "--rule-file" in row["reason"], row["reason"]


def test_fold_carries_the_real_markdown_status_and_date_metadata(decisions, tmp_path):
    """A real DECISIONS file's metadata is `- **status:** binding (operator …) · **date:** …`; a
    folded entry keeps those lines so the file shape and the hygiene D2 date survive the fold."""
    text = (
        "# DECISIONS\n\n"
        "## DEC-015 — auto-compact is DISABLED in every harness config\n"
        "- **status:** binding (operator 2026-12-25) · **date:** 2026-12-25\n"
        "- **Rules:** see docs/design/x.md\n\n"
        "## DEC-018 — DB rejected for now\n"
        "- **status:** binding (operator 2026-12-25) · **date:** 2026-12-25\n"
        "- **Rule:** docs/design/x.md\n"
    )
    state, live = write_state(tmp_path, text)
    archive = state / "DECISIONS-archive.md"
    decisions.fold_entry(live, archive, "DEC-015", "The shortened rule.\n",
                         tracked=lambda path: path == "docs/design/x.md")
    live_text = live.read_text(encoding="utf-8")
    folded = next(e for e in decisions.parse_entries(live_text) if e.id == "DEC-015")
    assert folded.date == "2026-12-25", folded.text
    assert "- **status:** binding (operator 2026-12-25) · **date:** 2026-12-25\n" in folded.text, \
        folded.text
    assert "\nThe shortened rule.\n" in folded.text
    assert "Pointer: folded to DECISIONS-archive.md by ctl decisions at " in folded.text
    neighbour = next(e for e in decisions.parse_entries(live_text) if e.id == "DEC-018")
    assert neighbour.text == entry_text(decisions, text, "DEC-018")


# ── the CLI: the read form writes nothing, the edit form needs an id, the names stay contained ──
def run_cli(*argv: str, session: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(DECISIONS_SCRIPT), *argv],
                          capture_output=True, text=True, timeout=120, env=session)


def test_the_read_form_prints_the_same_report_and_writes_nothing(decisions, tmp_path):
    state, live = write_state(tmp_path, LIVE)
    archive = state / "DECISIONS-archive.md"
    before = (digest(live), live.stat().st_mtime_ns, digest(archive))
    completed = run_cli("--state-dir", str(state), "--defaults", str(DEFAULTS))
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["schema"] == "agctl-decisions/1"
    assert payload["archive_path"] == str(archive.resolve()), payload["archive_path"]
    in_process = decisions.report(live, decisions.read_decision_cap(DEFAULTS),
                                  tracked=lambda path: False)
    assert payload["entries"] == in_process["entries"], "the verb and the report disagree"
    assert payload["cap"] == decisions.read_decision_cap(DEFAULTS)
    after = (digest(live), live.stat().st_mtime_ns, digest(archive))
    assert after == before, "the read form wrote something"
    assert not archive.exists()


def test_the_cli_archive_form_rotates_one_named_entry(decisions, tmp_path):
    state, live = write_state(tmp_path, LIVE)
    exact = entry_text(decisions, LIVE, "DEC-002")
    completed = run_cli("archive", "DEC-002", "--state-dir", str(state),
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["entry"] == "DEC-002" and payload["moved"] == ["DEC-002"]
    assert exact in (state / "DECISIONS-archive.md").read_text(encoding="utf-8")
    assert exact not in live.read_text(encoding="utf-8")


def test_a_bare_archive_is_refused_and_the_verb_never_picks_the_entry(decisions, tmp_path):
    """No `archive` without an id: the controller decides WHICH entry retires."""
    state, live = write_state(tmp_path, LIVE)
    before = digest(live)
    completed = run_cli("archive", "--state-dir", str(state), "--defaults", str(DEFAULTS))
    assert completed.returncode == 2, completed.stdout
    assert "archive needs the entry id" in completed.stderr, completed.stderr
    assert digest(live) == before
    assert not (state / "DECISIONS-archive.md").exists()


def test_an_unknown_option_is_refused_by_the_parser_not_answered(decisions, tmp_path):
    """There is no `archive --retired`: a mode that rotated every retired entry would be a pruner
    with a verb's name."""
    state, live = write_state(tmp_path, TWO_RETIRED)
    before = digest(live)
    completed = run_cli("archive", "--retired", "--state-dir", str(state),
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 2, completed.stdout
    assert "--retired" in completed.stderr, completed.stderr
    assert digest(live) == before, "the parser refused but a file changed"
    assert not (state / "DECISIONS-archive.md").exists()


def test_a_name_that_leaves_the_state_dir_is_refused(decisions, tmp_path):
    """The containment guard (mirrored from ctl-compact.py's resolver): a name is a file name."""
    state, live = write_state(tmp_path, LIVE)
    before = digest(live)
    completed = run_cli("show", "--state-dir", str(state), "--archive", "../escape.md",
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 2, completed.stdout
    assert "NOT inside the state directory" in completed.stderr, completed.stderr
    assert digest(live) == before
    assert not (tmp_path / "escape.md").exists()


def test_two_names_that_resolve_to_one_file_are_refused(decisions, tmp_path):
    state, live = write_state(tmp_path, LIVE)
    completed = run_cli("show", "--state-dir", str(state), "--archive", "DECISIONS.md",
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 2, completed.stdout
    assert "both resolve to" in completed.stderr, completed.stderr


def test_an_absent_state_dir_is_refused_before_anything_is_read(decisions, tmp_path):
    completed = run_cli("show", "--state-dir", str(tmp_path / "nowhere"),
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 2, completed.stdout
    assert "not a directory" in completed.stderr, completed.stderr


# ── the cap, the parser and the resume path ────────────────────────────────────────────────────
def test_the_advisory_cap_is_read_from_the_committed_defaults_never_from_a_literal(decisions, tmp_path):
    cap = decisions.read_decision_cap(DEFAULTS)
    assert cap > 0
    assert f"RESUME_READ_CAP_DECISION_FILE={cap}" in DEFAULTS.read_text(encoding="utf-8")
    broken = tmp_path / "defaults"
    broken.write_text("RESUME_READ_CAP_STATE=15000\n", encoding="utf-8")
    with pytest.raises(decisions.Refusal, match="RESUME_READ_CAP_DECISION_FILE"):
        decisions.read_decision_cap(broken)


def test_a_defaults_file_without_the_cap_still_prints_a_report_and_names_the_gap(decisions, tmp_path):
    """ADVISORY: no invented number. The report says which key is missing instead of comparing
    against a value it made up."""
    state, live = write_state(tmp_path, LIVE)
    broken = tmp_path / "defaults"
    broken.write_text("RESUME_READ_CAP_STATE=15000\n", encoding="utf-8")
    completed = run_cli("--state-dir", str(state), "--defaults", str(broken))
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["cap"] is None and payload["within_cap"] is None
    assert "RESUME_READ_CAP_DECISION_FILE" in payload["cap_note"], payload["cap_note"]


def test_the_entry_parser_is_literal_for_literal_the_one_ctl_hygiene_sh_carries(decisions):
    """Two parsers that disagree about what an entry is would report different files as over-share,
    and one tool would rotate text the other calls part of a neighbour. ctl-hygiene.sh's Python
    block owns the original patterns; this asserts the copies are still the same strings."""
    shell = HYGIENE.read_text(encoding="utf-8")
    for pattern in (decisions.ENTRY_HEADING.pattern, decisions.STATUS_LINE.pattern,
                    decisions.KEY_LINE.pattern, decisions.ENTRY_DATE.pattern):
        assert pattern in shell, f"ctl-hygiene.sh no longer carries this pattern: {pattern!r}"
    assert '"revoked", "superseded-by", "implemented-in", "implemented", "done"' in shell, \
        "ctl-hygiene.sh's retired-status vocabulary has drifted from RETIRED_STATUSES"


def test_the_archive_is_not_on_the_resume_path(decisions, tmp_path):
    """ORACLE 7. resume-read.sh is a READER for a successor, and an archive reader would make every
    successor pay for closed decisions forever. Two distinct claims are asserted:

      * the archived ENTRY TEXT is absent from the read (that is what "not on the resume path"
        means for the successor's context);
      * the file's NAME does appear — because the live file's POINTER names it, deliberately, so a
        reader who needs the exact wording knows where it went. Asserting the name's absence would
        fail on the pointer and would have to be satisfied by making the pointer silent.
    """
    state = tmp_path / "state"
    (state / "platform").mkdir(parents=True)
    (state / "platform" / "STATE.md").write_text("STATE-MARKER\n", encoding="utf-8")
    live = state / "platform" / "DECISIONS.md"
    live.write_text(LIVE, encoding="utf-8")
    archive = state / "platform" / "DECISIONS-archive.md"
    decisions.archive_entry(live, archive, "DEC-002", tracked=lambda path: False)
    assert "ARCHIVED-RULE-TEXT" in archive.read_text(encoding="utf-8")
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("RESUME_READ_")}
    environment["RESUME_READ_STATE"] = str(state)
    environment["RESUME_READ_REPO"] = str(state)
    completed = subprocess.run(["bash", str(RESUME_READ), "platform"],
                               capture_output=True, text=True, timeout=180, env=environment)
    assert completed.returncode == 0, completed.stderr
    printed = completed.stdout
    assert "DECISIONS (binding; valid until revoked or changed)" in printed, printed
    assert "ARCHIVED-RULE-TEXT" not in printed, "the archive's text reached the resume path"
    assert "DECISIONS-archive.md" in printed, "the pointer naming the archive did not print"
    assert "LIVE-RULE-ONE" in printed and "LIVE-RULE-THREE" in printed, printed


# ── CTL-233 / DEC-018: the DECISIONS front-matter WRITER (`ctl decisions declare`) ──────────────
def test_declare_adds_the_block_first_and_remove_restores_the_original_bytes(decisions, tmp_path):
    """ORACLE: add is a lossless offset-0 insertion -- the block is the FIRST bytes, the body is
    byte-identical, and `--remove-front-matter` returns the file's sha to the pre-add value."""
    state, live = write_state(tmp_path, LIVE)
    original_sha = digest(live)
    result = decisions.declare_front_matter(live, "descending")
    assert result["action"] == "added" and result["order"] == "descending"
    text = live.read_text(encoding="utf-8")
    assert text.startswith("# ── DECISIONS front-matter (written by ctl; do not edit) "), text[:80]
    fm = decisions.parse_front_matter(text)
    assert fm["present"] is True and fm["title"] == "DECISIONS"
    assert fm["raw"]["decisions-order"] == "descending"
    assert decisions.body_without_front_matter(text) == LIVE, "the original body bytes changed"
    # the reader's first-line check (resume-read.sh `fm_first_line_is_block DECISIONS`) sees it
    first = text.splitlines()[0]
    assert first.startswith("# ── DECISIONS front-matter (written by ctl; do not edit) "), first
    # the block is what the receipt printed, plus one blank line before the original body
    assert text.startswith(decisions.render_decisions_front_matter("descending") + "\n" + LIVE)
    # rollback: --remove-front-matter returns the original bytes exactly (same sha)
    removed = decisions.declare_front_matter(live, remove=True)
    assert removed["action"] == "removed"
    assert digest(live) == original_sha, "remove did not restore the pre-add bytes"
    assert live.read_text(encoding="utf-8") == LIVE


def test_declare_redeclare_flips_only_the_key_line(decisions, tmp_path):
    """Re-declare descending -> ascending: ONLY the decisions-order line changes; header,
    terminator and the body stay byte-identical."""
    state, live = write_state(tmp_path, LIVE)
    decisions.declare_front_matter(live, "descending")
    before = live.read_text(encoding="utf-8")
    asked = decisions.declare_front_matter(live, "ascending")
    assert asked["action"] == "redeclared"
    after = live.read_text(encoding="utf-8")
    before_lines = before.splitlines(keepends=True)
    after_lines = after.splitlines(keepends=True)
    assert len(before_lines) == len(after_lines)
    changed = [index for index, pair in enumerate(zip(before_lines, after_lines)) if pair[0] != pair[1]]
    assert len(changed) == 1, f"more than the decisions-order line changed: {changed}"
    assert after_lines[changed[0]].startswith("# decisions-order: ascending")
    assert after_lines[changed[0]].rstrip("\n").endswith("# newest decision is the LAST one in the file")
    assert after_lines[0] == before_lines[0]
    assert after_lines[2] == before_lines[2], "the terminator line changed"


def test_declare_refusals_leave_the_file_byte_identical(decisions, tmp_path):
    """Every refusal shape: no --order on a blockless file, invalid --order, wrong-title (STATE)
    block, unclosed block, remove when absent, and same-order re-declare (nothing to do)."""
    state, live = write_state(tmp_path, LIVE)
    original = digest(live)
    with pytest.raises(decisions.Refusal, match="declare needs --order"):
        decisions.declare_front_matter(live, None)
    assert digest(live) == original
    with pytest.raises(decisions.Refusal, match="valid values"):
        decisions.declare_front_matter(live, "sideways")
    assert digest(live) == original
    with pytest.raises(decisions.Refusal, match="no front-matter block to remove"):
        decisions.declare_front_matter(live, remove=True)
    assert digest(live) == original

    state_wrong, wrong_live = write_state(
        tmp_path,
        "# ── STATE front-matter (written by ctl; do not edit) ───────────────\n"
        "# state-order: ascending          # newest section is the LAST one in the file\n"
        "# state-seq: 1                     # highest seq assigned so far\n"
        "# state-layout: log               # log | flat | standing+log\n"
        "# ────────────────────────────────────────────────────────────────────\n\n"
        + LIVE, name="wrong")
    wrong_before = digest(wrong_live)
    with pytest.raises(decisions.Refusal, match="STATE front-matter, not a DECISIONS"):
        decisions.declare_front_matter(wrong_live, "descending")
    assert digest(wrong_live) == wrong_before

    state_unclosed, unclosed_live = write_state(
        tmp_path,
        "# ── DECISIONS front-matter (written by ctl; do not edit) ───────────────\n"
        "# decisions-order: descending     # newest decision is the FIRST one in the file\n"
        + LIVE, name="unclosed")
    unclosed_before = digest(unclosed_live)
    with pytest.raises(decisions.Refusal, match="no closing"):
        decisions.declare_front_matter(unclosed_live, "ascending")
    assert digest(unclosed_live) == unclosed_before

    state_same, same_live = write_state(tmp_path, LIVE, name="same")
    decisions.declare_front_matter(same_live, "descending")
    same_before = digest(same_live)
    with pytest.raises(decisions.Refusal, match="nothing to do"):
        decisions.declare_front_matter(same_live, "descending")
    assert digest(same_live) == same_before


def test_the_cli_declare_form_writes_the_block_and_prints_its_receipt(decisions, tmp_path):
    """CLI: `ctl decisions declare --state-dir DIR --order descending`; refusal exit 2."""
    state, live = write_state(tmp_path, LIVE)
    completed = run_cli("declare", "--state-dir", str(state), "--order", "descending",
                        "--defaults", str(DEFAULTS))
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.startswith("# ── DECISIONS front-matter")
    assert "decisions-order: descending" in completed.stdout
    assert live.read_text(encoding="utf-8").startswith("# ── DECISIONS front-matter")
    # blockless without --order -> exit 2 naming the two valid values
    state2, live2 = write_state(tmp_path, LIVE, name="noorder")
    refused = run_cli("declare", "--state-dir", str(state2), "--defaults", str(DEFAULTS))
    assert refused.returncode == 2, refused.stdout
    assert "ascending" in refused.stderr and "descending" in refused.stderr
    assert digest(live2) == digest(live2) and not live2.read_text().startswith("# ──")


def test_archive_with_a_block_keeps_the_block_first_and_the_pointer_after_it(decisions, tmp_path):
    """CTL-233(5): rotate an entry from a file WITH a block -- the block stays FIRST, the pointer
    follows, the entry text is in the archive (never the block), other entries are intact, and a
    second rotation accumulates the pointer ids as today."""
    state, live = write_state(tmp_path, TWO_RETIRED)
    archive = state / "DECISIONS-archive.md"
    decisions.declare_front_matter(live, "descending")
    block = decisions.render_decisions_front_matter("descending")
    first = entry_text(decisions, TWO_RETIRED, "DEC-008")
    second = entry_text(decisions, TWO_RETIRED, "DEC-007")
    result = decisions.archive_entry(live, archive, "DEC-008", tracked=lambda path: False)
    assert result["moved"] == ["DEC-008"]
    live_text = live.read_text(encoding="utf-8")
    assert live_text.startswith(block + "\n"), live_text[:200]
    fm = decisions.parse_front_matter(live_text)
    assert fm["present"] is True and fm["raw"]["decisions-order"] == "descending"
    body = decisions.body_without_front_matter(live_text)
    first_line = body.splitlines()[0]
    assert first_line.startswith("# Decisions above this line were rotated to DECISIONS-archive.md "
                                 "by ctl decisions at "), first_line
    assert "Moved: DEC-008." in first_line
    assert "RULE-SIX" in body and "RULE-SEVEN" in body, "the second retired entry must stay live"
    assert "RULE-EIGHT" not in body, "the rotated entry stayed in the live file"
    archive_text = archive.read_text(encoding="utf-8")
    assert first in archive_text and "front-matter" not in archive_text
    decisions.archive_entry(live, archive, "DEC-007", tracked=lambda path: False)
    live_text = live.read_text(encoding="utf-8")
    assert live_text.startswith(block + "\n"), "the block did not stay first on the second rotation"
    body = decisions.body_without_front_matter(live_text)
    assert body.count("# Decisions above this line") == 1
    assert "Moved: DEC-008, DEC-007." in body.splitlines()[0]
    archive_text = archive.read_text(encoding="utf-8")
    assert second in archive_text and "front-matter" not in archive_text


def test_report_with_a_block_keeps_entries_and_counts_the_block_in_bytes(decisions, tmp_path):
    """report() with a block present: parse_entries ignores the `# ...` block lines, entries are
    unchanged, and bytes/cap include the block."""
    state, live = write_state(tmp_path, LIVE)
    before = decisions.report(live, 4000, tracked=lambda path: False)
    decisions.declare_front_matter(live, "descending")
    after = decisions.report(live, 4000, tracked=lambda path: False)
    assert [row["id"] for row in after["entries"]] == [row["id"] for row in before["entries"]]
    assert dispositions(after) == dispositions(before)
    block = decisions.render_decisions_front_matter("descending")
    assert after["bytes"] == before["bytes"] + len(block.encode()) + 1, (before["bytes"], after["bytes"])
    assert after["bytes"] == len(live.read_bytes())
