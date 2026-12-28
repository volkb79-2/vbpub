"""``ctl state rotate`` — a fresh STATE holding only what the controller names (CTL-175 part 2).

THE DISTINCTION THIS PINS. `ctl state edit` changes a fact and keeps the file's shape; `rotate`
REPLACES the live file with the sections the controller says belong to the next session. The
operator's correction is the reason they are separate verbs: *"not every compaction should result in
fresh state files. just update what is needed, delete superseded, archive what is done but should be
remembered."*

The contracts witnessed here:
  * the controller names what STAYS; the verb never chooses what leaves, and it never empties a file;
  * everything it drops goes to the archive, and the prior file is backed up, written in the order
    backup -> archive -> STATE so each earlier write makes the later one recoverable;
  * `--first` HOISTS a kept section (a `sorted()` here would silently undo the only thing it does);
  * dropping the only live copy of a binding decision needs the controller to say where it went;
  * content is never re-derived: what the controller keeps is byte-verbatim.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROLLER = HERE.parent
UNDER_TEST = Path(os.environ.get("CTL_STATE_ROTATE_SCRIPT") or (CONTROLLER / "ctl-state-rotate.py"))


def load_module(name: str = "ctl_state_rotate_under_test"):
    spec = importlib.util.spec_from_file_location(name, UNDER_TEST)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_cap(module) -> int:
    return module.edit.prune.ctl_compact.read_caps(CONTROLLER / ".env.controller")["state"]


def write_state(root: Path, text: str) -> Path:
    directory = root / "role"
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / "STATE.md"
    state.write_text(text, encoding="utf-8", newline="\n")
    return state


FIXTURE = (
    "# state\n\n"
    "## 2026-12-14T09:12Z done work\n\nfinished long ago\n\n"
    "## 2026-12-16T04:20Z authority\n\nrule one stays\n\n"
    "## 2026-12-23T21:00Z forward\n\nnext task is this\n"
)


def test_keep_is_verbatim_and_the_rest_is_archived(tmp_path):
    module = load_module("r1")
    state = write_state(tmp_path, FIXTURE)
    plan = module.plan_state_rotate(
        state, ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"], [], read_cap(module))
    live = plan["after_text"]
    assert "rule one stays" in live and "next task is this" in live
    assert "finished long ago" not in live, "a section the controller did not keep stayed in the file"
    assert "finished long ago" in plan["archive_text"], "the dropped section was not archived"
    # byte-verbatim: the kept section's exact text survives, not a re-render of it
    assert "## 2026-12-16T04:20Z authority\n\nrule one stays\n" in live
    assert plan["receipt"].count("keep") >= 2
    assert "rotate  " in plan["receipt"] or "rotate " in plan["receipt"]


def test_first_hoists_a_kept_section_to_the_top(tmp_path):
    """A defensive `sorted()` destroys this and the flag does nothing -- measured in dev."""
    module = load_module("r2")
    state = write_state(tmp_path, FIXTURE)
    plan = module.plan_state_rotate(
        state,
        ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"],
        ["heading-ts:2026-12-23T21:00Z"],
        read_cap(module),
    )
    live = plan["after_text"]
    assert live.index("2026-12-23T21:00Z") < live.index("2026-12-16T04:20Z"), \
        "--first did not hoist; a sort undid it"
    assert plan["kept"][0].startswith("2026-12-23T21:00Z")


def test_apply_writes_backup_then_archive_then_state(tmp_path, monkeypatch):
    """Order IS the safety: each earlier write makes the later one recoverable."""
    module = load_module("r3")
    state = write_state(tmp_path, FIXTURE)
    keep = ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"]
    preview = module.plan_state_rotate(state, keep, [], read_cap(module))
    writes = []
    real = module.write_atomic

    def counted(path, text):
        writes.append(path)
        real(path, text)

    monkeypatch.setattr(module, "write_atomic", counted)
    module.rotate_state(state, keep, [], read_cap(module), preview["plan_id"])
    names = [path.name for path in writes]
    assert names[0].startswith("STATE-backup-"), names
    assert names[1] == "STATE-archive.md", names
    assert names[2] == "STATE.md", names
    # the backup holds the PRIOR file byte for byte
    backup = [path for path in writes if path.name.startswith("STATE-backup-")][0]
    assert backup.read_bytes() == FIXTURE.encode()
    assert "finished long ago" in (tmp_path / "role" / "STATE-archive.md").read_text()


def test_it_never_empties_a_file_or_chooses_what_to_drop(tmp_path):
    module = load_module("r4")
    state = write_state(tmp_path, FIXTURE)
    with __import__("pytest").raises(module.Refusal, match="never chooses what to drop"):
        module.plan_state_rotate(state, [], [], read_cap(module))
    # KEEPING EVERYTHING IS A NO-OP, NOT A REFUSAL (CTL-182 F3): it used to raise "nothing to
    # rotate", which is what made the retry `--self` recommends impossible. The PLAN now reports the
    # fact and the standalone verb still refuses an `--apply` that would do nothing (separate case).
    all_sections = ["heading-ts:2026-12-14T09:12Z", "heading-ts:2026-12-16T04:20Z",
                    "heading-ts:2026-12-23T21:00Z"]
    plan = module.plan_state_rotate(state, all_sections, [], read_cap(module))
    assert plan["no_op"] is True, "keeping every section must report a no-op, not raise"
    assert "nothing to write" in plan["receipt"]


def test_a_stale_plan_id_is_refused_and_writes_nothing(tmp_path):
    module = load_module("r5")
    state = write_state(tmp_path, FIXTURE)
    keep = ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"]
    preview = module.plan_state_rotate(state, keep, [], read_cap(module))
    state.write_text(state.read_text() + "\n## 2026-12-24T00:00Z peer\n\npeer write\n")
    changed = state.read_bytes()
    with __import__("pytest").raises(module.Refusal, match="changed since --plan"):
        module.rotate_state(state, keep, [], read_cap(module), preview["plan_id"])
    assert state.read_bytes() == changed


def test_the_plan_id_does_not_depend_on_the_wall_clock(tmp_path, monkeypatch):
    """A rotate plan id bound THREE clock-bearing outputs: the pointer line, the archive header and
    the timestamped BACKUP FILENAME. So two plans on a byte-identical file one minute apart differed
    (`1d4ca853…` at 23:33, `666e9013…` at 23:34, md5 of STATE unchanged) and the apply was refused
    as "the plan inputs changed" although nothing had moved. The fix must cover all three: dropping
    the stamp from any ONE of them leaves the id clock-dependent through the others.
    """
    module = load_module("r6")
    state = write_state(tmp_path, FIXTURE)
    keep = ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"]
    import pytest
    ids = []
    for stamp in ("2026-12-23T23:33Z", "2026-12-23T23:34Z"):
        monkeypatch.setattr(module, "now_utc", lambda s=stamp: s)
        ids.append(module.plan_state_rotate(state, keep, [], read_cap(module))["plan_id"])
    assert ids[0] == ids[1], (
        f"the rotate plan id moved with the clock alone: {ids[0]} then {ids[1]}"
    )
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-23T23:33Z")
    preview = module.plan_state_rotate(state, keep, [], read_cap(module))
    state.write_text(state.read_text() + "\n## 2026-12-24T00:00Z peer\n\npeer write\n")
    with pytest.raises(module.Refusal, match="changed since --plan"):
        module.rotate_state(state, keep, [], read_cap(module), preview["plan_id"])


def test_all_three_stamped_outputs_keep_their_date_at_apply(tmp_path, monkeypatch):
    """The placeholder must reach the ID and nothing else: the pointer line, the archive header and
    the backup FILENAME all still carry the APPLY time."""
    module = load_module("r7")
    state = write_state(tmp_path, FIXTURE)
    keep = ["heading-ts:2026-12-16T04:20Z", "heading-ts:2026-12-23T21:00Z"]
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-23T23:33Z")
    preview = module.plan_state_rotate(state, keep, [], read_cap(module))
    monkeypatch.setattr(module, "now_utc", lambda: "2026-12-24T07:05Z")
    module.rotate_state(state, keep, [], read_cap(module), preview["plan_id"])
    live = state.read_text()
    assert "2026-12-24T07:05Z" in live, "the rotation pointer lost its date"
    assert module.PLAN_STAMP not in live, "the placeholder leaked into the live STATE"
    backups = sorted((tmp_path / "role").glob("STATE-backup-*.md"))
    assert [path.name for path in backups] == ["STATE-backup-2026-12-24T0705Z-before-rotate.md"], backups
    archive = (tmp_path / "role" / "STATE-archive.md").read_text()
    assert "2026-12-24T07:05Z" in archive and module.PLAN_STAMP not in archive


# ── CTL-182: the PREAMBLE, the NO-OP retry, and two rotations in one minute ──
PREAMBLE = ("# vbpub-X STATE\n\nUpdated: 2026-12-24. Role: the X controller, owning everything;\n"
            "no controller is above me. Plan: p.yaml.\n\n")


def _preamble_state(tmp_path):
    role = tmp_path / "role"
    role.mkdir()
    (role / "STATE.md").write_text(PREAMBLE + "## KEEP\n\nkeep me\n\n## DROP\n\ndrop me\n")
    return role


def test_the_preamble_SURVIVES_a_rotation_by_default(tmp_path):
    """CTL-182 F1, the worst defect this series shipped: `section_spans` starts at the first `## `,
    so the title and the Role:/Plan: authority paragraph were in NEITHER the new live file NOR the
    archive -- they survived only in the timestamped backup, while the live pointer line claimed the
    exact text was archived. Measured on edge's real 582 B preamble."""
    module = load_module("ctl182-2")
    role = _preamble_state(tmp_path)
    plan = module.plan_state_rotate(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000)
    assert "the X controller, owning everything" in plan["after_text"], \
        "the preamble was DROPPED from the live file"
    assert plan["after_text"].index("no controller is above me") < plan["after_text"].index("## KEEP"), \
        "the preamble must stay ABOVE the sections it introduces"
    assert "the X controller" not in plan["archive_text"], \
        "the preamble was archived AND kept -- it must be one or the other"


