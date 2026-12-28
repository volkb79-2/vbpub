"""``ctl state edit`` — caller-stated rewrites of STATE.md in ONE atomic apply (CTL-175).

THE DEFECT THIS PREVENTS. Before this verb a controller could only DELETE whole sections
(`ctl state prune`) or replace the ENTIRE file (`ctl compact`, which needs a live pane). A single
stale FACT — an authority line naming a dead controller, a path that no longer exists — could not be
corrected by any verb, so the migration had to carry those corrections in handover blocks and leave
STATE wrong in place.

Every witness here is about a CONTRACT the operator named:
  * the verb never chooses an edit (no operation ⇒ refusal; there is no tidy-up mode);
  * content comes BY FILE, and the receipt is a DELTA, never the resulting text;
  * every destructive op ARCHIVES the old text, written BEFORE STATE (a failed archive can never
    leave text rewritten-away and unarchived);
  * ambiguity (two matching sections, two matching lines) is REFUSED, never "take the first";
  * a stale plan id is REFUSED, so an edit can never land against bytes it did not preview.
"""

from __future__ import annotations

import hashlib
import os
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
UNDER_TEST = Path(os.environ.get("CTL_STATE_EDIT_SCRIPT") or (CONTROLLER / "ctl-state-edit.py"))
SHARED = CONTROLLER / "ctl-compact.py"


def load_module(name: str = "ctl_state_edit_under_test", path: Path = UNDER_TEST):
    """Load by path the way the verb itself loads ctl-compact: REGISTERED BEFORE EXECUTION."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        pass
    return module


def read_cap() -> int:
    """The advisory STATE cap the verb reads, asked of the same authority it asks."""
    compact = load_module("ctl_compact_for_cap", SHARED)
    return compact.read_caps(CONTROLLER / ".env.controller")["state"]


def write_state(root: Path, text: str) -> Path:
    directory = root / "role"
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / "STATE.md"
    state.write_text(text, encoding="utf-8", newline="\n")
    return state


STATE_FIXTURE = (
    "# state\n\n"
    "## 2026-12-14T09:12Z superseded work\n\nold body that is done\n\n"
    "## 2026-12-16T04:20Z authority\n\n"
    "Main = vbpub-main-controller (uds:/tmp/sock)\n"
    "Role: sub-controller of main\n"
    "Everything else stays.\n"
)


def content_file(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_the_verb_never_chooses_an_edit(tmp_path):
    """No operation ⇒ a refusal, not a 'get under the cap' pass. This is the operator's rule."""
    module = load_module("t1")
    state = write_state(tmp_path, STATE_FIXTURE)
    with __import__("pytest").raises(module.Refusal, match="never chooses an edit"):
        module.plan_state_edit(state, {key: [] for key in module.OPS_KEYS}, read_cap())
    assert state.read_bytes() == STATE_FIXTURE.encode()


def test_update_repoints_one_line_in_place_and_archives_the_old_text(tmp_path):
    """THE REPOINTING CASE. One line changes; the section's other lines are untouched."""
    module = load_module("t2")
    state = write_state(tmp_path, STATE_FIXTURE)
    new = content_file(tmp_path, "line.txt", "Main is a PEER with different TASKS.\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update"] = [("heading-ts:2026-12-16T04:20Z", "Main = vbpub-main-controller", str(new))]
    plan = module.plan_state_edit(state, ops, read_cap())
    after = plan["after_text"]
    assert "Main is a PEER with different TASKS." in after
    assert "uds:/tmp/sock" not in after, "the stale line survived the update"
    assert "Role: sub-controller of main" in after, "an adjacent untouched line was lost"
    assert "old body that is done" in after, "a different section was altered"
    # the receipt is a DELTA, never the resulting text. The line number is the FILE line (counted
    # from the top of STATE.md, so a reader can find it in an editor), not section-relative.
    assert "line 9" in plan["receipt"], plan["receipt"]
    assert "Everything else stays." not in plan["receipt"], "the receipt echoed the file"
    # the OLD section text is owed to the archive
    assert "uds:/tmp/sock" in plan["archive_text"], "the superseded text was not archived"


