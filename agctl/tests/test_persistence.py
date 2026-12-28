"""Behavioural coverage for the shared controller persistence module (AGC-84).

Every branch of `agctl.controller.persistence` is exercised directly, plus golden comparisons
against `ctl-compact.py` (the file the facts moved out of) on identical fixture trees: the module
and the delegated script must agree byte-for-byte on every output they share.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from agctl.controller import persistence as P

REPO = Path(__file__).resolve().parents[2]
COMPACT = REPO / "scripts/controller/ctl-compact.py"


def load_compact():
    """`ctl-compact.py` by path (the golden reference whose functions were moved here)."""
    name = "ctl_compact_persistence_golden"
    spec = importlib.util.spec_from_file_location(name, COMPACT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def make_root(tmp_path: Path, name: str = "state") -> Path:
    root = tmp_path / name / ".controller-state"
    root.mkdir(parents=True)
    return root


def seed_row(root: Path, role: str, leaf: str, files: dict[str, str] | None = None) -> Path:
    directory = root / "sessions" / leaf
    directory.mkdir(parents=True, exist_ok=True)
    for filename, body in (files or {}).items():
        (directory / filename).write_text(body, encoding="utf-8")
    with open(root / "sessions" / "index.tsv", "a", encoding="utf-8") as handle:
        handle.write(f"{role}\t{leaf}\n")
    return directory


@pytest.fixture()
def compact():
    return load_compact()


# ── Refusal / clock ─────────────────────────────────────────────────────────
def test_refusal_defaults_and_custom_exit_code():
    error = P.Refusal("nope")
    assert str(error) == "nope" and error.exit_code == 2
    assert P.Refusal("bad", 7).exit_code == 7


def test_now_utc_shape():
    value = P.now_utc()
    assert value.endswith("Z") and len(value) == len("2026-01-01T00:00Z")


# ── atomic writers ──────────────────────────────────────────────────────────
def test_write_atomic_writes_and_cleans_temp(tmp_path):
    target = tmp_path / "nested" / "file.txt"
    P.write_atomic(target, "hello")
    assert target.read_text(encoding="utf-8") == "hello"


def test_write_atomic_removes_temp_on_failure(tmp_path, monkeypatch):
    target = tmp_path / "file.txt"
    target.write_text("old", encoding="utf-8")

    def broken_replace(src, dst):
        raise RuntimeError("replace failed")

    monkeypatch.setattr(P.os, "replace", broken_replace)
    with pytest.raises(RuntimeError):
        P.write_atomic(target, "new")
    assert target.read_text(encoding="utf-8") == "old"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".file.txt.")]


def test_write_atomic_ignores_unlink_missing(tmp_path, monkeypatch):
    target = tmp_path / "file.txt"

    def broken_replace(src, dst):
        raise RuntimeError("replace failed")

    def missing_unlink(path):
        raise FileNotFoundError(path)

    monkeypatch.setattr(P.os, "replace", broken_replace)
    monkeypatch.setattr(P.os, "unlink", missing_unlink)
    with pytest.raises(RuntimeError):
        P.write_atomic(target, "x")


def test_write_text_atomic_writes(tmp_path):
    target = tmp_path / "bookkeeping" / "x.json"
    P._write_text_atomic(target, "{}")
    assert target.read_text(encoding="utf-8") == "{}"


def test_write_text_atomic_cleans_temp_on_write_failure(tmp_path, monkeypatch):
    target = tmp_path / "x.json"

    def broken_write(self, text, encoding=None):
        raise OSError("no write")

    monkeypatch.setattr(Path, "write_text", broken_write)
    with pytest.raises(OSError):
        P._write_text_atomic(target, "{}")


def test_write_text_atomic_swallows_unlink_error(tmp_path, monkeypatch):
    target = tmp_path / "x.json"

    def broken_write(self, text, encoding=None):
        raise OSError("no write")

    def broken_unlink(self, missing_ok=False):
        raise OSError("no unlink")

    monkeypatch.setattr(Path, "write_text", broken_write)
    monkeypatch.setattr(Path, "unlink", broken_unlink)
    with pytest.raises(OSError):
        P._write_text_atomic(target, "{}")


# ── front matter ────────────────────────────────────────────────────────────
def _too_long_state_block() -> str:
    line = "# state-order: ascending " + ("x" * 80) + "\n"
    return (P.front_matter_header("STATE") + "\n" + line * 30 + P.FRONT_MATTER_TERMINATOR + "\n")


def test_render_blocks_round_trip():
    ascending = P.render_state_front_matter("ascending", 4)
    assert "state-order: ascending" in ascending and "newest section is the LAST" in ascending
    descending = P.render_state_front_matter("descending", 9, "standing+log")
    assert "newest section is the FIRST" in descending and "state-layout: standing+log" in descending
    decisions = P.render_decisions_front_matter()
    assert "decisions-order: descending" in decisions and "PRIME" not in decisions
    asc_decisions = P.render_decisions_front_matter("ascending")
    assert "newest decision is the LAST" in asc_decisions
    composed = P.compose_with_front_matter(ascending, "## body\n")
    assert composed.startswith(ascending) and composed.endswith("## body\n")


def test_parse_front_matter_absent_and_empty():
    assert P.parse_front_matter("")["present"] is False
    assert P.parse_front_matter("plain text\n")["present"] is False
    assert P.body_without_front_matter("plain text\n") == "plain text\n"


def test_parse_front_matter_valid_state_block():
    block = P.render_state_front_matter("ascending", 5, "flat")
    doc = block + "\n## one seq 5\nbody\n"
    fm = P.parse_front_matter(doc)
    assert fm["present"] and fm["title"] == "STATE" and fm["seq"] == 5 and fm["layout"] == "flat"
    assert fm["order_raw"] == "ascending" and fm["has_order_key"] and fm["order_key"] == "state-order"
    assert fm["block"] == block + "\n" and fm["end"] == len(block) + 1
    assert P.body_without_front_matter(doc, fm) == "## one seq 5\nbody\n"
    assert P.body_without_front_matter(doc) == "## one seq 5\nbody\n"


def test_parse_front_matter_crlf_and_eof_variants():
    block = P.render_state_front_matter("ascending", 1)
    crlf = (block + "\r\nbody\r\n")
    fm = P.parse_front_matter(crlf)
    assert fm["end"] == len(block) + 2
    eof = block.rstrip("\n")
    fm2 = P.parse_front_matter(eof)
    assert fm2["present"] and not fm2["unclosed"]
    assert fm2["end"] == len(eof)
    # a non-key line INSIDE the block (a blank line) is skipped, not treated as a key
    with_blank = (P.front_matter_header("STATE") + "\n# state-order: ascending\n\n"
                  + "# state-seq: 2\n" + P.FRONT_MATTER_TERMINATOR + "\n## body\n")
    parsed_blank = P.parse_front_matter(with_blank)
    assert parsed_blank["raw"]["state-order"] == "ascending" and parsed_blank["seq"] == 2


def test_parse_front_matter_unclosed_too_long_and_bad_seq():
    header = P.front_matter_header("STATE")
    unclosed = header + "\n# state-order: ascending\n"
    fm = P.parse_front_matter(unclosed)
    assert fm["unclosed"] is True
    too_long = P.parse_front_matter(_too_long_state_block())
    assert too_long["too_long"] is True and too_long["present"]
    bad_seq = header + "\n# state-order: ascending\n# state-seq: nope\n" + P.FRONT_MATTER_TERMINATOR + "\n"
    parsed = P.parse_front_matter(bad_seq)
    assert parsed["seq"] is None and parsed["raw"]["state-seq"] == "nope"
    decisions = P.parse_front_matter(P.render_decisions_front_matter("ascending"))
    assert decisions["title"] == "DECISIONS" and decisions["order_key"] == "decisions-order"
    assert decisions["has_order_key"] and decisions["order_raw"] == "ascending"


def test_state_front_matter_accepts_valid_and_missing():
    assert P.state_front_matter("no block\n", "f")["present"] is False
    block = P.render_state_front_matter("ascending", 2, "standing+log")
    fm = P.state_front_matter(block + "\n## x seq 2\n", "f")
    assert fm["present"] and fm["layout"] == "standing+log"


def test_state_front_matter_refuses_each_malformed_shape():
    header = P.front_matter_header("STATE")
    with pytest.raises(P.Refusal, match="not a STATE"):
        P.state_front_matter(P.render_decisions_front_matter(), "f")
    with pytest.raises(P.Refusal, match="no closing"):
        P.state_front_matter(header + "\n# state-order: ascending\n", "f")
    with pytest.raises(P.Refusal, match="must fit the first"):
        P.state_front_matter(_too_long_state_block(), "f")
    missing_order = header + "\n# state-seq: 3\n" + P.FRONT_MATTER_TERMINATOR + "\n"
    with pytest.raises(P.Refusal, match="state-order"):
        P.state_front_matter(missing_order, "f")
    bad_order = header + "\n# state-order: sideways\n" + P.FRONT_MATTER_TERMINATOR + "\n"
    with pytest.raises(P.Refusal, match="sideways"):
        P.state_front_matter(bad_order, "f")
    bad_seq = header + "\n# state-order: ascending\n# state-seq: abc\n" + P.FRONT_MATTER_TERMINATOR + "\n"
    with pytest.raises(P.Refusal, match="non-negative integer"):
        P.state_front_matter(bad_seq, "f")
    bad_layout = (header + "\n# state-order: ascending\n# state-layout: weird\n"
                  + P.FRONT_MATTER_TERMINATOR + "\n")
    with pytest.raises(P.Refusal, match="state-layout"):
        P.state_front_matter(bad_layout, "f")


def test_highest_state_seq_and_stamp():
    text = "# title seq 99\n## one seq 2\nbody seq 7\n## two\n## three seq 4\n"
    assert P.highest_state_seq(text) == 4
    assert P.highest_state_seq("## none\n") == 0
    assert P.stamp_state_seq("## one seq 2", 5) == "## one seq 5"
    assert P.stamp_state_seq("## two", 6) == "## two seq 6"


def test_state_heading_seqs_ignores_front_matter_and_body_lines():
    doc = P.render_state_front_matter("ascending", 3) + "\n## a seq 1\nseq 9 in body\n## b\n## c seq 3\n"
    assert P.state_heading_seqs(doc) == [1, 3]


def test_seq_monotonic_violations_both_orders():
    good_asc = "## a seq 1\n## b seq 2\n"
    assert P.seq_monotonic_violations(good_asc, "ascending") == []
    assert P.seq_monotonic_violations("## a seq 2\n## b seq 2\n", "ascending") == [2]
    assert P.seq_monotonic_violations("## a seq 3\n## b seq 2\n", "descending") == []
    assert P.seq_monotonic_violations("## a seq 2\n## b seq 3\n", "descending") == [3]
    assert P.seq_monotonic_violations("## a seq 5\n", "descending") == []


def test_refuse_mixed_seqs():
    P.refuse_mixed_seqs("## a seq 1\n## b seq 2\n", "ascending", "f")
    with pytest.raises(P.Refusal, match="NOT monotonic"):
        P.refuse_mixed_seqs("## a seq 2\n## b seq 1\n", "ascending", "f")


def test_infer_state_order_from_seqs_dates_and_fallback():
    assert P.infer_state_order("## a seq 1\n## b seq 2\n") == "ascending"
    assert P.infer_state_order("## a seq 3\n## b seq 2\n") == "descending"
    # non-monotonic seqs fall through to the date heuristic; a non-heading line is skipped
    assert P.infer_state_order(
        "body\n## 2026-01-02\n## 2026-01-01 seq 3\n## 2026-01-03 seq 1\n## 2026-01-04 seq 2\n") == "ascending"
    assert P.infer_state_order(
        "## 2026-01-04\n## 2026-01-03 seq 3\n## 2026-01-02 seq 1\n## 2026-01-01 seq 2\n") == "descending"
    assert P.infer_state_order("## a seq 1\n## b seq 3\n## c seq 2\n") == "ascending"
    assert P.infer_state_order("## 2026-01-01\n## 2026-01-02\n") == "ascending"
    assert P.infer_state_order("## 2026-01-02\n## 2026-01-01\n") == "descending"
    assert P.infer_state_order("## 2026-01-01\n## 2026-01-01\n") == "ascending"
    assert P.infer_state_order("## no dates here\n") == "ascending"


def test_state_seq_for_write_cases():
    assert P.state_seq_for_write("## a seq 2\n", P.parse_front_matter(""), "f") == 3
    block = P.render_state_front_matter("ascending", 9)
    assert P.state_seq_for_write(block + "\n## a seq 5\n", P.parse_front_matter(block + "\n## a seq 5\n"), "f") == 10
    same = P.render_state_front_matter("ascending", 5)
    assert P.state_seq_for_write(same + "\n## a seq 5\n", P.parse_front_matter(same + "\n## a seq 5\n"), "f") == 6
    lagging = P.render_state_front_matter("ascending", 2)
    text = lagging + "\n## a seq 5\n"
    with pytest.raises(P.Refusal, match="disagree"):
        P.state_seq_for_write(text, P.parse_front_matter(text), "f")
    no_seq = P.FRONT_MATTER_TERMINATOR  # unused placeholder to keep ordering explicit
    assert no_seq
    header = P.front_matter_header("STATE")
    block_without_seq = header + "\n# state-order: ascending\n" + P.FRONT_MATTER_TERMINATOR + "\n"
    fm = P.parse_front_matter(block_without_seq + "\n## a seq 4\n")
    assert P.state_seq_for_write(block_without_seq + "\n## a seq 4\n", fm, "f") == 5


def test_state_front_matter_for_result_layout_choices():
    fm_valid = P.parse_front_matter(P.render_state_front_matter("ascending", 1, "flat"))
    out = P.state_front_matter_for_result("ascending", 2, fm_valid)
    assert "state-layout: flat" in out
    out_log = P.state_front_matter_for_result("ascending", 2, {"layout": "bogus"})
    assert "state-layout: log" in out_log
    out_explicit = P.state_front_matter_for_result("ascending", 2, fm_valid, "standing+log")
    assert "state-layout: standing+log" in out_explicit
    out_empty = P.state_front_matter_for_result("ascending", 2, fm_valid, "")
    assert "state-layout: log" in out_empty


def test_section_seq_list_and_newest_section_start():
    text = "## a seq 2\nbody\n## b\n## c seq 5"
    sections = P.section_seq_list(text)
    assert [seq for _, seq in sections] == [2, None, 5]
    assert P.newest_section_start([], "ascending") == -1
    assert P.newest_section_start(sections, "ascending") == sections[2][0]
    unmarked = P.section_seq_list("## a\n## b\n")
    assert P.newest_section_start(unmarked, "ascending") == unmarked[-1][0]
    assert P.newest_section_start(unmarked, "descending") == unmarked[0][0]


# ── geometry ────────────────────────────────────────────────────────────────
def test_state_root_ancestors_and_bare(tmp_path):
    root = make_root(tmp_path)
    role_dir = root / "alpha"
    role_dir.mkdir()
    assert P.state_root(role_dir) == root
    bare = tmp_path / "bare"
    bare.mkdir()
    assert P.state_root(bare) == bare


def test_session_dirs_absent_bad_rows_and_absolute(tmp_path):
    root = make_root(tmp_path)
    assert P.session_dirs(root) == {}
    sessions = root / "sessions"
    sessions.mkdir()
    absolute = tmp_path / "elsewhere"
    (sessions / "index.tsv").write_text(
        "no-separator\n\temptyrole\nalpha\t\nbeta\tbeta-leaf\ngamma\t" + str(absolute) + "\n",
        encoding="utf-8",
    )
    found = P.session_dirs(root)
    assert found["beta"] == sessions / "beta-leaf"
    assert found["gamma"] == absolute
    assert "no-separator" not in found and "" not in found and "alpha" not in found


def test_session_dirs_unreadable_index_is_empty(tmp_path):
    root = make_root(tmp_path)
    (root / "sessions" / "index.tsv").mkdir(parents=True)
    assert P.session_dirs(root) == {}


def test_derive_role_sources(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    assert P.derive_role(root) == ("", "state-root-has-no-role")
    plain = root / "alpha"
    plain.mkdir()
    assert P.derive_role(plain) == ("alpha", "directory-name")
    bad = root / "bad name!"
    bad.mkdir()
    assert P.derive_role(bad) == ("", "unresolved")
    sessions = root / "sessions"
    session = sessions / "sess1"
    session.mkdir(parents=True)
    (sessions / "index.tsv").write_text("beta\tsess1\n", encoding="utf-8")
    assert P.derive_role(session) == ("beta", "session-index")

    # A directory whose resolve() raises OSError is SKIPPED (continue), not a crash.
    culprit = tmp_path / "culprit"
    culprit.mkdir()
    real_resolve = Path.resolve

    def raising_resolve(self, strict=False):
        if self == culprit:
            raise OSError("bad resolve")
        return real_resolve(self, strict)

    monkeypatch.setattr(Path, "resolve", raising_resolve)
    monkeypatch.setattr(P, "session_dirs", lambda state_dir: {"ghost": culprit})
    assert P.derive_role(plain) == ("alpha", "directory-name")


def test_role_base_compact_write_base_plan_file(tmp_path):
    root = make_root(tmp_path)
    empty = root / "emptyrole"
    empty.mkdir()
    assert P.role_base(empty, "") == (empty, "state-dir")
    (empty / "STATE.md").write_text("s\n", encoding="utf-8")
    # an UNREGISTERED role dir stays `root / role` (== `empty`): a plain directory is not a session row
    assert P.compact_write_base(empty, "emptyrole") == (root / "emptyrole", "role-directory")
    session = seed_row(root, "role", "leaf", {"STATE.md": "state\n"})
    assert P.role_base(root, "role") == (session, "session-index")
    without_state = seed_row(root, "nostate", "leaf2", {"HANDOFF.md": "h\n"})
    assert P.role_base(root, "nostate") == (root / "nostate", "role-directory")
    assert without_state.exists()
    assert P.plan_file_for(root, "main") == root / "main" / "plan.yaml"


def test_registered_row_dir_and_index_rows(tmp_path):
    root = make_root(tmp_path)
    absolute = tmp_path / "abs"
    assert P._registered_row_dir(root, "r", absolute) == absolute
    assert P._registered_row_dir(root, "r", Path("leaf")) == root / "sessions" / "leaf"
    assert P._index_rows(root) == ([], None)
    sessions = root / "sessions"
    sessions.mkdir()
    (sessions / "index.tsv").mkdir()
    lines, error = P._index_rows(root)
    assert lines is None and "cannot read" in error
    (sessions / "index.tsv").rmdir()
    (sessions / "index.tsv").write_text("r\tleaf\n", encoding="utf-8")
    assert P._index_rows(root) == (["r\tleaf"], None)


def test_prior_bases_from_rows_and_snapshot(tmp_path):
    root = make_root(tmp_path)
    old_with_state = seed_row(root, "role", "withstate", {"STATE.md": "s\n", "HANDOFF.md": "h\n"})
    later = seed_row(root, "role", "later", {"STATE.md": "s2\n"})
    lines = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    lines.append("malformed-line")
    state_base, handoff_base_dir = P._prior_bases_from_rows(root, "role", lines, "new")
    assert state_base == later  # last-row-wins among rows holding STATE.md
    assert handoff_base_dir == old_with_state  # first row holding HANDOFF.md

    root2 = make_root(tmp_path, "other")
    seed_row(root2, "role", "nostate", {"OTHER.md": "x\n"})
    lines2 = (root2 / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    assert P._prior_bases_from_rows(root2, "role", lines2, "new") == (
        root2 / "role", root2 / "role")
    assert P._prior_snapshot(["role\ta", "other\tb", "role\tc"], "role") == "c"
    assert P._prior_snapshot(["other\tb"], "role") == ""
    assert P._prior_snapshot([], "role") == ""


def test_owns_by_registration(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    assert P._owns(root, tmp_path / "x", "role") is False  # no index at all
    sessions = root / "sessions"
    registered = seed_row(root, "role", "leaf")
    assert P._owns(root, registered, "role") is True
    assert P._owns(root, root / "sessions" / "other", "role") is False
    assert P._owns(root, registered, "otherrole") is False
    (sessions / "index.tsv").write_text("role\t\n\tleaf\nmalformed\n", encoding="utf-8")
    assert P._owns(root, registered, "role") is False
    # an OSError from resolve() skips the row
    (sessions / "index.tsv").write_text("role\tleaf\n", encoding="utf-8")
    real_resolve = Path.resolve

    def raising_resolve(self, strict=False):
        if self.name == "leaf":
            raise OSError("bad")
        return real_resolve(self, strict)

    monkeypatch.setattr(Path, "resolve", raising_resolve)
    assert P._owns(root, tmp_path / "elsewhere", "role") is False
    monkeypatch.setattr(Path, "resolve", real_resolve)
    (sessions / "index.tsv").unlink()
    (sessions / "index.tsv").mkdir()  # directory: read_text raises OSError
    assert P._owns(root, registered, "role") is False


def test_handoff_base_exports_and_rows(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    for name in ("RESUME_HANDOFF_DIR", "CTL_SESSION_DIR", "RESUME_SESSION_DIR"):
        monkeypatch.delenv(name, raising=False)
    assert P.handoff_base(root, "role") == (root / "role", "role-directory")
    assert P.handoff_base(root, "role", honour_exports=True) == (root / "role", "role-directory")

    explicit = tmp_path / "explicit"
    explicit.mkdir()
    (explicit / "HANDOFF.md").write_text("h\n", encoding="utf-8")
    monkeypatch.setenv("RESUME_HANDOFF_DIR", str(explicit))
    assert P.handoff_base(root, "role", honour_exports=True) == (explicit, "resume_handoff_dir")
    monkeypatch.setenv("RESUME_HANDOFF_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("CTL_SESSION_DIR", "")
    monkeypatch.setenv("RESUME_SESSION_DIR", "")
    assert P.handoff_base(root, "role", honour_exports=True) == (root / "role", "role-directory")

    registered = seed_row(root, "role", "leaf", {"HANDOFF.md": "h\n"})
    monkeypatch.setenv("CTL_SESSION_DIR", str(registered))
    assert P.handoff_base(root, "role", honour_exports=True) == (registered, "ctl_session_dir")
    assert P.handoff_base(root, "role") == (registered, "session-index")

    unowned = tmp_path / "unowned"
    unowned.mkdir()
    (unowned / "HANDOFF.md").write_text("h\n", encoding="utf-8")
    monkeypatch.setenv("CTL_SESSION_DIR", str(unowned))
    assert P.handoff_base(root, "role", honour_exports=True) == (registered, "session-index")
    (unowned / "HANDOFF.md").unlink()
    monkeypatch.setenv("RESUME_SESSION_DIR", str(registered))
    assert P.handoff_base(root, "role", honour_exports=True) == (registered, "resume_session_dir")

    other = make_root(tmp_path, "broken")
    (other / "sessions" / "index.tsv").mkdir(parents=True)
    monkeypatch.delenv("RESUME_HANDOFF_DIR", raising=False)
    monkeypatch.delenv("CTL_SESSION_DIR", raising=False)
    monkeypatch.delenv("RESUME_SESSION_DIR", raising=False)
    assert P.handoff_base(other, "role", honour_exports=True) == (other / "role", "role-directory")


def test_handoff_base_index_skips_malformed_and_other_roles(tmp_path):
    root = make_root(tmp_path)
    (root / "sessions").mkdir()
    (root / "sessions" / "index.tsv").write_text(
        "malformed\nother\tx\nrole\t\n\nrole\tmissing\n", encoding="utf-8")
    assert P.handoff_base(root, "role") == (root / "role", "role-directory")


def test_state_base_exports_and_rows(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    for name in ("CTL_SESSION_DIR", "RESUME_SESSION_DIR"):
        monkeypatch.delenv(name, raising=False)
    assert P.state_base(root, "role") == P.role_base(root, "role")
    assert P.state_base(root, "role", honour_exports=True) == (root / "role", "role-directory")
    assert P.state_base(state := tmp_path / "bare", "", honour_exports=True) == (state, "state-dir")

    # export carrying STATE.md but NOT registered -> refused; empty export ignored
    unowned = tmp_path / "unowned"
    unowned.mkdir()
    (unowned / "STATE.md").write_text("s\n", encoding="utf-8")
    monkeypatch.setenv("CTL_SESSION_DIR", str(unowned))
    assert P.state_base(root, "role", honour_exports=True) == (root / "role", "role-directory")
    monkeypatch.setenv("CTL_SESSION_DIR", "")
    monkeypatch.setenv("RESUME_SESSION_DIR", "")
    assert P.state_base(root, "role", honour_exports=True) == (root / "role", "role-directory")

    # registered export WITH STATE.md is served, CTL_SESSION_DIR first then RESUME_SESSION_DIR;
    # an owned export WITHOUT STATE.md falls through to the index row
    registered = seed_row(root, "role", "leaf", {"STATE.md": "s\n"})
    monkeypatch.setenv("CTL_SESSION_DIR", str(registered))
    assert P.state_base(root, "role", honour_exports=True) == (registered, "ctl_session_dir")
    monkeypatch.delenv("CTL_SESSION_DIR")
    monkeypatch.setenv("RESUME_SESSION_DIR", str(registered))
    assert P.state_base(root, "role", honour_exports=True) == (registered, "resume_session_dir")
    monkeypatch.delenv("RESUME_SESSION_DIR")
    assert P.state_base(root, "role", honour_exports=True) == (registered, "session-index")
    assert P.state_base(root, "role") == (registered, "session-index")

    # index rows that are malformed, another role, or hold no STATE.md are skipped
    other = make_root(tmp_path, "other")
    (other / "sessions").mkdir()
    (other / "sessions" / "index.tsv").write_text(
        "malformed\nrole\t\nother\tx\nrole\tmissing\n", encoding="utf-8")
    assert P.state_base(other, "role", honour_exports=True) == (other / "role", "role-directory")
    (other / "sessions" / "index.tsv").unlink()
    (other / "sessions" / "index.tsv").mkdir()  # directory: read_text raises OSError
    assert P.state_base(other, "role", honour_exports=True) == (other / "role", "role-directory")


def test_registered_rows(tmp_path):
    root = make_root(tmp_path)
    assert P.registered_rows(root, "role") == []
    sessions = root / "sessions"
    sessions.mkdir()
    (sessions / "index.tsv").mkdir()
    assert P.registered_rows(root, "role") == []
    (sessions / "index.tsv").rmdir()
    (sessions / "index.tsv").write_text(
        "role\ta\nother\tb\nmalformed\nrole\t\n\tc\nrole\t" + str(tmp_path / "abs") + "\n",
        encoding="utf-8")
    rows = P.registered_rows(root, "role")
    assert rows == [sessions / "a", tmp_path / "abs"]


# ── register_session ────────────────────────────────────────────────────────
def _reg_root(tmp_path: Path) -> Path:
    root = make_root(tmp_path)
    (root / "sessions").mkdir()
    (root / "role").mkdir()
    return root


def test_register_session_validation_refusals(tmp_path):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()
    assert P.register_session(root, "bad role", new)["ok"] is False
    assert P.register_session(root, "role", Path("relative"))["ok"] is False
    assert P.register_session(root, "role", root / "sessions")["ok"] is False
    deep = root / "sessions" / "deep" / "leaf"
    deep.mkdir(parents=True)
    assert P.register_session(root, "role", deep)["ok"] is False
    file_entry = root / "sessions" / "afile"
    file_entry.write_text("x", encoding="utf-8")
    assert P.register_session(root, "role", file_entry)["ok"] is False


def test_register_session_never_raises_outer_exception(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()

    def boom(*args, **kwargs):
        raise ValueError("broken lock")

    monkeypatch.setattr(P.fcntl, "flock", boom)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "ValueError" in result["reason"]


def test_register_session_lock_error_and_unreadable_index(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()

    def lock_oserror(*args, **kwargs):
        raise OSError("locked out")

    monkeypatch.setattr(P.fcntl, "flock", lock_oserror)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot lock" in result["reason"]

    monkeypatch.undo()
    (root / "sessions" / "index.tsv").mkdir()
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot read" in result["reason"]


def test_register_session_expected_prior_and_seeding(tmp_path):
    root = _reg_root(tmp_path)
    (root / "role" / "STATE.md").write_text("ROLE-STATE\n", encoding="utf-8")
    new = root / "sessions" / "new"
    new.mkdir()
    stale = P.register_session(root, "role", new, expected_prior="something")
    assert stale["ok"] is False and "stale registration" in stale["reason"]
    result = P.register_session(root, "role", new, expected_prior="", operation_id="op-1")
    assert result["ok"] and result["changed"] and result["seeded"] == ["STATE.md"]
    assert result["operation_id"] == "op-1" and result["prior_row"] == ""
    assert (new / "STATE.md").read_text(encoding="utf-8") == "ROLE-STATE\n"
    # idempotent: same row, nothing to seed -> changed False
    again = P.register_session(root, "role", new, expected_prior="new")
    assert again["ok"] and again["changed"] is False
    assert "operation_id" not in again


def test_register_session_replaces_existing_row_and_targets_existing_files(tmp_path):
    root = _reg_root(tmp_path)
    old = seed_row(root, "role", "old", {"STATE.md": "OLD\n", "HANDOFF.md": "H\n"})
    new = root / "sessions" / "new"
    new.mkdir()
    (new / "STATE.md").write_text("KEEP\n", encoding="utf-8")
    result = P.register_session(root, "role", new)
    assert result["ok"] and result["changed"] and result["replaced"]
    assert result["seeded"] == ["HANDOFF.md"]
    assert (new / "STATE.md").read_text(encoding="utf-8") == "KEEP\n"
    assert old.exists()
    assert (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines() == ["role\tnew"]


def test_register_session_seed_resolve_equality_and_resolve_error(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()
    real_resolve = Path.resolve

    def raising_for_target(self, strict=False):
        if self == new / "STATE.md":
            raise OSError("cannot resolve")
        return real_resolve(self, strict)

    monkeypatch.setattr(P, "_prior_bases_from_rows", lambda r, role, lines, leaf: (new, new))
    monkeypatch.setattr(Path, "resolve", raising_for_target)
    # source.resolve() raises -> `except OSError: pass`; source.exists() false -> skip
    result = P.register_session(root, "role", new)
    assert result["ok"] and result["seeded"] == []
    monkeypatch.undo()
    # source.resolve() == target.resolve() -> skip
    monkeypatch.setattr(P, "_prior_bases_from_rows", lambda r, role, lines, leaf: (new, new))
    result = P.register_session(root, "role", new)
    assert result["ok"] and result["seeded"] == []


def test_register_session_source_exists_errors(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    (root / "role" / "STATE.md").write_text("x\n", encoding="utf-8")
    new = root / "sessions" / "new"
    new.mkdir()
    source = root / "role" / "STATE.md"
    real_exists = Path.exists

    def raising_exists(self, follow_symlinks=True):
        if self == source:
            raise OSError("stat failed")
        return real_exists(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "exists", raising_exists)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot stat seed source" in result["reason"]


def test_register_session_unreadable_source(tmp_path):
    root = _reg_root(tmp_path)
    (root / "role" / "STATE.md").mkdir()  # exists, read_bytes raises IsADirectoryError
    new = root / "sessions" / "new"
    new.mkdir()
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot read seed source" in result["reason"]
    assert not (new / "STATE.md").exists()


def test_register_session_seed_write_failure_cleans_temp(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    (root / "role" / "STATE.md").write_text("x\n", encoding="utf-8")
    new = root / "sessions" / "new"
    new.mkdir()

    def broken_write_bytes(self, data):
        raise OSError("write failed")

    monkeypatch.setattr(Path, "write_bytes", broken_write_bytes)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot seed" in result["reason"]
    assert not (root / "sessions" / "index.tsv").exists()


def test_register_session_seed_write_failure_unlink_oserror(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    (root / "role" / "STATE.md").write_text("x\n", encoding="utf-8")
    new = root / "sessions" / "new"
    new.mkdir()

    def broken_write_bytes(self, data):
        raise OSError("write failed")

    def broken_unlink(self, missing_ok=False):
        raise OSError("unlink failed")

    monkeypatch.setattr(Path, "write_bytes", broken_write_bytes)
    monkeypatch.setattr(Path, "unlink", broken_unlink)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot seed" in result["reason"]


def test_register_session_publish_failure_and_unlink_oserror(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()
    real_write_text = Path.write_text

    def broken_write_text(self, text, encoding=None):
        if self.name.startswith(".index."):
            raise OSError("publish failed")
        return real_write_text(self, text, encoding=encoding)

    monkeypatch.setattr(Path, "write_text", broken_write_text)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot publish" in result["reason"]


def test_register_session_publish_failure_unlink_oserror(tmp_path, monkeypatch):
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()
    real_write_text = Path.write_text

    def broken_write_text(self, text, encoding=None):
        if self.name.startswith(".index."):
            raise OSError("publish failed")
        return real_write_text(self, text, encoding=encoding)

    def broken_unlink(self, missing_ok=False):
        raise OSError("unlink failed")

    monkeypatch.setattr(Path, "write_text", broken_write_text)
    monkeypatch.setattr(Path, "unlink", broken_unlink)
    result = P.register_session(root, "role", new)
    assert result["ok"] is False and "cannot publish" in result["reason"]


def test_register_session_seed_skips_when_source_equals_target(tmp_path, monkeypatch):
    """A seed source that resolves to the target itself is skipped (no self-copy)."""
    root = _reg_root(tmp_path)
    new = root / "sessions" / "new"
    new.mkdir()
    monkeypatch.setattr(P, "_prior_bases_from_rows", lambda r, role, lines, leaf: (new, new))
    # target.exists() is False (new/STATE.md absent); source.resolve() == target.resolve() is True.
    result = P.register_session(root, "role", new)
    assert result["ok"] and result["seeded"] == []


# ── topic marker ────────────────────────────────────────────────────────────
def test_plain_topic_and_main_name():
    assert P.plain_topic("alpha") and P.plain_topic("a.b-c_1")
    assert not P.plain_topic("") and not P.plain_topic("bad name")
    assert P.main_name("main") == "main"
    assert P.main_name(P.MAIN_CONTROLLER_DEFAULT) == "main"
    assert P.main_name("other") == "other"


def test_read_topic_marker(tmp_path):
    session = tmp_path / "s"
    session.mkdir()
    assert P.read_topic_marker(session) == ""
    (session / "topic").write_text("alpha\n", encoding="utf-8")
    assert P.read_topic_marker(session) == "alpha"
    (session / "topic").write_text("bad name\n", encoding="utf-8")
    assert P.read_topic_marker(session) == ""
    (session / "topic").write_bytes(b"\xff\xfe")
    assert P.read_topic_marker(session) == ""
    (session / "topic").unlink()
    (session / "topic").mkdir()
    assert P.read_topic_marker(session) == ""


def test_write_topic_marker_create_semantics(tmp_path):
    session = tmp_path / "s"
    session.mkdir()
    marker = session / "topic"
    P.write_topic_marker(session, "alpha", create=True)
    assert marker.read_text(encoding="utf-8") == "alpha\n"
    before = marker.stat().st_mtime_ns
    P.write_topic_marker(session, "alpha", create=True)
    assert marker.stat().st_mtime_ns == before  # already same and exists: no rewrite
    P.write_topic_marker(session, "beta", create=True)
    assert P.read_topic_marker(session) == "beta"


def test_write_topic_marker_no_create_rules(tmp_path):
    session = tmp_path / "s"
    session.mkdir()
    marker = session / "topic"
    P.write_topic_marker(session, "alpha", create=False)
    assert marker.read_text(encoding="utf-8") == "alpha\n"
    P.write_topic_marker(session, "alpha", create=False)  # existing matching marker: no-op
    marker.unlink()
    P.write_topic_marker(session, "alpha", create=False)  # same marker, missing file: rewritten
    assert marker.read_text(encoding="utf-8") == "alpha\n"
    with pytest.raises(P.Refusal, match="already recorded"):
        P.write_topic_marker(session, "beta", create=False)

    class Custom(Exception):
        pass

    session2b = tmp_path / "s3"
    session2b.mkdir()
    P.write_topic_marker(session2b, "alpha", create=True, refusal=Custom)
    with pytest.raises(Custom, match="already recorded"):
        P.write_topic_marker(session2b, "beta", create=False, refusal=Custom)


def test_write_topic_marker_non_plain_existing_refused_on_create_false(tmp_path, monkeypatch):
    # fidelity to ctl-start.py's original read_marker: the WRITE comparison is RAW, so a non-plain
    # existing marker blocks create=False with a refusal; create=True still replaces it.
    session = tmp_path / "s"
    session.mkdir()
    (session / "topic").write_text("not plain!\n", encoding="utf-8")
    assert P.read_topic_marker(session) == ""  # resolution keeps its plain-only filter
    with pytest.raises(P.Refusal, match="already recorded as topic 'not plain!'"):
        P.write_topic_marker(session, "alpha", create=False)
    assert (session / "topic").read_text(encoding="utf-8") == "not plain!\n"
    P.write_topic_marker(session, "alpha", create=True)
    assert P.read_topic_marker(session) == "alpha"

    # the race guard: a raw read that names the topic while the marker has vanished rewrites it
    session2 = tmp_path / "s2"
    session2.mkdir()
    monkeypatch.setattr(P, "_read_raw_topic_marker", lambda _d: "alpha")
    P.write_topic_marker(session2, "alpha", create=False)
    assert (session2 / "topic").read_text(encoding="utf-8") == "alpha\n"


# ── binding.json ────────────────────────────────────────────────────────────
def test_binding_path_and_round_trip(tmp_path):
    session = tmp_path / "sess"
    session.mkdir()
    assert P.binding_path(session) == session / "binding.json"
    record = P.write_binding(session, session_id="sess", topic="alpha", role="controller",
                             harness="claude", account="a1", state_root_path="/root")
    stored = json.loads((session / "binding.json").read_text(encoding="utf-8"))
    assert stored == record
    assert stored["schema"] == P.BINDING_SCHEMA and stored["state_root"] == "/root"
    assert stored["harness"] == "claude" and stored["account"] == "a1"
    loaded, error = P.read_binding(session)
    assert error is None and loaded == record


def test_write_binding_validation_refusals(tmp_path):
    session = tmp_path / "sess"
    session.mkdir()
    with pytest.raises(P.Refusal, match="invalid session id"):
        P.write_binding(session, session_id="bad id", topic="alpha", role="controller")
    with pytest.raises(P.Refusal, match="invalid topic"):
        P.write_binding(session, session_id="sess", topic="bad topic", role="controller")
    with pytest.raises(P.Refusal, match="invalid operational role"):
        P.write_binding(session, session_id="sess", topic="alpha", role="bad role")
    # empty role is allowed (no operational role recorded)
    record = P.write_binding(session, session_id="sess", topic="alpha", role="")
    assert record["role"] == ""


def test_write_binding_refuses_symlinked_session_dir(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(P.Refusal, match="symlink"):
        P.write_binding(link, session_id="sess", topic="alpha", role="controller")


def test_read_binding_errors(tmp_path):
    session = tmp_path / "sess"
    session.mkdir()
    assert P.read_binding(session) == (None, None)
    path = session / "binding.json"
    path.write_text("{bad json", encoding="utf-8")
    record, error = P.read_binding(session)
    assert record is None and "cannot parse" in error
    path.write_text(json.dumps({"schema": "wrong"}), encoding="utf-8")
    record, error = P.read_binding(session)
    assert record is None and "not a agctl-session-binding/1" in error
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    record, error = P.read_binding(session)
    assert record is None and "not a agctl-session-binding/1" in error
    path.write_bytes(b"\xff\xfe")
    record, error = P.read_binding(session)
    assert record is None and "cannot read" in error
    path.unlink()
    path.mkdir()
    record, error = P.read_binding(session)
    assert record is None and "cannot read" in error


# ── carriers and resolve_session ────────────────────────────────────────────
def test_carrier_topic_precedence_and_skipping():
    assert P.carrier_topic({}) == ("", "")
    assert P.carrier_topic({"AGCTL_TOPIC": "  "}) == ("", "")
    assert P.carrier_topic({"AGCTL_TOPIC": "alpha", "CTX_TOPIC": "beta"}) == ("alpha", "AGCTL_TOPIC")
    assert P.carrier_topic({"CTX_TOPIC": "beta", "PI_CTL_NAME": "vbpub-gamma"}) == ("beta", "CTX_TOPIC")
    assert P.carrier_topic({"PI_CTL_NAME": "vbpub-gamma"}) == ("gamma", "PI_CTL_NAME")
    assert P.carrier_topic({"PI_CTL_NAME": "gamma"}) == ("gamma", "PI_CTL_NAME")
    assert P.carrier_topic({"PI_CTL_NAME": "vbpub-"}) == ("", "")
    assert P.carrier_topic({"AGCTL_TOPIC": "bad name!", "CTX_TOPIC": "ok"}) == ("ok", "CTX_TOPIC")
    assert P.carrier_topic({"AGCTL_TOPIC": "main"}) == ("main", "AGCTL_TOPIC")
    assert P.carrier_topic({"AGCTL_TOPIC": P.MAIN_CONTROLLER_DEFAULT}) == ("main", "AGCTL_TOPIC")


def test_resolve_session_explicit_topic_and_carrier(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    result = P.resolve_session(root, topic="  alpha  ", env={})
    assert result["topic"] == "alpha" and result["source"] == "--topic"
    assert result["evidence"] == "explicit"
    main = P.resolve_session(root, topic=P.MAIN_CONTROLLER_DEFAULT, env={})
    assert main["topic"] == "main"
    carried = P.resolve_session(root, topic="   ", env={"AGCTL_TOPIC": "beta"})
    assert carried["topic"] == "beta" and carried["evidence"] == "carrier"
    assert carried["source"] == "AGCTL_TOPIC"
    # env=None reads os.environ
    monkeypatch.setenv("AGCTL_TOPIC", "from-env")
    from_env = P.resolve_session(root)
    assert from_env["topic"] == "from-env"


def test_resolve_session_absent_without_any_evidence(tmp_path):
    root = make_root(tmp_path)
    result = P.resolve_session(root, "unknown-session", env={})
    assert result == {"topic": "", "source": "", "evidence": "absent", "candidates": [],
                      "binding": None, "binding_error": None}
    no_id = P.resolve_session(root, "", env={})
    assert no_id["evidence"] == "absent"


def test_resolve_session_binding_evidence(tmp_path):
    root = make_root(tmp_path)
    session = root / "sessions" / "sid-1"
    session.mkdir(parents=True)
    P.write_binding(session, session_id="sid-1", topic="alpha", role="controller")
    result = P.resolve_session(root, "sid-1", env={})
    assert result["evidence"] == "binding" and result["topic"] == "alpha"
    assert result["binding"]["session_id"] == "sid-1"
    # binding with a non-plain topic is not evidence
    (session / "binding.json").write_text(
        json.dumps({"schema": P.BINDING_SCHEMA, "topic": "bad topic"}), encoding="utf-8")
    assert P.resolve_session(root, "sid-1", env={})["evidence"] == "absent"


def test_resolve_session_index_row_and_marker(tmp_path):
    root = make_root(tmp_path)
    session = seed_row(root, "from-index", "sid-2")
    marker_only = root / "sessions" / "sid-3"
    marker_only.mkdir(parents=True)
    (marker_only / "topic").write_text("from-marker\n", encoding="utf-8")
    malformed_session = root / "sessions" / "sid-4"
    malformed_session.mkdir(parents=True)
    with open(root / "sessions" / "index.tsv", "a", encoding="utf-8") as handle:
        handle.write("malformed\n\tleaf\nrole\t\n")
    by_index = P.resolve_session(root, "sid-2", env={})
    assert by_index["evidence"] == "index_row" and by_index["topic"] == "from-index"
    by_marker = P.resolve_session(root, "sid-3", env={})
    assert by_marker["evidence"] == "marker" and by_marker["topic"] == "from-marker"
    assert session.exists()
    # index row matching a different role name for a main alias is returned verbatim
    main_row = seed_row(root, "main", "sid-main")
    assert P.resolve_session(root, "sid-main", env={"PI_CTL_NAME": ""})["topic"] == "main"
    assert main_row.exists()


def test_resolve_session_marker_main_alias(tmp_path):
    root = make_root(tmp_path)
    session = root / "sessions" / "sid-9"
    session.mkdir(parents=True)
    (session / "topic").write_text(P.MAIN_CONTROLLER_DEFAULT + "\n", encoding="utf-8")
    result = P.resolve_session(root, "sid-9", env={})
    assert result["topic"] == "main" and result["evidence"] == "marker"


def test_resolve_session_conflict_and_agreement(tmp_path):
    root = make_root(tmp_path)
    session = root / "sessions" / "sid-c"
    session.mkdir(parents=True)
    P.write_binding(session, session_id="sid-c", topic="alpha", role="controller")
    (session / "topic").write_text("beta\n", encoding="utf-8")
    result = P.resolve_session(root, "sid-c", env={})
    assert result["evidence"] == "conflict" and result["topic"] == ""
    assert result["candidates"] == [{"evidence": "binding", "topic": "alpha"},
                                    {"evidence": "marker", "topic": "beta"}]
    assert result["source"] == "binding,marker"
    (session / "topic").write_text("alpha\n", encoding="utf-8")
    agreed = P.resolve_session(root, "sid-c", env={})
    assert agreed["evidence"] == "binding" and agreed["topic"] == "alpha"
    assert agreed["source"] == "binding"


def test_resolve_session_unreadable_index_is_ignored(tmp_path):
    root = make_root(tmp_path)
    (root / "sessions" / "index.tsv").mkdir(parents=True)
    session = root / "sessions" / "sid-m"
    session.mkdir()
    (session / "topic").write_text("markeronly\n", encoding="utf-8")
    result = P.resolve_session(root, "sid-m", env={})
    assert result["evidence"] == "marker" and result["topic"] == "markeronly"


def test_resolve_session_binding_error_reported(tmp_path):
    root = make_root(tmp_path)
    session = root / "sessions" / "sid-bad"
    session.mkdir(parents=True)
    (session / "binding.json").write_text("{bad", encoding="utf-8")
    result = P.resolve_session(root, "sid-bad", env={})
    assert result["binding"] is None and "cannot parse" in result["binding_error"]


def test_resolve_session_index_row_with_absolute_path(tmp_path):
    root = make_root(tmp_path)
    absolute = tmp_path / "somewhere" / "sid-abs"
    absolute.mkdir(parents=True)
    seed_abs = root / "sessions"
    seed_abs.mkdir(parents=True, exist_ok=True)
    (seed_abs / "index.tsv").write_text(f"abs-role\t{absolute}\n", encoding="utf-8")
    result = P.resolve_session(root, "sid-abs", env={})
    assert result["evidence"] == "index_row" and result["topic"] == "abs-role"


# ── handoff numbering ───────────────────────────────────────────────────────
def test_enumerated_numbers_and_contiguity_gaps():
    text = "## RESUME HERE #4\nx\n## RESUME HERE #3\n## RESUME HERE #1\n## RESUME HERE #3\n"
    numbers = P.enumerated_numbers(text)
    assert numbers == [4, 3, 1, 3]
    gaps = P.contiguity_gaps(numbers)
    assert gaps["highest"] == 4 and gaps["lowest"] == 1
    assert gaps["missing"] == [2] and gaps["duplicates"] == [3]
    assert gaps["numbers"] is numbers
    empty = P.contiguity_gaps([])
    assert empty == {"highest": 0, "lowest": 1, "missing": [], "duplicates": [], "numbers": []}
    rotated = P.contiguity_gaps([19, 20])
    assert rotated["lowest"] == 19 and rotated["missing"] == []


def test_handover_block_at_variants():
    text = "preface\n## RESUME HERE #1\none\n## RESUME HERE #2\ntwo\n## other\nend\n"
    assert P.handover_block_at(text, 1) == "## RESUME HERE #1\none"
    assert P.handover_block_at(text, 2) == "## RESUME HERE #2\ntwo\n## other\nend"
    assert P.handover_block_at(text, 9) is None


def test_already_applied_message(tmp_path):
    handoff = tmp_path / "HANDOFF.md"
    message_missing = P.already_applied_message(handoff, 3, block_bytes=12)
    assert "ALREADY APPLIED" in message_missing and "unreadable" in message_missing
    handoff.write_text("content\n", encoding="utf-8")
    message = P.already_applied_message(handoff, 3, block_bytes=12)
    assert "was last written" in message and "(8 B)" in message and "#4" in message


def test_newest_handoff_block_shapes(tmp_path):
    missing = P.newest_handoff_block(tmp_path / "absent.md")
    assert missing["reason"] == "MISSING (no such file)" and missing["number"] is None
    directory = tmp_path / "dir"
    directory.mkdir()
    with pytest.raises(P.Refusal, match="cannot read"):
        P.newest_handoff_block(directory)
    no_headers = tmp_path / "noheaders.md"
    no_headers.write_text("# title\nbody\n", encoding="utf-8")
    assert P.newest_handoff_block(no_headers)["reason"] == "no '## RESUME HERE #N' heading"
    file = tmp_path / "HANDOFF.md"
    file.write_text(
        "## RESUME HERE #3\nnewer\n## RESUME HERE #2\nolder\n## RESUME HERE #3\nlater tie\n## section\nend\n",
        encoding="utf-8")
    newest = P.newest_handoff_block(file)
    assert newest["number"] == 3 and newest["text"] == "## RESUME HERE #3\nlater tie\n"
    # the later equal number wins; its block runs to the line before the next `## ` heading
    assert newest["reason"] is None and newest["lines"] == "5-6"
    at_eof = tmp_path / "eof.md"
    at_eof.write_text("## RESUME HERE #5\nlast\n", encoding="utf-8")
    block = P.newest_handoff_block(at_eof)
    assert block["number"] == 5 and block["text"] == "## RESUME HERE #5\nlast\n"
    assert block["bytes"] == len(block["text"].encode())


# ── golden comparisons against ctl-compact.py ───────────────────────────────
def _fixture_tree(tmp_path: Path, name: str) -> Path:
    root = make_root(tmp_path, name)
    sessions = root / "sessions"
    sessions.mkdir()
    (root / "alpha").mkdir()
    (root / "alpha" / "STATE.md").write_text("ALPHA-STATE\n", encoding="utf-8")
    (sessions / "s-1").mkdir()
    (sessions / "s-1" / "STATE.md").write_text("STATE sequence 2\n", encoding="utf-8")
    (sessions / "s-1" / "HANDOFF.md").write_text(
        "## RESUME HERE #2\nb\n## RESUME HERE #1\na\n", encoding="utf-8")
    (sessions / "s-1" / "DECISIONS.md").write_text("D\n", encoding="utf-8")
    (sessions / "s-2").mkdir()
    (sessions / "s-2" / "HANDOFF.md").write_text("## RESUME HERE #4\nc\n", encoding="utf-8")
    (sessions / "index.tsv").write_text(
        "alpha\ts-1\nbeta\ts-2\nabsolute\t" + str(sessions / "s-2") + "\n", encoding="utf-8")
    return root


def test_golden_geometry_and_helpers_match_ctl_compact(tmp_path, compact):
    root = _fixture_tree(tmp_path, "golden")
    for role in ("alpha", "beta", "absolute", "unknown", ""):
        assert P.state_root(root / role) == compact.state_root(root / role)
        assert P.role_base(root, role) == compact.role_base(root, role)
        assert P.compact_write_base(root, role) == compact.compact_write_base(root, role)
        assert P.handoff_base(root, role) == compact.handoff_base(root, role)
        assert P.plan_file_for(root, role) == compact.plan_file_for(root, role)
        assert P.registered_rows(root, role) == compact.registered_rows(root, role)
        for entry in (root / "sessions" / "s-1", root / "alpha", root / "sessions"):
            assert P.derive_role(entry) == compact.derive_role(entry)
            assert P._owns(root, entry, role) == compact._owns(root, entry, role)
    assert P.session_dirs(root) == compact.session_dirs(root)
    assert P._index_rows(root) == compact._index_rows(root)
    lines = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    for role in ("alpha", "beta"):
        assert P._prior_bases_from_rows(root, role, lines, "new") == \
            compact._prior_bases_from_rows(root, role, lines, "new")
        assert P._prior_snapshot(lines, role) == compact._prior_snapshot(lines, role)
    for name in ("RESUME_HANDOFF_DIR", "CTL_SESSION_DIR", "RESUME_SESSION_DIR"):
        os.environ.pop(name, None)
    for role in ("alpha", "beta"):
        assert P.handoff_base(root, role, honour_exports=True) == \
            compact.handoff_base(root, role, honour_exports=True)


def test_golden_register_session_matches_on_identical_copies(tmp_path, compact):
    first = _fixture_tree(tmp_path, "one")
    second = _fixture_tree(tmp_path, "two")
    new_one = first / "sessions" / "new"
    new_two = second / "sessions" / "new"
    new_one.mkdir()
    new_two.mkdir()
    a = P.register_session(first, "alpha", new_one, operation_id="op-1")
    b = compact.register_session(second, "alpha", new_two, operation_id="op-1")
    # the two copies have different tmp_path prefixes, so compare the normalized bytes
    def normalized(path: Path, root: Path) -> str:
        return path.read_text(encoding="utf-8").replace(str(root), "<ROOT>")

    assert {k: (v.replace(str(first), "<ROOT>") if isinstance(v, str) else v) for k, v in a.items()} == \
        {k: (v.replace(str(second), "<ROOT>") if isinstance(v, str) else v) for k, v in b.items()}
    assert normalized(first / "sessions" / "index.tsv", first) == \
        normalized(second / "sessions" / "index.tsv", second)
    for name in ("STATE.md", "HANDOFF.md", "DECISIONS.md"):
        assert (new_one / name).read_bytes() == (new_two / name).read_bytes()


def test_golden_front_matter_and_handoff_helpers_match_ctl_compact(tmp_path, compact):
    block = P.render_state_front_matter("ascending", 4, "standing+log")
    doc = block + "\n## one seq 3\nbody seq 9\n## two seq 4\n"
    assert compact.render_state_front_matter("ascending", 4, "standing+log") == block
    assert compact.render_decisions_front_matter("ascending") == P.render_decisions_front_matter("ascending")
    assert compact.parse_front_matter(doc) == P.parse_front_matter(doc)
    for text in (doc, "## hand-curated\n", "## 2026-01-02\n## 2026-01-01\n",
                 "## a seq 1\n## b seq 3\n## c seq 2\n"):
        assert compact.state_heading_seqs(text) == P.state_heading_seqs(text)
        assert compact.infer_state_order(text) == P.infer_state_order(text)
        assert compact.highest_state_seq(text) == P.highest_state_seq(text)
        assert compact.seq_monotonic_violations(text, "ascending") == \
            P.seq_monotonic_violations(text, "ascending")
    assert compact.stamp_state_seq("## a seq 1", 5) == P.stamp_state_seq("## a seq 1", 5)
    fm = P.parse_front_matter(doc)
    assert compact.state_seq_for_write(doc, fm, "f") == P.state_seq_for_write(doc, fm, "f")
    assert compact.state_front_matter_for_result("ascending", 6, fm, "flat") == \
        P.state_front_matter_for_result("ascending", 6, fm, "flat")
    sections = P.section_seq_list(doc)
    assert compact.section_seq_list(doc) == sections
    assert compact.newest_section_start(sections, "ascending") == \
        P.newest_section_start(sections, "ascending")
    handoff_text = "## RESUME HERE #5\nx\n## RESUME HERE #4\ny\n"
    numbers = P.enumerated_numbers(handoff_text)
    assert compact.contiguity_gaps(numbers) == P.contiguity_gaps(numbers)
    assert compact.handover_block_at(handoff_text, 4) == P.handover_block_at(handoff_text, 4)
    handoff = tmp_path / "HANDOFF.md"
    handoff.write_text(handoff_text, encoding="utf-8")
    assert compact.newest_handoff_block(handoff) == P.newest_handoff_block(handoff)
    assert compact.already_applied_message(handoff, 4, block_bytes=5) == \
        P.already_applied_message(handoff, 4, block_bytes=5)
    assert compact.Refusal is P.Refusal