def test_dropping_the_preamble_ARCHIVES_it_never_discards_it(tmp_path):
    """The only way to remove the preamble is `--drop-preamble`, and then it is ARCHIVED -- there is
    no third option where it vanishes."""
    module = load_module("ctl182-1")
    role = _preamble_state(tmp_path)
    plan = module.plan_state_rotate(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000,
                                    None, True)
    assert "the X controller, owning everything" not in plan["after_text"]
    assert "the X controller" in plan["archive_text"], "a dropped preamble was DISCARDED, not archived"


def test_an_apply_carries_the_preamble_to_disk(tmp_path):
    module = load_module("ctl182-2")
    role = _preamble_state(tmp_path)
    plan = module.rotate_state(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000)
    live = (role / "STATE.md").read_text()
    assert "no controller is above me" in live, "the applied live file lost the author's role line"


def test_the_retry_after_a_fold_is_a_NO_OP_not_a_refusal(tmp_path):
    """CTL-182 F3: the identical re-run that `--self`'s no-pane refusal RECOMMENDS was refused by
    the rotation itself ('every section is in --keep'), so the advised recovery path was impossible."""
    module = load_module("ctl182-3")
    role = _preamble_state(tmp_path)
    # THROUGH THE REAL PLAN/APPLY PAIR: `rotate_state` writes ONLY when given an apply id, so the
    # first version of this witness "folded" without writing and then asserted a retry that had
    # nothing to retry -- a fixture that proves the wrong thing.
    first = module.plan_state_rotate(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000)
    assert first["no_op"] is False
    module.rotate_state(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000, first["plan_id"])
    second = module.plan_state_rotate(role / "STATE.md", ["marker-prefix:## KEEP"], [], 14000)
    assert second["no_op"] is True, "the retry is not idempotent -- it must report a no-op"
    assert "nothing to write" in second["receipt"], second["receipt"]




