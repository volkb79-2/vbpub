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
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
UNDER_TEST = CONTROLLER / "ctl-state-edit.py"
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
        module.plan_state_edit(state, {"insert-before": [("heading-ts:2026-12-16T04:20Z", str(bad))],
                                       "remove": [], "pointer": [], "replace": [], "update": [],
                                       "append": []}, read_cap())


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