def test_apply_writes_the_archive_before_the_state_file(tmp_path, monkeypatch):
    """A failed archive must leave STATE untouched: archive FIRST, then STATE."""
    module = load_module("t3")
    state = write_state(tmp_path, STATE_FIXTURE)
    new = content_file(tmp_path, "line.txt", "Main is a PEER.\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update"] = [("heading-ts:2026-12-16T04:20Z", "Main = vbpub-main-controller", str(new))]
    ops["declare-order"] = [("ascending",)]   # DEC-018: a blockless file needs the caller's order
    preview = module.plan_state_edit(state, ops, read_cap())
    writes = []
    real = module.write_atomic

    def counted(path, text):
        writes.append(path)
        real(path, text)

    monkeypatch.setattr(module, "write_atomic", counted)
    module.edit_state(state, ops, read_cap(), preview["plan_id"])
    assert [path.name for path in writes] == ["STATE-archive.md", "STATE.md"], writes
    assert "uds:/tmp/sock" in (tmp_path / "role" / "STATE-archive.md").read_text()
    assert "uds:/tmp/sock" not in state.read_text()


def test_an_ambiguous_line_match_is_refused_not_first_won(tmp_path):
    module = load_module("t4")
    state = write_state(
        tmp_path,
        "## 2026-12-16T04:20Z a\n\nMain = dead one\nMain = dead two\n",
    )
    new = content_file(tmp_path, "l.txt", "replacement\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update"] = [("heading-ts:2026-12-16T04:20Z", "Main = dead", str(new))]
    with __import__("pytest").raises(module.Refusal, match="must match EXACTLY ONE"):
        module.plan_state_edit(state, ops, read_cap())


def test_a_stale_plan_id_is_refused_and_writes_nothing(tmp_path):
    module = load_module("t5")
    state = write_state(tmp_path, STATE_FIXTURE)
    ops = {key: [] for key in module.OPS_KEYS}
    ops["remove"] = [("heading-ts:2026-12-14T09:12Z",)]
    ops["declare-order"] = [("ascending",)]
    preview = module.plan_state_edit(state, ops, read_cap())
    state.write_text(state.read_text() + "\n## 2026-12-17T00:00Z concurrent\n\npeer write\n")
    changed = state.read_bytes()
    with __import__("pytest").raises(module.Refusal, match="changed since --plan"):
        module.edit_state(state, ops, read_cap(), preview["plan_id"])
    assert state.read_bytes() == changed


def test_remove_refuses_the_newest_section_and_a_binding_decision(tmp_path):
    module = load_module("t6")
    state = write_state(tmp_path, STATE_FIXTURE)
    ops = {key: [] for key in module.OPS_KEYS}
    ops["remove"] = [("heading-ts:2026-12-16T04:20Z",)]
    with __import__("pytest").raises(module.Refusal, match="newest section"):
        module.plan_state_edit(state, ops, read_cap())