def test_R9_front_matter_stays_first_bytes_after_first_and_drop_preamble(tmp_path):
    """R9: after rotate --first <newer> --drop-preamble the front-matter block is STILL bytes 0..N."""
    module = load_module("r9")
    cm = module.edit.prune.ctl_compact
    state = write_state(tmp_path, cm.render_state_front_matter("ascending", 2)
                        + PREAMBLE
                        + "## 2026-12-14T09:12Z older seq 1\n\nold body\n\n"
                        "## 2026-12-23T21:00Z newest seq 2\n\nnew body\n")
    # keep in source order (monotonic) so the declared order is honoured; --drop-preamble still applies
    plan = module.plan_state_rotate(state, ["heading-ts:2026-12-14T09:12Z", "heading-ts:2026-12-23T21:00Z"],
                                    [], 14000, None, True)
    live = plan["after_text"]
    assert live.startswith(cm.render_state_front_matter("ascending", 2) + "\n"), live[:300]
    assert "the X controller" not in live, "--drop-preamble must still archive the preamble"
    assert "# Sections above this line were rotated" in live
    assert live.index("# ── STATE front-matter") < live.index("# Sections above this line")
    # a --first hoist that breaks the declared ascending order (newer above older) is REFUSED
    with __import__("pytest").raises(module.Refusal, match="MIXED"):
        module.plan_state_rotate(state, ["heading-ts:2026-12-14T09:12Z", "heading-ts:2026-12-23T21:00Z"],
                                 ["heading-ts:2026-12-23T21:00Z"], 14000)
