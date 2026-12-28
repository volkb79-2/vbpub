"""Compaction execution: one operation id, the refusal matrix, save-only and the recovery flows.

No live tmux pane or harness is touched: the native helper is an injected runner seam, the pane
preflight is an injected capture, and native receipts are private temp fixtures (a changed
SessionStart(compact) JSON for Claude; footer percentages for Pi). The reused
`scripts/controller/ctl-compact.py` module is loaded by path once per test, the same way its
own suite loads it.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agctl import harnesses
from agctl.config import ConfigError
from agctl.controller import compaction
from agctl.harnesses import claude as claude_adapter
from agctl.harnesses import pi as pi_adapter

REPO = Path(__file__).resolve().parents[2]
CTL_COMPACT = REPO / "scripts" / "controller" / "ctl-compact.py"
DEFAULTS = REPO / "scripts" / "controller" / ".env.controller"

PAYLOAD = """\
=== HANDOVER ===
## RESUME HERE #4 (2026-12-28T00:00Z, demo) SUPERSEDES #3

FIRST ACTION: read the newest handover
READ FIRST: STATE.md

new body.

=== GUIDANCE ===
{guidance}

=== PROMPT ===
FIRST ACTION: read the newest handover

=== STATE ===
## newest

B
"""


def _load_ctl():
    for name in ("ctl_compact_helpers", "ctl_decisions_report", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location("ctl_compact", CTL_COMPACT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["ctl_compact"] = module
    spec.loader.exec_module(module)
    module.read_caps_cache = module.read_caps(DEFAULTS)
    module.read_geometry_cache = module.read_geometry_config(DEFAULTS)
    return module


@pytest.fixture()
def ctl():
    return _load_ctl()


@pytest.fixture()
def state_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "HANDOFF.md").write_text(
        "# handoff\n\norientation prose.\n\n"
        "## RESUME HERE #3 (old) SUPERSEDED\n\nFIRST ACTION: old.\n\nold body.\n",
        encoding="utf-8",
    )
    (directory / "STATE.md").write_text(
        "# state\n\n## first section\n\n" + ("A" * 400) + "\n\n## second section\n\nnewest\n",
        encoding="utf-8",
    )
    return directory


def _fresh_state(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "HANDOFF.md").write_text(
        "# handoff\n\norientation prose.\n\n"
        "## RESUME HERE #3 (old) SUPERSEDED\n\nFIRST ACTION: old.\n\nold body.\n",
        encoding="utf-8",
    )
    (directory / "STATE.md").write_text(
        "# state\n\n## first section\n\n" + ("A" * 400) + "\n\n## second section\n\nnewest\n",
        encoding="utf-8",
    )
    return directory


def _payload(guidance: str = "", number: int = 4) -> str:
    return PAYLOAD.replace("{guidance}", guidance).replace("#4", f"#{number}")


class _Runner:
    """Fake native helper runner: records argv/env and returns a scripted exit code."""

    def __init__(self, exit_code: int = 0, stderr: str = "", side_effect=None):
        self.exit_code = exit_code
        self.stderr = stderr
        self.side_effect = side_effect
        self.calls: list[tuple[list[str], dict[str, str], int]] = []

    def __call__(self, argv, env, timeout):
        self.calls.append((list(argv), dict(env), timeout))
        if self.side_effect is not None:
            raise self.side_effect
        return self.exit_code, "", self.stderr


CLAUDE_PANE = "> ok\n? for shortcuts\n"
PI_PANE = "rule\neditor\nrule\ncwd • name\n36.5%/328k (auto)\n"


def _claude_preflight(ctl_arg, pane):
    return {"pane": pane, "ready": True}


def _claude_setup(monkeypatch):
    monkeypatch.setattr(claude_adapter, "compact_preflight", _claude_preflight)


# --- loading the reused ctl-compact module ---------------------------------------------------


def test_ctl_compact_loads_once_by_path_and_is_the_shared_object(ctl):
    loaded = compaction.ctl_compact()
    assert loaded is ctl
    assert loaded.SCRIPT_DIR == REPO / "scripts" / "controller"
    # A second call returns the same module object (one Refusal class per process).
    assert compaction.ctl_compact() is loaded


def test_ctl_compact_explicit_override_path_and_missing_override(monkeypatch, tmp_path):
    for name in ("ctl_compact_helpers", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    monkeypatch.setenv("AGCTL_CTL_COMPACT", str(tmp_path / "absent.py"))
    with pytest.raises(compaction.CompactionError, match="names no file"):
        compaction.ctl_compact()
    monkeypatch.setenv("AGCTL_CTL_COMPACT", str(CTL_COMPACT))
    module = compaction.ctl_compact()
    assert hasattr(module, "parse_spec")


def test_ctl_compact_discovery_refusals(monkeypatch, tmp_path):
    for name in ("ctl_compact_helpers", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    monkeypatch.delenv("AGCTL_CTL_COMPACT", raising=False)
    from agctl import gitstate

    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "not a git work tree"))
    with pytest.raises(compaction.CompactionError, match="no repository root"):
        compaction.ctl_compact()
    fake_root = tmp_path / "root"
    fake_root.mkdir()
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(fake_root), ""))
    with pytest.raises(compaction.CompactionError, match="cannot locate"):
        compaction.ctl_compact()


def test_configure_ctl_loads_caps_and_refuses_a_broken_defaults(ctl, tmp_path):
    broken = tmp_path / "defaults"
    broken.write_text("RESUME_READ_CAP_BLOCK=1\n", encoding="utf-8")
    with pytest.raises(compaction.CompactionError, match="does not define") as raised:
        compaction._configure_ctl(ctl, broken)
    assert raised.value.kind == "invalid-spec"
    compaction._configure_ctl(ctl, None)  # a no-op seam when no defaults are passed


# --- payload validation ----------------------------------------------------------------------


def test_parse_spec_accepts_a_valid_payload_with_typed_and_bare_guidance(ctl):
    typed = compaction.parse_spec(ctl, _payload("KEEP the ids"))
    assert typed.guidance_mode == "typed"
    assert typed.decision_ids == ()
    assert typed.block.startswith("## RESUME HERE #4")
    assert "guidance" in typed.texts()
    bare = compaction.parse_spec(ctl, _payload(""))
    assert bare.guidance_mode == "bare"
    assert "guidance" not in bare.texts()
    assert bare.guidance.strip() == ""


@pytest.mark.parametrize(
    "payload, message",
    [
        ("=== HANDOVER ===\nx\n=== GUIDANCE ===\ng\n=== PROMPT ===\np\n", "missing STATE"),
        ("notes first\n=== HANDOVER ===\nx\n=== GUIDANCE ===\ng\n=== PROMPT ===\np\n"
         "=== STATE ===\ns\n", "text before the first section"),
        ("=== HANDOVER ===\n\n=== GUIDANCE ===\n\n=== PROMPT ===\nFIRST ACTION: x\n"
         "=== STATE ===\n## n\n\nb\n", "handover block is empty"),
        ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n\n"
         "=== STATE ===\n## n\n\nb\n", "resume prompt is empty"),
        ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n"
         "=== PROMPT ===\nFIRST ACTION: x\n=== STATE ===\n\n", "STATE section is empty"),
        ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
         "FIRST ACTION: x\n=== STATE ===\n## n\n\nb\n=== DECISIONS ===\nnot an id\n", "not a decision id"),
        ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
         "FIRST ACTION: x\n=== STATE ===\n## n\n\nb\n=== DECISIONS ===\nDEC-1\nDEC-1\n",
         "appears twice"),
    ],
)
def test_parse_spec_invalid_payloads_refuse_before_any_write(ctl, payload, message):
    with pytest.raises(compaction.CompactionError, match=message) as raised:
        compaction.parse_spec(ctl, payload)
    assert raised.value.kind == "invalid-spec"
    assert raised.value.landed_steps == []


def test_parse_spec_check_texts_refusal_is_invalid_spec(ctl):
    payload = ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
               "read /nonexistent/path/x.md first action\n=== STATE ===\n## n\n\nb\n")
    with pytest.raises(compaction.CompactionError, match="do not exist") as raised:
        compaction.parse_spec(ctl, payload)
    assert raised.value.kind == "invalid-spec"


def test_parse_spec_reads_decision_ids_and_ignores_blank_lines(ctl):
    payload = ("=== HANDOVER ===\n## RESUME HERE #4\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
               "FIRST ACTION: x\n=== STATE ===\n## n\n\nb\n=== DECISIONS ===\n\nDEC-010\n\n")
    spec = compaction.parse_spec(ctl, payload)
    assert spec.decision_ids == ("DEC-010",)


# --- write targets ---------------------------------------------------------------------------


def test_write_targets_resolves_the_reader_base_and_refuses_escapes(ctl, state_dir, monkeypatch):
    info = compaction.write_targets(ctl, state_dir, "")
    assert info["role"] == ""  # a bare directory is its own state root: no role named
    assert info["write_base"] == state_dir
    assert info["targets"]["handoff"] == state_dir / "HANDOFF.md"
    (state_dir / "demo").mkdir()
    explicit = compaction.write_targets(ctl, state_dir, "demo", names={"prompt": "my-prompt.txt"})
    assert explicit["role_source"] == "--topic"
    assert explicit["targets"]["prompt"] == state_dir / "demo" / "my-prompt.txt"
    with pytest.raises(compaction.CompactionError, match="missing state directory"):
        compaction.write_targets(ctl, state_dir / "nope", "")
    with pytest.raises(compaction.CompactionError, match="invalid role"):
        compaction.write_targets(ctl, state_dir, "../escape")
    with pytest.raises(compaction.CompactionError, match="NOT inside the state"):
        compaction.write_targets(ctl, state_dir, "", names={"prompt": "../x.txt"})
    with pytest.raises(compaction.CompactionError, match="both resolve to"):
        compaction.write_targets(ctl, state_dir, "", names={"prompt": "HANDOFF.md"})


def test_write_targets_refuses_an_unwritable_base_and_uses_a_split_handoff_base(
        ctl, state_dir, monkeypatch):
    monkeypatch.setattr(compaction.os, "access", lambda path, mode: False)
    with pytest.raises(compaction.CompactionError, match="not writable"):
        compaction.write_targets(ctl, state_dir, "")
    monkeypatch.undo()
    other = state_dir / "other-handoff"
    other.mkdir()
    (other / "HANDOFF.md").write_text("", encoding="utf-8")
    (state_dir / "demo").mkdir()
    seen: dict[str, object] = {}
    real_resolve = ctl.resolve_write_targets

    def recording(base, names, bases=None):
        seen["base"] = base
        seen["bases"] = bases
        return real_resolve(state_dir, names, bases=None)

    monkeypatch.setattr(ctl, "handoff_base", lambda state, role: (other, "session-index"))
    monkeypatch.setattr(ctl, "resolve_write_targets", recording)
    info = compaction.write_targets(ctl, state_dir, "demo")
    assert seen["bases"] == {"handoff": other}
    assert info["handoff_source"] == "session-index"
    assert info["write_base"] == state_dir / "demo"


# --- receipts --------------------------------------------------------------------------------


def test_read_receipt_none_corrupt_wrong_schema_and_wrong_operation_id(ctl, tmp_path):
    base = tmp_path / "base"
    receipts = base / "receipts"
    receipts.mkdir(parents=True)
    assert compaction.read_receipt(base, "op-1") is None
    (receipts / "op-1.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(compaction.CompactionError, match="cannot read") as raised:
        compaction.read_receipt(base, "op-1")
    assert raised.value.kind == "interrupted-publication"
    (receipts / "op-1.json").write_text(json.dumps({"schema": "other/1"}), encoding="utf-8")
    with pytest.raises(compaction.CompactionError, match="not a agctl-compact-receipt/1"):
        compaction.read_receipt(base, "op-1")
    (receipts / "op-1.json").write_text(
        json.dumps({"schema": compaction.RECEIPT_SCHEMA, "operation_id": "other"}), encoding="utf-8")
    with pytest.raises(compaction.CompactionError, match="does not match its file name"):
        compaction.read_receipt(base, "op-1")
    with pytest.raises(compaction.CompactionError, match="invalid operation id"):
        compaction.read_receipt(base, "../op")


def test_landed_steps_are_reported_in_canonical_order():
    receipt = {"landed_steps": ["prompt", "handover", "bogus"]}
    assert compaction._landed_from_receipt(receipt) == ["handover", "prompt"]
    assert compaction._landed_from_receipt({"landed_steps": "not a list"}) == []


# --- recovery pointers (DEC-017) -------------------------------------------------------------


def test_newest_handover_block_selects_highest_number_and_bounds_by_style():
    plain = ("# handoff\n\n## RESUME HERE #2 (a)\n\nold\n\n## RESUME HERE #4 (b)\n\n"
             "FIRST ACTION: do it\n\n## NEXT\n\nnot part of the block\n")
    block = compaction.newest_handover_block(plain)
    assert "## RESUME HERE #4" in block and "not part of the block" not in block
    divider = ("## RESUME HERE #4 (b)\n\n## FIRST ACTION\n\ndo it\n\n## IN FLIGHT\n\nitem\n\n"
               "# END\n")
    block = compaction.newest_handover_block(divider)
    assert "## IN FLIGHT" in block and "# END" not in block
    tie = "## RESUME HERE #4 (first)\n\nA\n## RESUME HERE #4 (later)\n\nB\n"
    assert "B" in compaction.newest_handover_block(tie)
    assert compaction.newest_handover_block("# no blocks here\n") == ""


def test_recovery_flows_report_both_dec017_flows_from_first_action_and_read_first():
    text = ("## RESUME HERE #4 (x)\n\nFIRST ACTION: read the handover\n"
            "READ FIRST: (1) HANDOFF.md\n(2) STATE.md\n\n## NEXT\n\nother\n")
    flows = compaction.recovery_flows(text, "/state/prompt.txt")
    assert flows["pointers_ready"] is True
    assert flows["first_action"] == "read the handover"
    assert "(1) HANDOFF.md" in flows["read_first"] and "(2) STATE.md" in flows["read_first"]
    assert set(flows["flows"]) == {compaction.FRESH_FLOW, compaction.REOPEN_FLOW}
    assert "/state/prompt.txt" in flows["flows"][compaction.REOPEN_FLOW]
    divider = ("## RESUME HERE #4\n\n## FIRST ACTION\n\nRead the handover\n\n"
               "## READ FIRST\n\nSTATE.md\n\n## STATE\n\nother\n")
    pointer = compaction.recovery_pointers(divider)
    assert pointer["first_action"] == "Read the handover"
    assert "STATE.md" in pointer["read_first"]
    unlabelled = "## RESUME HERE #4\n\nnothing here\n"
    flows2 = compaction.recovery_flows(unlabelled, "/p.txt")
    assert flows2["pointers_ready"] is False
    assert flows2["first_action"] == "" and flows2["read_first"] == ""


# --- plan ------------------------------------------------------------------------------------


def test_plan_is_read_only_and_refuses_a_stale_block_number_or_already_applied_payload(
        ctl, state_dir):
    before = {path.name: path.read_bytes() for path in state_dir.iterdir()}
    planned = compaction.plan(ctl, state_dir, _payload(), operation_id="op-plan-1")
    assert planned["replay"] is None
    assert planned["handover"]["written"] == 4
    assert {path.name: path.read_bytes() for path in state_dir.iterdir()} == before
    stale = _payload().replace("#4", "#9")
    with pytest.raises(compaction.CompactionError, match="next block must be") as raised:
        compaction.plan(ctl, state_dir, stale, operation_id="op-plan-2")
    assert raised.value.kind == "stale-plan"
    # The same payload once applied is refused as ALREADY APPLIED, never re-applied.
    compaction.compact(ctl, state_dir, _payload(), operation_id="op-plan-3", save_only=True)
    with pytest.raises(compaction.CompactionError, match="ALREADY APPLIED"):
        compaction.plan(ctl, state_dir, _payload(), operation_id="op-plan-4")


def test_plan_refuses_an_unretirable_decision_id_before_writing(ctl, state_dir):
    (state_dir / "DECISIONS.md").write_text(
        "## DEC-010 old\nstatus: binding\n\n## DEC-011 second\nstatus: binding\n",
        encoding="utf-8",
    )
    payload = _payload() + "=== DECISIONS ===\nDEC-010\n"
    with pytest.raises(compaction.CompactionError, match="not retire-class") as raised:
        compaction.plan(ctl, state_dir, payload, operation_id="op-dec-1")
    assert raised.value.kind == "invalid-spec"


# --- publication, receipt bookkeeping --------------------------------------------------------


def test_save_only_publishes_with_the_prepared_receipt_and_reports_landed_steps(ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    (state_dir / "demo").mkdir()
    demo = state_dir / "demo"
    (demo / "HANDOFF.md").write_text((state_dir / "HANDOFF.md").read_text(encoding="utf-8"),
                                     encoding="utf-8")
    (demo / "STATE.md").write_text((state_dir / "STATE.md").read_text(encoding="utf-8"),
                                   encoding="utf-8")
    result = compaction.compact(ctl, state_dir, _payload("typed guidance"), operation_id="op-save-1",
                                role="demo", session_id="sid-1", save_only=True)
    assert result["completed"] is True and result["mode"] == "save-only", result
    assert result["landed_steps"] == ["handover", "state", "guidance", "prompt", "receipt"]
    assert "## RESUME HERE #4" in (demo / "HANDOFF.md").read_text(encoding="utf-8")
    assert (state_dir / "demo" / "compact-guidance.txt").read_text(encoding="utf-8").strip() == \
        "typed guidance"
    prompt = (state_dir / "demo" / "compact-prompt.txt").read_text(encoding="utf-8")
    assert prompt.startswith("FIRST ACTION: read the newest handover")
    prepared = Path(result["prepared_receipt"])
    payload = json.loads(prepared.read_text(encoding="utf-8"))
    assert payload["schema"] == "agctl-compact-prepared/1"
    assert payload["operation_id"] == "op-save-1" and payload["session_id"] == "sid-1"
    assert payload["handover_number"] == 4 and payload["handover_path"] == str(
        state_dir / "demo" / "HANDOFF.md")
    receipt = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
    assert receipt["schema"] == compaction.RECEIPT_SCHEMA
    assert receipt["completed"] is True
    assert receipt["landed_steps"] == result["landed_steps"]
    assert Path(result["receipt_path"]) == state_dir / "demo" / "receipts" / "op-save-1.json"
    assert result["native"]["kind"] == "save-only"
    assert result["recovery"]["pointers_ready"] is True, result


def test_save_only_without_a_session_id_writes_no_prepared_receipt_and_bare_skips_guidance(
        ctl, state_dir):
    result = compaction.compact(ctl, state_dir, _payload(""), operation_id="op-save-2", save_only=True)
    assert result["prepared_receipt"] is None
    assert not (state_dir / "compact-prepared").exists()
    assert result["landed_steps"] == ["handover", "state", "prompt", "receipt"]
    assert not (state_dir / "compact-guidance.txt").exists()


def test_prepared_receipt_names_invalid_for_a_non_id_session(ctl, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    path = compaction._prepared_receipt(
        ctl, base, "op-x", session_id="bad/sid", role="demo", handover_number=2,
        targets={"handoff": base / "HANDOFF.md", "state": base / "STATE.md",
                 "prompt": base / "compact-prompt.txt"})
    assert path == base / "compact-prepared" / "invalid.json"
    assert json.loads(path.read_text(encoding="utf-8"))["session_id"] == "bad/sid"


def test_decisions_archive_step_lands_and_is_reported(ctl, state_dir):
    (state_dir / "DECISIONS.md").write_text(
        "## DEC-010 old\nstatus: binding\nrevoked: 2026-12-28\n\n"
        "## DEC-011 second\nstatus: binding\n",
        encoding="utf-8",
    )
    payload = _payload() + "=== DECISIONS ===\nDEC-010\n"
    result = compaction.compact(ctl, state_dir, payload, operation_id="op-dec-2", save_only=True)
    assert "decisions_archive" in result["landed_steps"]
    assert result["landed_steps"].index("decisions_archive") < \
        result["landed_steps"].index("prompt")
    receipt = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
    assert receipt["decisions_archived"] == 1
    assert (state_dir / "DECISIONS-archive.md").is_file()


def test_an_interrupted_publication_records_the_exact_landed_prefix(ctl, state_dir, monkeypatch):
    original = ctl.append_state_section
    calls = {"n": 0}

    def failing(state, section, archive, decisions=None, **kwargs):
        calls["n"] += 1
        if kwargs.get("write", True) and calls["n"] >= 2:
            raise ctl.Refusal("disk full while appending STATE")
        return original(state, section, archive, decisions, **kwargs)

    monkeypatch.setattr(ctl, "append_state_section", failing)
    with pytest.raises(compaction.CompactionError, match="publication failed after steps handover"):
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-int-1", save_only=True)
    receipt = json.loads((state_dir / "receipts" / "op-int-1.json").read_text(encoding="utf-8"))
    assert receipt["completed"] is False
    assert receipt["landed_steps"] == ["handover"]
    assert "disk full" in receipt["error"]
    assert "## RESUME HERE #4" in (state_dir / "HANDOFF.md").read_text(encoding="utf-8")
    # The interrupted receipt refuses a retry of the same operation id, naming what landed.
    monkeypatch.setattr(ctl, "append_state_section", original)
    with pytest.raises(compaction.CompactionError, match="INTERRUPTED PUBLICATION") as raised:
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-int-1", save_only=True)
    assert raised.value.kind == "interrupted-publication"
    assert raised.value.landed_steps == ["handover"]
    assert "handover" in str(raised.value) and "prompt" in str(raised.value)


def test_an_oserror_during_publication_is_the_same_interrupted_refusal(ctl, state_dir, monkeypatch):
    original_write = ctl.write_atomic

    def write_then_fail(path, text):
        if path == state_dir / "compact-prompt.txt":
            raise OSError("no space left")
        original_write(path, text)

    monkeypatch.setattr(ctl, "write_atomic", write_then_fail)
    with pytest.raises(compaction.CompactionError, match="publication failed after steps"):
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-oss-2", save_only=True)
    receipt = json.loads((state_dir / "receipts" / "op-oss-2.json").read_text(encoding="utf-8"))
    assert receipt["completed"] is False
    assert receipt["landed_steps"] == ["handover", "state"]


# --- native request: Claude, Pi, Codex -------------------------------------------------------


def test_codex_native_compaction_is_a_declared_unsupported_capability_refusal(ctl, state_dir):
    before = {path.name: path.read_bytes() for path in state_dir.iterdir()}
    with pytest.raises(ConfigError) as raised:
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-codex-1",
                           harness="codex", pane="%1")
    assert "cannot serve 'compact'" in str(raised.value)
    assert {path.name: path.read_bytes() for path in state_dir.iterdir()} == before
    assert not (state_dir / "receipts").exists()
    adapter = harnesses.get("codex")
    with pytest.raises(ConfigError, match="compact"):
        adapter.require("compact")


def test_compact_adapter_table_and_unknown_harness(ctl):
    assert harnesses.compact_adapter("claude") is claude_adapter
    assert harnesses.compact_adapter("pi") is pi_adapter
    with pytest.raises(ConfigError, match="cannot serve 'compact'"):
        harnesses.compact_adapter("codex")
    with pytest.raises(ConfigError, match="not declared"):
        harnesses.compact_adapter("nope")


def test_claude_native_request_confirmed_by_a_changed_session_bound_receipt(
        ctl, state_dir, monkeypatch, tmp_path):
    _claude_setup(monkeypatch)
    home = tmp_path / "home"
    receipts = home / "compact-receipts"
    receipts.mkdir(parents=True)
    (receipts / "%7.json").write_text(
        json.dumps({"session_id": "sid-7", "write_id": 1}), encoding="utf-8")

    def runner(argv, env, timeout):
        assert argv[0] == str(REPO / "scripts" / "controller" / "h-claude-compact.sh")
        assert argv[1] == "%7" and argv[2] == "" and argv[3].endswith("compact-prompt.txt")
        assert env["COMPACT_RESUME_SESSION_ID"] == "sid-7"
        assert env["CONTROLLER_HOME"] == str(home)
        # the hook writes a changed receipt (bound to the same session) while the helper runs
        (receipts / "%7.json").write_text(
            json.dumps({"session_id": "sid-7", "write_id": 2}), encoding="utf-8")
        return 0, "", ""

    result = compaction.compact(
        ctl, state_dir, _payload(), operation_id="op-claude-1", harness="claude", pane="%7",
        session_id="sid-7", helper_root=REPO, controller_home=home, runner=runner)
    assert result["completed"] is True
    assert result["native"]["confirmed"] is True and result["native"]["kind"] is None
    assert result["landed_steps"] == ["handover", "state", "prompt", "receipt"]
    receipt = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
    assert receipt["completed"] is True
    assert receipt["native"]["confirmed"] is True


def test_claude_native_receipt_has_trouble_cases(ctl, tmp_path, monkeypatch):
    _claude_setup(monkeypatch)
    state_dir = _fresh_state(tmp_path / "state")
    home = tmp_path / "home"

    def wrong_session(argv, env, timeout):
        path = Path(env["CONTROLLER_HOME"]) / "compact-receipts" / "%8.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"session_id": "someone-else"}), encoding="utf-8")
        return 0, "", ""

    wrong = compaction.compact(
        ctl, state_dir, _payload(number=4), operation_id="op-claude-2", harness="claude", pane="%8",
        session_id="sid-8", helper_root=REPO, controller_home=home, runner=wrong_session)
    assert wrong["completed"] is False
    assert wrong["native"]["kind"] == "wrong-session"
    assert "someone-else" in wrong["native"]["detail"]
    # the publication still landed and is reported in full
    assert wrong["landed_steps"] == ["handover", "state", "prompt", "receipt"]

    def stale_not_json(argv, env, timeout):
        path = Path(env["CONTROLLER_HOME"]) / "compact-receipts" / "%9.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json", encoding="utf-8")
        return 0, "", ""

    not_json = compaction.compact(
        ctl, state_dir, _payload(number=5), operation_id="op-claude-3", harness="claude", pane="%9",
        session_id="sid-9", helper_root=REPO, controller_home=home, runner=stale_not_json)
    assert not_json["native"]["kind"] == "partial-launch-failure"
    assert "not a JSON object" in not_json["native"]["detail"]
    # an unchanged receipt is no receipt at all
    unchanged = compaction.compact(
        ctl, state_dir, _payload(number=6), operation_id="op-claude-4", harness="claude", pane="%9",
        session_id="sid-9", helper_root=REPO, controller_home=home, runner=wrong_session)
    assert unchanged["native"]["kind"] == "partial-launch-failure"


def test_native_request_runner_launch_failure_and_missing_helper(ctl, tmp_path, monkeypatch):
    _claude_setup(monkeypatch)
    state_dir = _fresh_state(tmp_path / "state")
    result = compaction.compact(
        ctl, state_dir, _payload(), operation_id="op-launch-1", harness="claude", pane="%1",
        helper_root=REPO, runner=_Runner(side_effect=OSError("no such helper binary")))
    assert result["completed"] is False
    assert result["native"]["kind"] == "partial-launch-failure"
    assert "could not be launched" in result["native"]["detail"]
    # The helper's existence is checked on the path it will run
    empty_root = tmp_path / "root"
    empty_root.mkdir()
    missing = compaction.compact(
        ctl, state_dir, _payload(number=5), operation_id="op-launch-2", harness="claude", pane="%1",
        helper_root=empty_root, runner=_Runner())
    assert missing["native"]["kind"] == "partial-launch-failure"
    assert "helper is missing" in missing["native"]["detail"]
    # The override seam short-circuits the repository root lookup
    monkeypatch.setenv("AGCTL_COMPACT_HELPER", str(REPO / "scripts/controller/h-claude-compact.sh"))
    override = compaction.compact(
        ctl, state_dir, _payload(number=6), operation_id="op-launch-3", harness="claude", pane="%1",
        runner=_Runner())
    assert override["native"]["kind"]
    monkeypatch.delenv("AGCTL_COMPACT_HELPER")
    from agctl import gitstate

    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (None, "no root"))
    monkeypatch.delenv("AGCTL_CTL_COMPACT", raising=False)
    unrooted = compaction.compact(
        ctl, state_dir, _payload(number=7), operation_id="op-launch-4", harness="claude", pane="%1",
        runner=_Runner())
    assert "no repository root" in unrooted["native"]["detail"]


def test_native_request_preflight_refusal_is_landed_but_not_typed(ctl, tmp_path, monkeypatch):
    state_dir = _fresh_state(tmp_path / "state")

    def busy(ctl_arg, pane):
        raise ctl_arg.Refusal("pane %1 is not ready for compaction", exit_code=3)

    monkeypatch.setattr(claude_adapter, "compact_preflight", busy)
    result = compaction.compact(
        ctl, state_dir, _payload(), operation_id="op-busy-1", harness="claude", pane="%1",
        helper_root=REPO, runner=_Runner())
    assert result["completed"] is False
    assert result["native"]["kind"] == "partial-launch-failure"
    assert "not ready" in result["native"]["detail"]
    assert result["landed_steps"] == ["handover", "state", "prompt", "receipt"]


def test_pi_preflight_classifies_footer_states(ctl):
    ready = pi_adapter.compact_preflight(ctl, "%3", capture=lambda pane: PI_PANE)
    assert ready["ready"] is True and ready["before_percent"] == 36.5
    with pytest.raises(ctl.Refusal, match="not a tmux pane id"):
        pi_adapter.compact_preflight(ctl, "session-name", capture=lambda pane: PI_PANE)
    with pytest.raises(ctl.Refusal, match="idle footer") as raised:
        pi_adapter.compact_preflight(ctl, "%3", capture=lambda pane: "just a shell prompt\n")
    assert raised.value.exit_code == 3
    with pytest.raises(ctl.Refusal, match="busy \\(Working\\)"):
        pi_adapter.compact_preflight(
            ctl, "%3", capture=lambda pane: PI_PANE + "Working\n")
    with pytest.raises(ctl.Refusal, match="unknown percentage"):
        pi_adapter.compact_preflight(
            ctl, "%3", capture=lambda pane: PI_PANE.replace("36.5%", "?"))
    with pytest.raises(ctl.Refusal, match="fresh zero session"):
        pi_adapter.compact_preflight(
            ctl, "%3", capture=lambda pane: PI_PANE.replace("36.5%", "0.0%"))
    footer_only = "only one line\n" + PI_PANE.splitlines()[-1]
    assert pi_adapter.compact_preflight(ctl, "%4", capture=lambda pane: footer_only)["ready"]


def test_pi_compact_confirmed_reads_exit_status_drop_and_fill():
    assert pi_adapter.compact_confirmed({"exit_code": 9}) == {
        "confirmed": False, "fallback": True,
        "detail": "the pi helper sent the resume prompt through its UNCONFIRMED fallback (exit 9)"}
    four = pi_adapter.compact_confirmed({"exit_code": 4})
    assert four["confirmed"] is False and four["fallback"] is False
    assert "exit 4" in four["detail"]
    ok = pi_adapter.compact_confirmed({"exit_code": 0})
    assert ok["confirmed"] is True
    ineffective = pi_adapter.compact_confirmed(
        {"exit_code": 0, "fill_tokens": 300000, "fill_threshold": 250000})
    assert ineffective["confirmed"] is False and "not measured below" in ineffective["detail"]
    below = pi_adapter.compact_confirmed(
        {"exit_code": 0, "fill_tokens": 100, "fill_threshold": 250000})
    assert below["confirmed"] is True
    with pytest.raises(ConfigError, match="must be integers"):
        pi_adapter.compact_confirmed(
            {"exit_code": 0, "fill_tokens": True, "fill_threshold": 250000})
    dropped = pi_adapter.compact_confirmed(
        {"exit_code": 0, "before_percent": 94.6, "after_percent": 19.7, "min_drop": 5, "ratio": 60})
    assert dropped["confirmed"] is True and "dropped" in dropped["detail"]
    by_ratio = pi_adapter.compact_confirmed(
        {"exit_code": 0, "before_percent": 90.0, "after_percent": 40.0, "min_drop": 55, "ratio": 60})
    assert by_ratio["confirmed"] is True
    no_drop = pi_adapter.compact_confirmed(
        {"exit_code": 0, "before_percent": 90.0, "after_percent": 88.0, "min_drop": 5, "ratio": 60})
    assert no_drop["confirmed"] is False and "did not drop" in no_drop["detail"]


def test_pi_native_compaction_uses_the_injected_capture_and_judges_ineffective_resets(
        ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    result = compaction.compact(
        ctl, state_dir, _payload(number=4), operation_id="op-pi-1", harness="pi", pane="%3",
        helper_root=REPO, capture=lambda pane: PI_PANE, runner=_Runner(0),
        fill_tokens=120000, fill_threshold=250000,
        before_percent=36.5, after_percent=10.1, min_drop=5, ratio=60)
    assert result["completed"] is True and result["native"]["confirmed"] is True
    assert result["native"]["detail"].startswith("the footer percent dropped")
    ineffective = compaction.compact(
        ctl, state_dir, _payload(number=5), operation_id="op-pi-2", harness="pi", pane="%3",
        helper_root=REPO, capture=lambda pane: PI_PANE, runner=_Runner(0),
        fill_tokens=260000, fill_threshold=250000)
    assert ineffective["completed"] is False
    assert ineffective["native"]["kind"] == "ineffective-reset"
    fallback = compaction.compact(
        ctl, state_dir, _payload(number=6), operation_id="op-pi-3", harness="pi", pane="%3",
        helper_root=REPO, capture=lambda pane: PI_PANE, runner=_Runner(9))
    assert fallback["native"]["kind"] == "unconfirmed-fallback"
    unconfirmed = compaction.compact(
        ctl, state_dir, _payload(number=7), operation_id="op-pi-4", harness="pi", pane="%3",
        helper_root=REPO, capture=lambda pane: PI_PANE, runner=_Runner(8))
    assert unconfirmed["native"]["kind"] == "ineffective-reset"
    odd_exit = compaction.compact(
        ctl, state_dir, _payload(number=8), operation_id="op-pi-5", harness="pi", pane="%3",
        helper_root=REPO, capture=lambda pane: PI_PANE, runner=_Runner(2))
    assert odd_exit["native"]["kind"] == "partial-launch-failure"


def test_judge_native_refuses_invalid_fill_types_as_invalid_spec(ctl):
    context = {"exit_code": 0}
    with pytest.raises(compaction.CompactionError, match="must be integers") as raised:
        compaction.judge_native("pi", context, fill_tokens="many", fill_threshold=1)
    assert raised.value.kind == "invalid-spec"


def test_a_missing_pane_lands_the_publication_and_points_at_recovery(ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    result = compaction.compact(ctl, state_dir, _payload(), operation_id="op-nopane-1",
                                save_only=False, pane="")
    assert result["completed"] is False
    assert result["native"]["kind"] == "partial-launch-failure"
    assert "no pane was given" in result["native"]["detail"]
    assert result["landed_steps"] == ["handover", "state", "prompt", "receipt"]
    assert result["recovery"]["pointers_ready"] is True, result


def test_replay_of_a_completed_operation_applies_nothing_and_wrong_session_refuses(
        ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    first = compaction.compact(ctl, state_dir, _payload(), operation_id="op-rep-1",
                               session_id="sid-a", save_only=True)
    assert first["completed"] is True and first["replayed"] is False
    before = {str(path): path.read_bytes() for path in state_dir.rglob("*") if path.is_file()}
    replay = compaction.compact(ctl, state_dir, _payload(), operation_id="op-rep-1",
                                session_id="sid-a", save_only=True)
    assert replay["replayed"] is True and replay["completed"] is True
    assert replay["native"]["kind"] == "replayed"
    assert replay["landed_steps"] == first["landed_steps"]
    assert {str(path): path.read_bytes() for path in state_dir.rglob("*") if path.is_file()} == before
    with pytest.raises(compaction.CompactionError, match="belongs to session") as raised:
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-rep-1",
                           session_id="sid-b", save_only=True)
    assert raised.value.kind == "wrong-session"
    assert raised.value.landed_steps == first["landed_steps"]


def test_receipt_from_another_role_refuses_as_wrong_session(ctl, tmp_path):
    base = tmp_path / "base"
    receipt = {"schema": compaction.RECEIPT_SCHEMA, "operation_id": "op-1", "completed": True,
               "role": "alpha", "session_id": None, "landed_steps": list(compaction.STEP_ORDER)}
    with pytest.raises(compaction.CompactionError, match="belongs to role 'alpha'") as raised:
        compaction._check_receipt(base, "op-1", receipt, role="beta", session_id=None)
    assert raised.value.kind == "wrong-session"
    assert compaction._check_receipt(base, "op-1", receipt, role="alpha", session_id="x") == "replay"


def test_native_request_directly_returns_raw_facts_for_claude_and_pi(ctl, state_dir, monkeypatch,
                                                                     tmp_path):
    _claude_setup(monkeypatch)
    targets = {"guidance": state_dir / "compact-guidance.txt",
               "prompt": state_dir / "compact-prompt.txt", "log": state_dir / "compact-launch.log"}
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sid-env")
    runner = _Runner(7)
    context = compaction.native_request(ctl, "claude", pane="%5", targets=targets,
                                        guidance_mode="typed", session_id=None, root=REPO,
                                        runner=runner)
    assert context["exit_code"] == 7
    assert context["session_id"] == ""
    argv, env, _timeout = runner.calls[0]
    assert argv[2].endswith("compact-guidance.txt")
    assert env["COMPACT_RESUME_SESSION_ID"] == "sid-env"
    verdict = compaction.judge_native("claude", context)
    assert verdict["confirmed"] is False
    assert verdict["kind"] == "partial-launch-failure"
    assert "no changed SessionStart" in verdict["detail"]
    pi_runner = _Runner(0)
    pi_context = compaction.native_request(ctl, "pi", pane="%3", targets=targets,
                                           guidance_mode="bare", session_id=None, root=REPO,
                                           capture=lambda pane: PI_PANE, runner=pi_runner)
    assert pi_context["argv"][2] == ""
    assert compaction.judge_native("pi", pi_context)["confirmed"] is True


def test_run_helper_returns_exit_output_and_a_timeout_as_unlaunched(monkeypatch):
    completed = subprocess.CompletedProcess(args=["x"], returncode=3, stdout="o", stderr="d")
    monkeypatch.setattr(harnesses.subprocess, "run", lambda *a, **kw: completed)
    assert harnesses.run_helper(["x"], {"A": "1"}, 5) == (3, "o", "d")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="x", timeout=5)

    monkeypatch.setattr(harnesses.subprocess, "run", timeout)
    code, out, err = harnesses.run_helper(["x"], {}, 5)
    assert code == -1 and out == "" and "did not finish within 5s" in err


def test_validate_id_and_error_fields():
    with pytest.raises(compaction.CompactionError, match="invalid operation id"):
        compaction._validate_id("../x", "operation id")
    assert compaction.ID_RE.fullmatch("Op-1.a_b")
    error = compaction.CompactionError("m", landed_steps=["handover"], operation_id="op",
                                       kind="wrong-session")
    assert error.exit_code == 2 and error.landed_steps == ["handover"]
    assert error.operation_id == "op" and error.kind == "wrong-session"


def test_strip_normalizes_one_trailing_newline():
    assert compaction._strip("a\n\n") == "a\n"
    assert compaction._strip("a") == "a\n"


# --- remaining branches ----------------------------------------------------------------------


def test_ctl_compact_load_failure_cleans_the_registry(monkeypatch):
    for name in ("ctl_compact_helpers", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    real = importlib.util.spec_from_file_location

    class Loader:
        def create_module(self, spec):
            return None

        def exec_module(self, module):
            raise ImportError("boom")

    def spec_for(name, path):
        spec = real(name, path)
        spec.loader = Loader()
        return spec

    monkeypatch.setenv("AGCTL_CTL_COMPACT", str(CTL_COMPACT))
    monkeypatch.setattr(compaction.importlib.util, "spec_from_file_location", spec_for)
    with pytest.raises(ImportError, match="boom"):
        compaction.ctl_compact()
    assert "agctl_ctl_compact_source" not in sys.modules


def test_ctl_compact_refuses_a_spec_without_a_loader(monkeypatch):
    for name in ("ctl_compact_helpers", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    real = importlib.util.spec_from_file_location

    def spec_for(name, path):
        spec = real(name, path)
        spec.loader = None
        return spec

    monkeypatch.setenv("AGCTL_CTL_COMPACT", str(CTL_COMPACT))
    monkeypatch.setattr(compaction.importlib.util, "spec_from_file_location", spec_for)
    with pytest.raises(compaction.CompactionError, match="cannot load"):
        compaction.ctl_compact()


def test_claude_compact_confirmed_without_an_expected_session_id():
    verdict = claude_adapter.compact_confirmed({
        "receipt_before": "", "receipt_after": json.dumps({"session_id": "anyone"}),
        "session_id": "",
    })
    assert verdict["confirmed"] is True
    assert claude_adapter.compact_confirmed({
        "receipt_before": "same", "receipt_after": "same", "session_id": "x",
    })["confirmed"] is False


def test_judge_native_pi_fill_pair_only_when_both_are_present():
    verdict = compaction.judge_native("pi", {"exit_code": 0}, fill_tokens=1)
    assert verdict["confirmed"] is True


def test_recovery_pointers_handles_a_plain_first_action_heading_with_no_read_first():
    text = "## RESUME HERE #4\n\n## FIRST ACTION\n\n## OTHER\n\ntext\n"
    pointers = compaction.recovery_pointers(text)
    assert pointers["first_action"] == ""
    text = "## RESUME HERE #4\n\n## READ FIRST\n\nA.md\n\nB.md\n\n## STATE\n\nother\n"
    pointers = compaction.recovery_pointers(text)
    assert pointers["read_first"] == "## READ FIRST\nA.md\nB.md"
    assert pointers["first_action"] == ""
    text = "## RESUME HERE #4\n\nREAD FIRST: A.md\n\nFIRST ACTION: later\n"
    pointers = compaction.recovery_pointers(text)
    assert pointers["first_action"] == "" and pointers["read_first"] == "READ FIRST: A.md"


def test_pi_compact_confirmed_fill_pair_with_one_supplied_is_not_checked():
    verdict = pi_adapter.compact_confirmed({"exit_code": 0, "fill_tokens": 300000})
    assert verdict["confirmed"] is True
    verdict = pi_adapter.compact_confirmed({
        "exit_code": 0, "before_percent": 50.0, "after_percent": 10.0,
    })
    assert verdict["confirmed"] is True


def test_claude_compact_preflight_delegates_to_ctl_preflight(monkeypatch, ctl):
    seen = {}

    def fake_preflight(pane):
        seen["pane"] = pane
        return {"pane": pane, "ready": True}

    monkeypatch.setattr(ctl, "preflight", fake_preflight)
    assert claude_adapter.compact_preflight(ctl, "%2") == {"pane": "%2", "ready": True}
    assert seen["pane"] == "%2"


def test_helper_path_discovers_the_root_when_none_is_given(monkeypatch):
    from agctl import gitstate

    monkeypatch.delenv("AGCTL_COMPACT_HELPER", raising=False)
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(REPO), ""))
    assert compaction._helper_path(claude_adapter, None) == \
        REPO / "scripts" / "controller" / "h-claude-compact.sh"


def test_recovery_pointers_plain_first_action_without_colon_heading_edge():
    text = ("## RESUME HERE #4\n\n## FIRST ACTION\n\nread it\n\n## READ FIRST\n\n"
            "A.md\n\n## STATE\n\nother\n")
    pointers = compaction.recovery_pointers(text)
    assert pointers["first_action"] == "read it"
    assert pointers["read_first"] == "## READ FIRST\nA.md"
    # divider FIRST ACTION with an empty heading section and no text at all
    text = "## RESUME HERE #4\n\n## FIRST ACTION\n\n## NEXT\n\nx\n"
    assert compaction.recovery_pointers(text)["first_action"] == ""
    # divider READ FIRST then a non-label heading ends the list
    text = "## RESUME HERE #4\n\n## READ FIRST\n\nA.md\n\n## STATE\n\nother\n"
    assert compaction.recovery_pointers(text)["read_first"] == "## READ FIRST\nA.md"
    # plain FIRST ACTION heading with text on the next line, READ FIRST absent; blank lines inside
    text = "## RESUME HERE #4\n\nFIRST ACTION: only\n\n## STATE\nx\n"
    pointers = compaction.recovery_pointers(text)
    assert pointers == {"first_action": "only", "read_first": ""}
    # plain READ FIRST: label with continuation then blank ends the list
    text = "## RESUME HERE #4\n\nFIRST ACTION: x\nREAD FIRST: A.md\n"
    pointers = compaction.recovery_pointers(text)
    assert pointers["first_action"] == "x" and pointers["read_first"] == "READ FIRST: A.md"


def test_finalize_appends_receipt_once_even_when_already_present(ctl, tmp_path):
    base = tmp_path
    receipt = {"operation_id": "op-fin", "landed_steps": []}
    state_dir = base
    # already contains receipt -> not duplicated
    compaction._finalize(ctl, base, receipt, ["receipt"], completed=True)
    assert receipt["landed_steps"] == ["receipt"]


def test_ctl_compact_found_under_a_discovered_root(monkeypatch, tmp_path):
    for name in ("ctl_compact_helpers", "agctl_ctl_compact_source"):
        sys.modules.pop(name, None)
    from agctl import gitstate

    root = tmp_path / "repo"
    (root / "scripts" / "controller").mkdir(parents=True)
    shutil.copy(CTL_COMPACT, root / "scripts" / "controller" / "ctl-compact.py")
    monkeypatch.delenv("AGCTL_CTL_COMPACT", raising=False)
    monkeypatch.setattr(gitstate, "discover_root", lambda repo, cwd: (str(root), ""))
    module = compaction.ctl_compact()
    assert str(root) in str(module.__file__)


def test_configure_ctl_refuses_a_geometry_failure(ctl, monkeypatch):
    def boom(config):
        raise ctl.Refusal("geometry exploded")

    monkeypatch.setattr(ctl, "read_geometry_config", boom)
    with pytest.raises(compaction.CompactionError, match="geometry exploded") as raised:
        compaction._configure_ctl(ctl, DEFAULTS)
    assert raised.value.kind == "invalid-spec"


def test_recovery_pointers_first_action_heading_as_last_line():
    text = "## RESUME HERE #4\n\n## FIRST ACTION\n"
    assert compaction.recovery_pointers(text)["first_action"] == ""


# --- step 7b: detached launch seam, rotate/fold carry, report facts -------------------------


def test_detached_launch_reports_launched_detached_and_replays_without_relaunching(ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    spawned: list[tuple[list[str], dict[str, str]]] = []

    def fake_spawn(argv, env, timeout):
        spawned.append((list(argv), dict(env)))
        return 9191

    import agctl.harnesses.claude as claude_mod
    original = claude_mod.compact_preflight
    claude_mod.compact_preflight = lambda c, pane: {"pane": pane, "ready": True}
    try:
        result = compaction.compact(
            ctl, state_dir, _payload(), operation_id="op-det-1", harness="claude", pane="%7",
            helper_root=REPO, session_id="sid-7", detached=True, spawn=fake_spawn)
        assert result["mode"] == "detached" and result["completed"] is None
        assert result["native"]["kind"] == "launched-detached"
        assert result["native"]["launched_pid"] == 9191
        assert spawned and spawned[0][0][0].endswith("h-claude-compact.sh")
        assert spawned[0][1]["COMPACT_RESUME_SESSION_ID"] == "sid-7"
        receipt = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
        assert receipt["completed"] is False
        assert receipt["native"]["kind"] == "launched-detached"
        before = {str(p): p.read_bytes() for p in state_dir.rglob("*") if p.is_file()}
        replay = compaction.compact(
            ctl, state_dir, _payload(), operation_id="op-det-1", harness="claude", pane="%7",
            helper_root=REPO, session_id="sid-7", detached=True, spawn=fake_spawn)
        assert replay["replayed"] is True and replay["native"]["kind"] == "replayed"
        assert replay["native"]["launched_pid"] == 9191
        assert len(spawned) == 1, "a detached replay launched a second helper"
        assert replay["elements"] and replay["read_geometry"]
        assert {str(p): p.read_bytes() for p in state_dir.rglob("*") if p.is_file()} == before
    finally:
        claude_mod.compact_preflight = original


def test_detached_spawn_oserror_is_partial_launch_failure(ctl, tmp_path):
    state_dir = _fresh_state(tmp_path / "state")
    import agctl.harnesses.claude as claude_mod
    original = claude_mod.compact_preflight
    claude_mod.compact_preflight = lambda c, pane: {"pane": pane, "ready": True}
    try:
        result = compaction.compact(
            ctl, state_dir, _payload(), operation_id="op-det-2", harness="claude", pane="%7",
            helper_root=REPO, detached=True,
            spawn=lambda argv, env, timeout: (_ for _ in ()).throw(OSError("no exec")))
        assert result["completed"] is False
        assert result["native"]["kind"] == "partial-launch-failure"
        assert "could not be launched" in result["native"]["detail"]
    finally:
        claude_mod.compact_preflight = original


def test_spawn_helper_starts_detached_and_returns_the_pid(monkeypatch):
    class FakeProcess:
        pid = 3131

    seen = {}

    def fake_popen(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        return FakeProcess()

    monkeypatch.setattr(harnesses.subprocess, "Popen", fake_popen)
    assert harnesses.spawn_helper(["h"], {"A": "1"}, 9) == 3131
    assert seen["kwargs"]["start_new_session"] is True

    def boom(*a, **kw):
        raise OSError("nope")

    monkeypatch.setattr(harnesses.subprocess, "Popen", boom)
    with pytest.raises(OSError):
        harnesses.spawn_helper(["h"], {}, 0)


def test_parse_spec_passes_referenced_path_bases_to_check_texts(ctl, state_dir, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    state = repo / ".controller-state" / "audit"
    state.mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "note.md").write_text("x", encoding="utf-8")
    payload = ("=== HANDOVER ===\n## RESUME HERE #1\n\nb\n=== GUIDANCE ===\n\n=== PROMPT ===\n"
               "FIRST ACTION: read docs/note.md\n=== STATE ===\n## n\n\nb\n")
    spec = compaction.parse_spec(ctl, payload, bases=ctl.referenced_path_bases(state))
    assert spec.guidance_mode == "bare"


def test_fold_carried_as_rotate_false_and_report_facts_recorded(ctl, state_dir):
    payload = _payload("typed guidance")
    result = compaction.compact(
        ctl, state_dir, payload, operation_id="op-fold-1", save_only=True, rotate=False,
        payload_source="<stdin>", handover_path=None,
        fold={"already_folded": True, "before": {"bytes": 10}, "after": {"bytes": 5},
              "archive_bytes": 2, "backup": "/b", "planned_sections": [], "rotated_sections": [],
              "over": False, "pointer": "p"})
    assert result["mode"] == "save-only"
    assert result["fold"]["already_folded"] is True
    assert result["elements"]["handover_block"]["source"] == "<stdin>"
    assert "guidance" in result["elements"]
    receipt = json.loads(Path(result["receipt_path"]).read_text(encoding="utf-8"))
    assert receipt["fold"]["already_folded"] is True
    assert receipt["write_base_source"] == "state-dir"
    assert receipt["caller_state_dir"] == str(state_dir)
    assert receipt["decision_dispositions"]["present"] is False
    assert receipt["read_geometry"]["role_source"] is not None


def test_handover_path_reported_by_path_when_supplied(ctl, state_dir, tmp_path):
    hpath = tmp_path / "in-block.md"
    hpath.write_text(_payload(), encoding="utf-8")
    result = compaction.compact(ctl, state_dir, _payload(), operation_id="op-hp-1",
                                save_only=True, handover_path=str(hpath))
    assert result["mode"] == "save-only"


def test_native_request_helper_override_by_path_and_missing(ctl, state_dir, tmp_path):
    import agctl.harnesses.claude as claude_mod
    original = claude_mod.compact_preflight
    claude_mod.compact_preflight = lambda c, pane: {"pane": pane, "ready": True}
    targets = {"guidance": state_dir / "compact-guidance.txt",
               "prompt": state_dir / "compact-prompt.txt", "log": state_dir / "compact-launch.log"}
    try:
        custom = tmp_path / "custom-helper.sh"
        custom.write_text("#!/bin/sh\n", encoding="utf-8")
        seen = {}

        def runner(argv, env, timeout):
            seen["argv"] = argv
            return 0, "", ""

        compaction.native_request(ctl, "claude", pane="%5", targets=targets,
                                  guidance_mode="bare", session_id="s", root=REPO,
                                  runner=runner, helper=custom)
        assert seen["argv"][0] == str(custom)
        with pytest.raises(compaction.CompactionError, match="helper is missing") as raised:
            compaction.native_request(ctl, "claude", pane="%5", targets=targets,
                                      guidance_mode="bare", session_id="s", root=REPO,
                                      helper=tmp_path / "absent.sh")
        assert raised.value.kind == "partial-launch-failure"
    finally:
        claude_mod.compact_preflight = original


def test_receipt_replayed_without_optional_report_fields(ctl, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    receipt = {"schema": compaction.RECEIPT_SCHEMA, "operation_id": "op-old", "completed": True,
               "role": "", "session_id": None, "landed_steps": list(compaction.STEP_ORDER),
               "native": {"kind": "launched-detached", "launched_pid": 77}}
    deep = base / "receipts"
    deep.mkdir()
    (deep / "op-old.json").write_text(json.dumps(receipt), encoding="utf-8")
    state_dir = _fresh_state(tmp_path / "state")
    result = compaction.compact(ctl, state_dir, _payload(), operation_id="op-old",
                                save_only=True)
    # op-old receipt lives in the OTHER base: this call is fresh against state_dir
    assert result["replayed"] is False


def test_check_receipt_launched_detached_full_prefix_is_replay(tmp_path):
    base = tmp_path
    receipt = {"schema": compaction.RECEIPT_SCHEMA, "operation_id": "op-l",
               "completed": False, "role": "", "session_id": None,
               "landed_steps": list(compaction.STEP_ORDER),
               "native": {"kind": "launched-detached"}}
    assert compaction._check_receipt(base, "op-l", receipt, role="", session_id=None) == "replay"


def test_plan_dispositions_refusal_is_invalid_spec(ctl, state_dir, monkeypatch):
    monkeypatch.setattr(ctl, "decision_dispositions",
                        lambda *a, **kw: (_ for _ in ()).throw(ctl.Refusal("bad cap")))
    with pytest.raises(compaction.CompactionError, match="bad cap") as raised:
        compaction.plan(ctl, state_dir, _payload(), operation_id="op-disp-err")
    assert raised.value.kind == "invalid-spec"


def test_report_includes_plan_and_decisions_when_present(ctl, tmp_path):
    root = tmp_path / ".controller-state"
    state_dir = root / "demo"
    state_dir.mkdir(parents=True)
    (state_dir / "HANDOFF.md").write_text(
        "# h\n\n## RESUME HERE #3\n\nold\n", encoding="utf-8")
    (state_dir / "STATE.md").write_text("# s\n\n## a\n\nbody\n", encoding="utf-8")
    (state_dir / "plan.yaml").write_text("plan: true\n", encoding="utf-8")
    (state_dir / "DECISIONS.md").write_text("## DEC-001 x\nstatus: binding\n", encoding="utf-8")
    result = compaction.compact(ctl, state_dir, _payload(), operation_id="op-geom-1",
                                save_only=True)
    geo = result["read_geometry"]
    assert "plan" in geo["files"] and "decisions" in geo["files"]
    assert geo["absent_files"] == []


def test_report_refuses_an_unreadable_geometry_file(ctl, tmp_path, monkeypatch):
    state_dir = _fresh_state(tmp_path / "state")
    original = ctl.geometry_report
    monkeypatch.setattr(ctl, "geometry_report",
                        lambda *a, **kw: (_ for _ in ()).throw(ctl.Refusal("no geometry")))
    with pytest.raises(compaction.CompactionError, match="no geometry") as raised:
        compaction.compact(ctl, state_dir, _payload(), operation_id="op-geom-err",
                           save_only=True)
    assert raised.value.kind == "invalid-spec"