def test_append_and_insert_before_place_a_new_section(tmp_path):
    module = load_module("t7")
    state = write_state(tmp_path, STATE_FIXTURE)
    added = content_file(tmp_path, "new.md", "## 2026-12-23T21:15Z repointed\n\nrole dir is the base\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["append"] = [("eof", str(added))]
    plan = module.plan_state_edit(state, ops, read_cap())
    assert plan["after_text"].rstrip().endswith("role dir is the base")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["insert-before"] = [("heading-ts:2026-12-16T04:20Z", str(added))]
    plan = module.plan_state_edit(state, ops, read_cap())
    assert plan["after_text"].index("2026-12-23T21:15Z") < plan["after_text"].index("2026-12-16T04:20Z")
    # content that is not a section is refused: the verb never invents structure
    bad = content_file(tmp_path, "bad.md", "just a line with no heading\n")
    with __import__("pytest").raises(module.Refusal, match="start with a '## ' heading"):
        module.plan_state_edit(state, {"insert-before": [("heading-ts:2026-12-16T04:20Z", str(bad)),],
                                       "remove": [], "pointer": [], "replace": [], "update": [],
                                       "update-preamble": [], "append": []}, read_cap())


def test_replace_whole_section_keeps_its_heading_out_of_the_callers_file(tmp_path):
    """`--replace` swaps the BODY; the caller supplies the new section text verbatim."""
    module = load_module("t8")
    state = write_state(tmp_path, STATE_FIXTURE)
    new = content_file(tmp_path, "sec.md", "## 2026-12-16T04:20Z authority\n\nMain is a peer.\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["replace"] = [("heading-ts:2026-12-16T04:20Z", str(new))]
    plan = module.plan_state_edit(state, ops, read_cap())
    assert "Main is a peer." in plan["after_text"]
    assert "sub-controller of main" not in plan["after_text"]
    assert "uds:/tmp/sock" in plan["archive_text"]


def test_update_preamble_repoints_the_role_line_and_archives_it(tmp_path):
    """THE MEASURED CASE. Every contaminated authority line sits BEFORE the first `## ` section --
    edge STATE:3 is the whole role statement -- and no section selector can reach it. Without
    `--update-preamble` the verb could not fix the very line that motivated it."""
    module = load_module("t9")
    state = write_state(
        tmp_path,
        "# vbpub-edge STATE\n\n"
        "Updated: 2026-11-26. Role: sub-controller of vbpub-main-controller for tls-edge.\n"
        "Plan: ../PROGRAM-2026-11-24/PLAN-edge.md (section 0 first). Keep this sentence.\n\n"
        "## Binding rules\n\n- a rule\n",
    )
    new = content_file(
        tmp_path, "preamble.txt",
        "Updated: 2026-11-26. Role: tls-edge controller; no controller is above me.\n",
    )
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update-preamble"] = [("Role: sub-controller of vbpub-main-controller", str(new))]
    plan = module.plan_state_edit(state, ops, read_cap())
    after = plan["after_text"]
    assert "no controller is above me" in after
    assert "sub-controller of vbpub-main-controller" not in after, "the stale role line survived"
    assert "Keep this sentence." in after, "an adjacent preamble line was lost"
    assert "- a rule" in after, "a section below the preamble was altered"
    assert plan["receipt"].count("preamble") >= 1, plan["receipt"]
    assert "sub-controller of vbpub-main-controller" in plan["archive_text"], \
        "the superseded preamble was NOT archived"
    # and the ambiguity rule holds here too
    dup = write_state(tmp_path / "dup", "Role: one\nRole: one again\n\n## s\n\nx\n")
    with __import__("pytest").raises(module.Refusal, match="must match EXACTLY ONE"):
        module.plan_state_edit(dup, {"remove": [], "pointer": [], "replace": [], "update": [],
                                     "update-preamble": [("Role: one", str(new))],
                                     "append": [], "insert-before": []}, read_cap())


def test_role_resolves_the_base_the_READER_serves(tmp_path):
    """THE OPERATOR'S EXCLUSIVITY RULE made mechanical: a role applies its own edit from its own
    seat, without knowing whether its STATE lives in its role directory or a registered session
    directory. `--topic` asks `ctl-compact.compact_write_base`, THE authority -- it does not restate
    the rule (CTL-170's lesson), so it cannot drift from the reader."""
    module = load_module("t10")
    root = tmp_path / "state"
    (root / "sessions" / "sid1").mkdir(parents=True)
    (root / "sessions" / "hostobs").mkdir(parents=True)         # deliberately WRONG role dir
    (root / "sessions" / "index.tsv").write_text("hostobs\tsid1\n", encoding="utf-8")
    (root / "sessions" / "sid1" / "STATE.md").write_text(
        "## 2026-12-16T04:20Z a\n\nmain is dead\n", encoding="utf-8")
    (root / "role-dir-lure").mkdir()
    base, source = module.prune.ctl_compact.compact_write_base(root, "hostobs")
    assert base == root / "sessions" / "sid1", (base, source)
    assert source == "session-index"
    # and a role with NO session row resolves to its own directory, the control case
    (root / "plainrole").mkdir()
    (root / "plainrole" / "STATE.md").write_text("## 2026-12-16T04:20Z a\n\nx\n", encoding="utf-8")
    base2, source2 = module.prune.ctl_compact.compact_write_base(root, "plainrole")
    assert base2 == root / "plainrole" and source2 == "role-directory", (base2, source2)
    # the verb reaches the session dir, not the lure
    new = content_file(tmp_path, "n.txt", "main is a peer\n")
    # Capture what the verb actually PLANNED: the receipt names the archive path, which is the base
    # it resolved. Asserting only `code == 0` would pass even if it had reached the wrong directory.
    import contextlib
    import io
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = module.main(["--state-dir", str(root), "--topic", "hostobs", "--plan",
                            "--update", "heading-ts:2026-12-16T04:20Z", "main is dead", str(new)])
    out = buffer.getvalue()
    assert code == 0, out
    assert "sessions/sid1/STATE-archive.md" in out, f"the verb did not reach the session dir: {out}"
    assert "role-dir-lure" not in out


def test_the_plan_id_does_not_depend_on_the_wall_clock(tmp_path, monkeypatch):
    """A `--plan` and its `--apply` MUST agree across a minute boundary (measured defect).

    The plan id used to bind the archive header, which embeds `now_utc()` at MINUTE resolution, so
    two plans on a BYTE-IDENTICAL file one minute apart produced different ids and the documented
    two-step flow refused with "the STATE file or the plan inputs changed" when NOTHING had moved.
    Both repointing agents hit this in the field. The clock is an OUTPUT of the plan, not an input.

    The fixture carries an ARCHIVING op on purpose: a pure append builds no archive header, so a
    plan that never archives could not have caught this (measured: an append-only repro passed the
    buggy code).
    """
    module = load_module("t11")
    state = write_state(tmp_path, STATE_FIXTURE)
    new = content_file(tmp_path, "head.txt", "repointed head\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update-preamble"] = [("state", str(new))]
    ops["declare-order"] = [("ascending",)]
    import pytest
    ids = []
    for stamp in ("2026-12-23T23:33Z", "2026-12-23T23:34Z"):
        monkeypatch.setattr(module, "now_utc", lambda s=stamp: s)
        ids.append(module.plan_state_edit(state, ops, read_cap())["plan_id"])
    assert ids[0] == ids[1], (
        "the plan id changed with the wall clock alone; a plan/apply pair across a minute boundary "
        f"is refused although nothing moved: {ids[0]} then {ids[1]}"
    )
    # ... and the id STILL binds the inputs it claims to: a real concurrent write must refuse.
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-23T23:33Z")
    preview = module.plan_state_edit(state, ops, read_cap())
    state.write_text(state.read_text() + "\n## 2026-12-24T00:00Z peer\n\npeer write\n")
    with pytest.raises(module.Refusal, match="changed since --plan"):
        module.edit_state(state, ops, read_cap(), preview["plan_id"])


def test_the_stamp_is_written_at_apply_time_not_at_plan_time(tmp_path, monkeypatch):
    """De-clock the id WITHOUT dropping the stamp: the archive must still say WHEN it applied.

    The tempting over-fix is to remove the timestamp from the archive header. That would trade one
    defect for another -- an archive entry with no date. The plan binds a PLACEHOLDER; the apply
    renders the real stamp, from ONE constructor, so the id stays stable and the written text keeps
    its date.
    """
    module = load_module("t12")
    state = write_state(tmp_path, STATE_FIXTURE)
    new = content_file(tmp_path, "head.txt", "repointed head\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["update-preamble"] = [("state", str(new))]
    ops["declare-order"] = [("ascending",)]
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-23T23:33Z")
    preview = module.plan_state_edit(state, ops, read_cap())
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-24T07:05Z")   # the apply is LATER
    module.edit_state(state, ops, read_cap(), preview["plan_id"])        # identical id: accepted
    archive = (tmp_path / "role" / "STATE-archive.md").read_text()
    assert "2026-12-24T07:05Z" in archive, "the archive lost its date"
    assert module.PLAN_STAMP not in archive, "the placeholder leaked into the written archive"


def test_R8_newest_guard_honours_descending_and_add_needs_declare_order(tmp_path):
    """R8: on a declared-descending file the newest section is the FIRST (highest seq), so
    removing the LAST section is ALLOWED while removing the first is refused; and a blockless
    file REFUSES to apply an add without --declare-order."""
    import pytest
    module = load_module("t13")
    descending = (
        module.prune.ctl_compact.render_state_front_matter("descending", 2)
        + "## 2026-12-25T10:00Z newest top seq 2\n\nnewest body\n\n"
        "## 2026-12-24T10:00Z oldest bottom seq 1\n\noldest body\n"
    )
    state = write_state(tmp_path, descending)
    ops = {key: [] for key in module.OPS_KEYS}
    ops["remove"] = [("heading-ts:2026-12-24T10:00Z",)]          # the LAST section = the OLDEST here
    plan = module.plan_state_edit(state, ops, read_cap())
    assert "oldest body" not in plan["after_text"] and "newest body" in plan["after_text"]
    ops2 = {key: [] for key in module.OPS_KEYS}
    ops2["remove"] = [("heading-ts:2026-12-25T10:00Z",)]         # the FIRST section = the NEWEST here
    with pytest.raises(module.Refusal, match="newest section"):
        module.plan_state_edit(state, ops2, read_cap())
    # blockless file: --plan reports the inferred add, --apply REFUSES without --declare-order
    blockless = write_state(tmp_path / "bl", STATE_FIXTURE)
    new = content_file(tmp_path, "line2.txt", "changed\n")
    ops3 = {key: [] for key in module.OPS_KEYS}
    ops3["update"] = [("heading-ts:2026-12-16T04:20Z", "Main = vbpub-main-controller", str(new))]
    planned = module.plan_state_edit(blockless, ops3, read_cap())
    assert "front-matter: absent -> will add" in planned["receipt"], planned["receipt"]
    with pytest.raises(module.Refusal, match="declare-order"):
        module.edit_state(blockless, ops3, read_cap(), planned["plan_id"])
    ops3["declare-order"] = [("ascending",)]
    applied = module.edit_state(blockless, ops3, read_cap(),
                                module.plan_state_edit(blockless, ops3, read_cap())["plan_id"])
    assert blockless.read_text(encoding="utf-8").startswith("# ── STATE front-matter")
    assert applied["front_matter_added"] is True


# ── CTL-234: `--declare-layout log|flat|standing+log` ───────────────────────────────────────────
def test_declare_layout_add_carries_the_declared_layout(tmp_path):
    """Blockless file + --declare-order O --declare-layout L: the added block carries L (not log)."""
    import pytest
    module = load_module("t14")
    state = write_state(tmp_path, STATE_FIXTURE)
    ops = {key: [] for key in module.OPS_KEYS}
    ops["declare-order"] = [("ascending",)]
    ops["declare-layout"] = [("standing+log",)]
    preview = module.plan_state_edit(state, ops, read_cap())
    assert 'state-layout: standing+log' in preview["after_text"], preview["after_text"][:400]
    assert "state-layout: standing+log" in preview["receipt"], preview["receipt"]
    applied = module.edit_state(state, ops, read_cap(), preview["plan_id"])
    assert applied["state_layout"] == "standing+log"
    parsed = module.fm_helpers.parse_front_matter(state.read_text(encoding="utf-8"))
    assert parsed["layout"] == "standing+log", parsed
    assert parsed["raw"]["state-order"] == "ascending"
    # blockless + --declare-order without --declare-layout keeps the "log" default (advisory)
    state2 = write_state(tmp_path / "bl", STATE_FIXTURE)
    ops2 = {key: [] for key in module.OPS_KEYS}
    ops2["declare-order"] = [("ascending",)]
    plan2 = module.plan_state_edit(state2, ops2, read_cap())
    assert module.fm_helpers.parse_front_matter(plan2["after_text"])["layout"] == "log"


def test_declare_layout_only_redeclares_an_existing_block_and_keeps_the_body(tmp_path):
    """Layout-only re-declare on an existing block: only the layout line changes, body identical;
    the same layout on the block is refused as nothing to do; an invalid block is refused."""
    import pytest
    module = load_module("t15")
    state = write_state(tmp_path, STATE_FIXTURE)
    ops = {key: [] for key in module.OPS_KEYS}
    ops["declare-order"] = [("ascending",)]
    ops["declare-layout"] = [("log",)]
    first = module.plan_state_edit(state, ops, read_cap())
    module.edit_state(state, ops, read_cap(), first["plan_id"])
    body_before = module.fm_helpers.body_without_front_matter(state.read_text(encoding="utf-8"))
    # layout-only: standing+log
    ops2 = {key: [] for key in module.OPS_KEYS}
    ops2["declare-layout"] = [("standing+log",)]
    preview = module.plan_state_edit(state, ops2, read_cap())
    assert "state-layout: standing+log" in preview["after_text"]
    assert module.fm_helpers.body_without_front_matter(preview["after_text"]) == body_before
    module.edit_state(state, ops2, read_cap(), preview["plan_id"])
    after = state.read_text(encoding="utf-8")
    assert module.fm_helpers.parse_front_matter(after)["layout"] == "standing+log"
    assert module.fm_helpers.body_without_front_matter(after) == body_before
    # same layout again -> refusal, nothing to do
    with pytest.raises(module.Refusal, match="nothing to do"):
        module.plan_state_edit(state, ops2, read_cap())
    # a content op keeps the existing layout unless --declare-layout wins
    new = content_file(tmp_path, "app.md", "## 2026-12-26T01:00Z added\n\nmore body\n")
    ops3 = {key: [] for key in module.OPS_KEYS}
    ops3["append"] = [("eof", str(new))]
    kept = module.plan_state_edit(state, ops3, read_cap())
    assert module.fm_helpers.parse_front_matter(kept["after_text"])["layout"] == "standing+log"
    ops4 = {key: [] for key in module.OPS_KEYS}
    ops4["append"] = [("eof", str(new))]
    ops4["declare-layout"] = [("flat",)]
    won = module.plan_state_edit(state, ops4, read_cap())
    assert module.fm_helpers.parse_front_matter(won["after_text"])["layout"] == "flat"
    # an invalid existing block still refuses a layout op like any STATE front-matter error
    bad = write_state(tmp_path / "bad",
                      "# ── STATE front-matter (written by ctl; do not edit) ───────────────\n"
                      "# state-order: sideways            # not valid\n"
                      "# state-seq: 0\n"
                      "# state-layout: log\n"
                      "# ────────────────────────────────────────────────────────────────────\n\n"
                      + STATE_FIXTURE)
    with pytest.raises(module.Refusal, match="state-order"):
        module.plan_state_edit(bad, ops2, read_cap())


def test_appended_section_is_stamped_with_the_next_monotonic_seq(tmp_path):
    """A section appended to a DECLARED file gets the next seq the front-matter must report.

    DEC-018 R2: the block's `state-seq` EQUALS the highest heading seq in the SAME file, and a
    newly inserted heading carries the next strictly higher number than the file's existing max
    (here the block declares 5; the appended heading must be stamped ` seq 6` and the re-emitted
    block must declare `state-seq: 6`). A writer that bumps the counter by zero stamps a DUPLICATE."""
    module = load_module("t17")
    declared = (module.prune.ctl_compact.render_state_front_matter("ascending", 5)
                + "# state\n\n## 2026-12-14T09:12Z existing seq 5\n\nexisting body\n\n"
                "## 2026-12-16T04:20Z later seq 6\n\nlater body\n")
    state = write_state(tmp_path, declared)
    added = content_file(tmp_path, "new.md", "## 2026-12-26T01:00Z added\n\nnew body\n")
    ops = {key: [] for key in module.OPS_KEYS}
    ops["append"] = [("eof", str(added))]
    plan = module.plan_state_edit(state, ops, read_cap())
    live = plan["after_text"]
    heading = next(ln for ln in live.splitlines() if ln.startswith("## 2026-12-26T01:00Z added"))
    assert heading.endswith(" seq 7"), f"the appended heading was not stamped with the next seq: {heading!r}"
    parsed = module.fm_helpers.parse_front_matter(live)
    assert parsed["raw"]["state-seq"] == "7", parsed["raw"]


def test_declare_layout_cli_accepts_only_the_three_values(tmp_path):
    """CLI: `--declare-layout` choices are log|flat|standing+log (argparse refuses anything else)."""
    import io
    import contextlib
    module = load_module("t16")
    state = write_state(tmp_path, STATE_FIXTURE)
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = module.main(["--state-dir", str(tmp_path / "role"), "--plan",
                            "--declare-order", "ascending",
                            "--declare-layout", "standing+log"])
    assert code == 0, buffer.getvalue()
    assert "state-layout: standing+log" in buffer.getvalue()
    with __import__("pytest").raises(SystemExit):
        module.main(["--state-dir", str(tmp_path / "role"), "--plan",
                     "--declare-layout", "bogus"])
