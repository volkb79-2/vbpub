"""CLI-level tests for `nyxloom-harness extract` and `nyxloom-harness extract-lossless`,
exercising harness_main() end to end (argparse -> cmd_extract/
cmd_extract_lossless) rather than calling session_extract functions
directly -- covers the --until wiring and the extract-lossless dispatch
these two commands own.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path

import pytest
from nyxloom.cli_harness import main as harness_main
from nyxloom.session_extract import follow as follow_mod
from nyxloom.session_extract import read_since_marker
from nyxloom.session_extract import stats as stats_mod
from nyxloom.session_extract.locate import escape_cwd

from nyxloom import cli


def _rec(**kw):
    base = {"parentUuid": None, "sessionId": "s1", "isSidechain": False}
    base.update(kw)
    return base


def _write_claude_code_fixture(tmp_path: Path) -> Path:
    records = [
        _rec(type="mode", mode="normal"),
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "please look into this"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [
                 {"type": "text", "text": "Let me check."},
                 {"type": "tool_use", "id": "tu1", "name": "Bash", "input": {
                     "command": "ls", "description": "List the working tree",
                 }},
             ]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu1", "content": "file1\nfile2"},
             ]}),
        _rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:03Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Status\n\nDone -- everything landed, main clean at `abc123`."
             )}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def _write_codex_fixture(tmp_path: Path) -> Path:
    lines = [
        {"timestamp": "2026-01-01T00:00:00Z", "ordinal": 0, "type": "session_meta",
         "payload": {"session_id": "abc", "cli_version": "0.149.0"}},
        {"timestamp": "2026-01-01T00:00:01Z", "ordinal": 1, "type": "event_msg",
         "payload": {"type": "user_message", "message": "hi"}},
    ]
    fp = tmp_path / "rollout.jsonl"
    fp.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return fp


def _write_pi_fixture(tmp_path: Path) -> Path:
    records = [
        {"type": "session", "version": 3, "id": "pi-session", "cwd": str(tmp_path)},
        {
            "type": "message", "id": "entry001", "parentId": None,
            "timestamp": "2026-01-01T00:00:00.000Z",
            "message": {"role": "user", "content": "Please find the Pi needle"},
        },
        {
            "type": "message", "id": "entry002", "parentId": "entry001",
            "timestamp": "2026-01-01T00:00:01.000Z",
            "message": {"role": "assistant", "content": [
                {"type": "text", "text": "I found the matching record."},
            ]},
        },
    ]
    fp = tmp_path / "pi-session.jsonl"
    fp.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return fp


def _write_current_codex_fixture(tmp_path: Path) -> Path:
    """A small cli_version >= 0.147 rollout, matching real Codex records."""
    lines = [
        {
            "timestamp": "2026-09-17T00:00:00Z",
            "ordinal": 0,
            "type": "session_meta",
            "payload": {
                "session_id": "current-codex-session",
                "id": "current-codex-session",
                "cli_version": "0.154.0",
                "thread_source": "user",
                "source": "exec",
            },
        },
        {
            "timestamp": "2026-09-17T00:00:01Z",
            "ordinal": 1,
            "type": "event_msg",
            "payload": {
                "type": "item_completed",
                "item": {
                    "type": "UserMessage",
                    "content": [{"type": "text", "text": "current Codex request"}],
                },
            },
        },
        {
            "timestamp": "2026-09-17T00:00:02Z",
            "ordinal": 2,
            "type": "event_msg",
            "payload": {
                "type": "item_completed",
                "item": {
                    "type": "AgentMessage",
                    "content": [{
                        "type": "Text",
                        "text": "current Codex response with a verified checkpoint",
                    }],
                },
            },
        },
        {
            "timestamp": "2026-09-17T00:00:03Z",
            "ordinal": 3,
            "type": "event_msg",
            "payload": {
                "type": "item_completed",
                "item": {
                    "type": "Reasoning",
                    "raw_content": ["current Codex reasoning"],
                },
            },
        },
        {
            "timestamp": "2026-09-17T00:00:04Z",
            "ordinal": 4,
            "type": "compacted",
            "payload": {"message": "current Codex compaction"},
        },
    ]
    fp = tmp_path / "rollout-current.jsonl"
    fp.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return fp


def _write_opencode_fixture(tmp_path: Path, n_sessions: int = 1) -> Path:
    import sqlite3

    db = tmp_path / "opencode.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, agent TEXT, "
        "time_created INTEGER, time_updated INTEGER);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    for n in range(n_sessions):
        sid = f"s{n}"
        conn.execute(
            "INSERT INTO session VALUES (?, NULL, ?, NULL, ?, ?)",
            (sid, f"Synthetic session {n}", 1, 100 + n),
        )
        conn.execute(
            "INSERT INTO message VALUES (?, ?, 1, 1, ?)",
            (f"m{n}a", sid, json.dumps({"role": "user"})),
        )
        conn.execute(
            "INSERT INTO part VALUES (?, ?, ?, 1, 1, ?)",
            (f"p{n}a", f"m{n}a", sid, json.dumps({"type": "text", "text": "please look into this"})),
        )
        conn.execute(
            "INSERT INTO message VALUES (?, ?, 2, 2, ?)",
            (f"m{n}b", sid, json.dumps({
                "role": "assistant", "modelID": "z-ai/glm-5.2", "cost": 0.001234,
                "tokens": {"input": 620, "output": 40, "reasoning": 0, "cache": {"read": 100, "write": 0}},
                "time": {"created": 2, "completed": 3},
            })),
        )
        conn.execute(
            "INSERT INTO part VALUES (?, ?, ?, 2, 2, ?)",
            (f"p{n}b", f"m{n}b", sid, json.dumps({"type": "text", "text": "Let me check."})),
        )
    conn.commit()
    conn.close()
    return db


def test_extract_lossless_dumps_prose_and_drops_tool_calls(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "please look into this" in out
    assert "Let me check." in out
    assert "Status" in out
    # tool_use/tool_result content never appears in a lossless dump
    assert "Bash" not in out
    assert "file1" not in out


def test_extract_lossless_works_for_codex_too(tmp_path, capsys):
    # codex is now a supported extract-lossless format (was errored-out
    # once); the genuinely-unsupported-format path is covered separately
    # below.
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "hi" in out


@pytest.mark.parametrize(
    "command",
    ["extract", "extract-lossless", "extract-debug", "extract-report", "extract-sessions"],
)
def test_cli_extract_family_accepts_current_codex_schema(tmp_path, capsys, command):
    fp = _write_current_codex_fixture(tmp_path)

    exit_code = harness_main([command, str(fp), "--format", "codex"])
    out = capsys.readouterr().out

    assert exit_code == 0
    if command == "extract-sessions":
        assert "current-codex-session" in out
    else:
        assert "current Codex" in out


def test_extract_lossless_since_file_resumes_from_its_marker(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    prior = tmp_path / "prior.txt"

    assert harness_main(["extract-lossless", str(fp), "--until", "a1"]) == 0
    prior.write_text(capsys.readouterr().out, encoding="utf-8")
    assert read_since_marker(prior) == ("claude-code", "a1")

    assert harness_main(["extract-lossless", str(fp), "--since-file", str(prior)]) == 0
    out = capsys.readouterr().out
    assert "Let me check." not in out
    assert "Done -- everything landed" in out
    assert "marker=a2" in out


def test_extract_lossless_format_flag_rejects_an_unregistered_adapter_name(tmp_path, capsys):
    # --format's argparse choices are exactly the three registered
    # adapters -- an unregistered name is rejected before cmd_extract_lossless
    # ever runs; the "unsupported format" branch inside cmd_extract_lossless
    # itself is therefore reachable only via a future 4th adapter that gets
    # auto-DETECTED without also being added to --format's choices/the
    # lossless dispatch -- not exercisable against today's registered
    # adapter set.
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp), "--format", "does-not-exist"])
    assert exit_code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_extract_until_bounds_the_walk(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--until", "a1"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "please look into this" in out  # operator text is always kept
    assert "Status" not in out  # a2 comes after the --until marker


def test_extract_default_run_produces_delimited_text(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "please look into this" in out
    assert "nyxloom-extract: format=claude-code" in out


def test_extract_with_explicit_format_does_not_auto_detect_for_follow(
    tmp_path, capsys, monkeypatch,
):
    # Format detection is needed only when --since-file or --follow asks for
    # adapter-specific state AND the format was omitted.  An explicit format
    # remains authoritative even for follow mode; it must not call detect()
    # (and must remain usable even if the detector cannot classify this path).
    fp = _write_claude_code_fixture(tmp_path)

    def _unexpected_detect(_path):
        raise AssertionError("explicit-format follow must not auto-detect")

    monkeypatch.setattr("nyxloom.session_extract.adapters.detect", _unexpected_detect)
    monkeypatch.setattr(follow_mod.Follower, "run_forever", lambda self: 0)
    assert harness_main([
        "extract", str(fp), "--format", "claude-code", "--follow",
    ]) == 0
    assert "please look into this" in capsys.readouterr().out


def _write_subagent_fixture(tmp_path: Path) -> Path:
    # Mirrors a real dispatched Agent-tool subagent's own transcript: every
    # record carries isSidechain=true (operator-verified against a live one).
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z", isSidechain=True,
             message={"role": "user", "content": "research question dispatched by the controller"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z", isSidechain=True,
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Findings\n\nHere is the researched answer with real detail."
             )}]}),
    ]
    fp = tmp_path / "agent-abc123.output"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_extract_on_a_subagent_transcript_needs_no_flag(tmp_path, capsys):
    # 2026-09-11 redesign: no --include-sidechain flag exists on this shared
    # CLI surface (operator critique: adapter-specific vocabulary doesn't
    # belong there). Targeting a subagent's own transcript is just pointing
    # path at that file -- claude_code.py auto-detects it has no primary
    # thread of its own and extracts its (wholly-sidechain) content anyway.
    fp = _write_subagent_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "research question dispatched by the controller" in out
    assert "Findings" in out


def test_extract_auto_detects_a_non_jsonl_suffixed_subagent_transcript(tmp_path, capsys):
    # 2026-09-11 fix: format auto-detection no longer gates on the ".jsonl"
    # suffix -- a real Agent-tool subagent's output_file ends in ".output".
    fp = _write_subagent_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "research question dispatched by the controller" in out


def _write_claude_code_ledger_fixture(tmp_path: Path) -> Path:
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "fix the flaky test"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [
                 {"type": "text", "text": "Fixing it."},
                 {"type": "tool_use", "id": "tu1", "name": "Edit", "input": {"file_path": str(tmp_path / "t.py")}},
             ]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu1", "content": "edited"},
             ]}),
        _rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:03Z",
             message={"role": "assistant", "content": [
                 {"type": "text", "text": "Committing."},
                 {"type": "tool_use", "id": "tu2", "name": "Bash", "input": {"command": 'git commit -m "fix"'}},
             ]}),
        _rec(type="user", uuid="u3", timestamp="2026-01-01T00:00:04Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu2", "content": "[main abc1234] fix"},
             ]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_extract_ledger_appends_files_and_commits_line(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fp = _write_claude_code_ledger_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--ledger"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "fix the flaky test" in out
    assert "[files edited: t.py]" in out
    assert "[commits created: abc1234]" in out


def test_extract_ledger_rejects_json(tmp_path, capsys):
    fp = _write_claude_code_ledger_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--ledger", "--json"])
    assert exit_code == 2
    assert "--ledger has no JSON equivalent" in capsys.readouterr().err


def test_extract_ledger_rejects_non_claude_code_format(tmp_path, capsys):
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--ledger"])
    assert exit_code == 1
    assert "--ledger does not support 'codex'" in capsys.readouterr().err


# --- --insert-blank-lines / --gap-marker / --min-gap-records / ------------
# --- --show-gap-source CLI wiring (2026-09-11 operator direction) ---------

def _write_gap_fixture(tmp_path: Path) -> Path:
    # A checkpoint, then several short/no-finding-signal records dropped by
    # the default long_comment_chars bar, then a second checkpoint -- forces
    # a real gap_after annotation between the two kept checkpoints.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "please look into this"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Status\n\nDone -- everything landed, main clean at `abc123`."
             )}]}),
    ]
    for i in range(5):
        records.append(_rec(type="assistant", uuid=f"drop{i}", timestamp=f"2026-01-01T00:00:{2+i:02d}Z",
                             message={"role": "assistant", "content": [{"type": "text", "text": "ok"}]}))
    records.append(_rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:10Z",
                         message={"role": "assistant", "content": [{"type": "text", "text": (
                             "## Second status\n\nAlso done -- second checkpoint clean at `def456`."
                         )}]}))
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_extract_gap_marker_inline_folds_gap_into_the_separator(tmp_path, capsys):
    fp = _write_gap_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--gap-marker", "inline"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "--- [gap:" in out


def test_extract_insert_blank_lines_zero_is_tight(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--insert-blank-lines", "0"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "\n\n---\n\n" not in out
    assert "\n---\n" in out


def test_extract_min_gap_records_lowers_the_threshold(tmp_path, capsys):
    fp = _write_gap_fixture(tmp_path)
    # default threshold (3) would already catch this fixture's 5-record gap;
    # confirm the flag reaches ExtractConfig by using a wider gate and a
    # threshold high enough to suppress it, then lowering the threshold back
    exit_code = harness_main(["extract", str(fp), "--min-gap-records", "100"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "[gap:" not in out

    exit_code = harness_main(["extract", str(fp), "--min-gap-records", "1"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "[gap:" in out


def test_extract_show_gap_source_names_the_marker(tmp_path, capsys):
    fp = _write_gap_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--show-gap-source"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "raw log continues after marker" in out


@pytest.mark.parametrize("flag,value", [
    ("--insert-blank-lines", "0"),
    ("--gap-marker", "inline"),
    ("--min-gap-records", "1"),
    ("--extract-metadata", "pre"),
    ("--task", "do the next thing"),
    ("--task-file", "/nonexistent/path/does/not/matter"),
])
def test_extract_render_only_flags_reject_json(tmp_path, capsys, flag, value):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--json", flag, value])
    assert exit_code == 2
    err = capsys.readouterr().err
    assert "only affect" in err
    assert ("--blank-lines" if flag == "--insert-blank-lines" else flag) in err


def test_extract_show_gap_source_rejects_json(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--json", "--show-gap-source"])
    assert exit_code == 2
    err = capsys.readouterr().err
    assert "--show-gap-source" in err
    assert "only affect" in err


def test_extract_debug_shows_dropped_content_as_a_gap_note(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    # max_words=1 forces select() to drop everything past the operator's
    # own turn, so a1/a2's real content shows up on the lossless-only side.
    exit_code = harness_main(["extract-debug", str(fp), "--max-words", "1", "--no-color"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "please look into this" in out
    assert ">>> [gap:" in out
    assert "lossless block" in out
    assert "\x1b[" not in out  # --no-color: no ANSI codes at all


def test_extract_debug_annotates_each_dropped_block_with_a_yellow_reason(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-debug", str(fp), "--max-words", "1", "--no-color"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "reason:" in out


def test_extract_debug_color_forces_ansi_codes_even_when_piped(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-debug", str(fp), "--max-words", "1", "--color"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "\x1b[36m" in out  # cyan gap note, forced on despite capsys not being a tty


def test_extract_debug_rejects_unregistered_format(tmp_path, capsys):
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract-debug", str(fp), "--format", "does-not-exist"])
    assert exit_code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_extract_debug_works_for_codex_too(tmp_path, capsys):
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract-debug", str(fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "hi" in out


def test_extract_debug_works_for_pi(tmp_path, capsys):
    fp = _write_pi_fixture(tmp_path)
    exit_code = harness_main(["extract-debug", str(fp), "--format", "pi", "--no-color"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "Please find the Pi needle" in out
    assert "I found the matching record." in out


def test_extract_debug_opencode_single_session_needs_no_session_flag(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=1)
    exit_code = harness_main(["extract-debug", str(db)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "please look into this" in out


def test_extract_metadata_names_the_opencode_database_when_given_its_directory(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=1)

    assert harness_main(["extract", str(db.parent), "--no-color"]) == 0
    out = capsys.readouterr().out

    assert "name=opencode.db" in out
    assert f"source={db}" in out


def test_extract_debug_opencode_multi_session_requires_session_flag(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=2)
    exit_code = harness_main(["extract-debug", str(db)])
    assert exit_code == 1
    assert "2 opencode sessions" in capsys.readouterr().err

    exit_code = harness_main(["extract-debug", str(db), "--opencode-session", "s0"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "please look into this" in out


def test_extract_debug_opencode_no_sessions_errors(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=0)
    exit_code = harness_main(["extract-debug", str(db)])
    assert exit_code == 1
    assert "no opencode sessions found" in capsys.readouterr().err


def test_extract_debug_rejects_a_format_unsupported_by_lossless(tmp_path, capsys, monkeypatch):
    # --format's own argparse choices already refuse anything outside
    # claude-code/codex/pi/opencode, so this branch (cmd_extract_debug's own
    # "does not support {fmt!r}" fallback) is only reachable if adapter
    # auto-detection ever returns a name --format's choices haven't caught
    # up to -- a real registry/CLI drift scenario, exercised here by
    # monkeypatching detect() the way that drift would actually present.
    from nyxloom.session_extract import adapters as adapters_mod

    fp = _write_codex_fixture(tmp_path)
    fake = type("FakeAdapter", (), {"name": "does-not-exist"})()
    monkeypatch.setattr(adapters_mod, "detect", lambda path: fake)
    exit_code = harness_main(["extract-debug", str(fp)])
    assert exit_code == 1
    assert "extract-debug does not support 'does-not-exist'" in capsys.readouterr().err


def test_extract_since_and_since_file_are_mutually_exclusive(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--since", "u1", "--since-file", str(fp)])
    assert exit_code == 2
    assert "--since and --since-file are mutually exclusive" in capsys.readouterr().err


def test_extract_report_condensed_view_by_default(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-report", str(fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "trigger text" in out  # condensed view's header row
    assert "blocks total)" in out


@pytest.mark.parametrize(
    "error",
    [OSError("source disappeared"), sqlite3.OperationalError("database read failed")],
    ids=["os-error", "sqlite-error"],
)
def test_extract_report_converts_source_read_errors_to_cli_errors(
    tmp_path, capsys, monkeypatch, error,
):
    fp = _write_claude_code_fixture(tmp_path)

    def fail_read(*args, **kwargs):
        raise error

    monkeypatch.setattr(stats_mod, "build_call_rows", fail_read)

    assert harness_main(["extract-report", str(fp)]) == 1
    assert capsys.readouterr().err == f"error: {error}\n"


def test_extract_report_detailed_is_csv_with_one_row_per_call(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-report", str(fp), "--detailed"])
    out = capsys.readouterr().out
    assert exit_code == 0
    lines = out.strip().splitlines()
    assert lines[0].startswith("marker,timestamp")
    assert "please look into this" in out


def test_extract_report_json_output(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-report", str(fp), "--json"])
    out = capsys.readouterr().out
    assert exit_code == 0
    parsed = json.loads(out)
    assert isinstance(parsed, list)
    assert parsed  # at least one block


def test_extract_report_report_sheet_json_publishes_null_for_boundary_only_block(tmp_path, capsys):
    question = _rec(
        type="assistant", uuid="ask-user-copy", timestamp="2026-01-01T00:00:01Z",
        effort="high",
        message={"role": "assistant", "content": [{
            "type": "tool_use", "id": "ask-1", "name": "AskUserQuestion",
            "input": {"questions": [{
                "question": "Which host?", "header": "Host",
                "options": [{"label": "A", "description": "The first host."}],
            }]},
        }]},
    )
    fp = tmp_path / "boundary-only.jsonl"
    fp.write_text(json.dumps(question) + "\n", encoding="utf-8")

    assert harness_main([
        "extract-report", str(fp), "--type", "report-sheet", "--json",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 1
    assert payload[0]["n_trailing_calls"] == 0
    assert payload[0]["first_response_input_tokens"] is None
    assert payload[0]["sum_input_tokens"] is None


def test_extract_report_csv_appends_usage_columns_after_existing_columns(tmp_path, capsys):
    base_headers = [
        "marker", "timestamp", "elapsed_since_prev_s", "kind", "text_preview", "words",
        "input_tokens", "cache_creation_tokens", "cache_creation_1h_tokens",
        "cache_creation_5m_tokens", "cache_read_tokens", "output_tokens", "thinking_tokens",
        "cost_usd", "context_size", "model", "effort", "tools_called", "checkpoint_score",
        "is_real_lifecycle", "compact_trigger", "compact_pre_tokens", "compact_post_tokens",
        "compact_duration_ms",
    ]
    profile_headers = [f"profile_{profile}_words" for profile in sorted(stats_mod.PROFILES)]
    usage_headers = ["usage_duplicate", "usage_unowned"]

    claude_path = _write_claude_code_fixture(tmp_path)
    assert harness_main(["extract-report", str(claude_path), "--type", "csv"]) == 0
    claude_rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    claude_header = claude_rows[0]
    assert claude_header == base_headers + profile_headers + usage_headers
    assert len(claude_rows[1]) == len(claude_header)
    assert claude_rows[1][-2:] == ["False", "False"]

    pi_path = tmp_path / "pi-csv.jsonl"
    pi_records = [
        {"type": "session", "version": 3, "id": "pi-csv", "cwd": str(tmp_path)},
        {"type": "message", "id": "p1", "timestamp": "2026-01-01T00:00:00Z",
         "message": {"role": "user", "content": "Synthetic prompt."}},
        {"type": "message", "id": "p2", "parentId": "p1",
         "timestamp": "2026-01-01T00:00:01Z", "message": {
             "role": "assistant", "content": [{"type": "text", "text": "Synthetic answer."}],
             "usage": {"input": 7, "output": 2}, "cost": {"total": 0.125},
         }},
    ]
    pi_path.write_text(
        "\n".join(json.dumps(record) for record in pi_records) + "\n", encoding="utf-8",
    )
    assert harness_main(["extract-report", str(pi_path), "--type", "csv"]) == 0
    pi_rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    pi_header = pi_rows[0]
    assert pi_header == (
        base_headers + ["pi_usage_input", "pi_usage_output", "pi_cost_total"]
        + profile_headers + usage_headers
    )
    assert len(pi_rows[1]) == len(pi_header)
    assert pi_rows[1][-2:] == ["False", "False"]


def test_empty_pi_report_keeps_the_pi_json_shape_when_format_is_detected(tmp_path, capsys):
    fp = tmp_path / "empty-pi.jsonl"
    fp.write_text(json.dumps({
        "type": "session", "version": 3, "id": "pi-empty",
        "timestamp": "2026-01-01T00:00:00Z", "cwd": str(tmp_path),
    }) + "\n", encoding="utf-8")

    assert harness_main(["extract-report", str(fp), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"blocks": [], "pi_call_ledger": []}


def test_pi_extract_lossless_dispatch_and_readable_report_ledger(tmp_path, capsys):
    fp = tmp_path / "pi-session.jsonl"
    fp.write_text("\n".join(json.dumps(record) for record in (
        {"type": "session", "version": 3, "id": "pi-one", "cwd": str(tmp_path)},
        {"type": "message", "message": {
            "role": "user", "content": [{"type": "text", "text": "Synthetic prompt."}],
        }},
        {"type": "message", "message": {
            "role": "assistant", "timestamp": "2026-01-01T00:00:01Z",
            "content": [{"type": "text", "text": "Synthetic answer."}],
            "usage": {"input": 7, "output": 2}, "cost": {"total": 0.125},
        }},
    )) + "\n", encoding="utf-8")

    assert harness_main(["extract-lossless", str(fp), "--format", "pi"]) == 0
    dump = capsys.readouterr().out
    assert "Synthetic prompt." in dump
    assert "Synthetic answer." in dump

    assert harness_main(["extract-report", str(fp), "--type", "report-sheet"]) == 0
    report = capsys.readouterr().out
    assert "Pi recorded per-call usage and cost" in report
    assert 'usage={"input":7,"output":2}' in report
    assert 'cost={"total":0.125}' in report


def test_extract_report_works_for_codex_too(tmp_path, capsys):
    # codex is now a supported extract-report format (was errored-out once).
    fp = _write_codex_fixture(tmp_path)
    exit_code = harness_main(["extract-report", str(fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "blocks total)" in out


def test_extract_report_type_selects_sheet_readable_rows_or_csv(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)

    assert harness_main(["extract-report", str(fp), "--type", "report-detailed"]) == 0
    detailed = capsys.readouterr().out
    assert "KIND" in detailed.splitlines()[0]
    assert "please look into this" in detailed
    assert "," not in detailed.splitlines()[0]

    assert harness_main(["extract-report", str(fp), "--type", "csv"]) == 0
    csv_text = capsys.readouterr().out
    assert csv_text.splitlines()[0].startswith("marker,timestamp")

    assert harness_main(["extract-report", str(fp), "--type", "csv", "--json"]) == 2
    assert "cannot be combined with --json" in capsys.readouterr().err


def test_extract_max_compactions_defaults_unlimited_and_zero_stops_at_boundary(tmp_path, capsys):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "before the boundary"}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1",
             timestamp="2026-01-01T00:00:01Z", compactMetadata={}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": "after the boundary"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    default = harness_main(["extract", str(fp)])
    assert default == 0
    assert "before the boundary" in capsys.readouterr().out

    stopped = harness_main(["extract", str(fp), "--max-compactions", "0"])
    assert stopped == 0
    assert "before the boundary" not in capsys.readouterr().out


def test_extract_debug_uses_the_same_compaction_bound_as_extract(tmp_path, capsys):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "before the boundary"}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1",
             timestamp="2026-01-01T00:00:01Z", compactMetadata={}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": "after the boundary"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    default = harness_main(["extract-debug", str(fp), "--no-color"])
    assert default == 0
    default_out = capsys.readouterr().out
    assert default_out.index("before the boundary") < default_out.index("after the boundary")

    stopped = harness_main(["extract-debug", str(fp), "--max-compactions", "0", "--no-color"])
    assert stopped == 0
    stopped_out = capsys.readouterr().out
    assert stopped_out.index(">>> [gap:") < stopped_out.index("before the boundary")


def test_all_profile_keeps_short_assistant_prose_that_operator_review_filters(tmp_path, capsys):
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [{"type": "text", "text": "I will inspect the files."}]}),
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": "continue"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    exit_code = harness_main(["extract", str(fp), "--profile", "operator-review"])
    assert exit_code == 0
    assert "I will inspect the files." not in capsys.readouterr().out

    exit_code = harness_main(["extract", str(fp), "--profile", "all"])
    assert exit_code == 0
    assert "I will inspect the files." in capsys.readouterr().out


def test_extract_max_words_independently_overrides_a_profiles_own_default(tmp_path, capsys):
    # --max-words is a separate axis from --profile (operator request,
    # 2026-09-10): passing it alongside --profile overrides only the
    # target-length knob, leaving the profile's other stop conditions intact.
    records = [
        _rec(type="assistant", uuid="old0", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [
                 {"type": "text", "text": "Found it -- a genuinely long root-cause finding worth keeping."},
             ]}),
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": "before the boundary"}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1",
             timestamp="2026-01-01T00:00:02Z", compactMetadata={}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:03Z",
             message={"role": "user", "content": "after the boundary"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    # all has no word stop by default.
    exit_code = harness_main(["extract", str(fp), "--profile", "all"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Found it" in out

    # Overridden down to an 8-word budget: still walks past the marker
    # (all's max_compactions=-1 is untouched). 8, not a
    # smaller number, deliberately: the marker's own rendered text now
    # counts toward the budget too (select.py's 2026-09-11 fix -- see its
    # module docstring), and "after the boundary" (3 words) + the marker
    # ("[compaction: unknown happened]", 3 words) already total 6 before
    # "before the boundary" (3 more words) is even considered -- a 5-word
    # budget would stop the walk right at the marker and never reach it.
    exit_code = harness_main(["extract", str(fp), "--profile", "all", "--max-words", "8"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "before the boundary" in out
    # ...but the tighter budget now stops the walk before reaching old0.
    assert "Found it" not in out


def test_extract_since_file_format_mismatch_errors_cleanly(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps({"format": "codex", "events": [], "last_marker": "5"}), encoding="utf-8")

    exit_code = harness_main(["extract", str(fp), "--since-file", str(prior), "--format", "claude-code"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "codex" in captured.err
    assert "claude-code" in captured.err


def test_extract_since_file_auto_detected_valid_marker_resumes(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    prior = tmp_path / "prior.txt"

    assert harness_main(["extract", str(fp), "--until", "a1"]) == 0
    prior.write_text(capsys.readouterr().out, encoding="utf-8")
    assert read_since_marker(prior) == ("claude-code", "a1")

    assert harness_main(["extract", str(fp), "--since-file", str(prior)]) == 0
    out = capsys.readouterr().out
    assert "Done -- everything landed" in out


def test_since_file_is_a_high_water_cursor_and_default_epoch_is_latest(tmp_path, capsys):
    fp = tmp_path / "epoch-session.jsonl"
    old_records = [
        _rec(type="user", uuid="old-prompt", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "old epoch prompt"}),
    ]
    fp.write_text("\n".join(json.dumps(r) for r in old_records) + "\n", encoding="utf-8")

    prior = tmp_path / "snapshot.md"
    assert harness_main(["extract", str(fp), "--profile", "all"]) == 0
    prior.write_text(capsys.readouterr().out, encoding="utf-8")
    assert read_since_marker(prior) == ("claude-code", "old-prompt")
    assert "name=epoch-session.jsonl" in prior.read_text(encoding="utf-8")

    appended = [
        _rec(type="user", uuid="clear", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": (
                 "<command-name>/clear</command-name>\n<command-message>clear</command-message>"
             )}),
        _rec(type="user", uuid="new-prompt", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": "new epoch prompt"}),
    ]
    with fp.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(json.dumps(r) for r in appended) + "\n")

    assert harness_main(["extract", str(fp), "--since-file", str(prior), "--profile", "all"]) == 0
    delta = capsys.readouterr().out
    assert "new epoch prompt" in delta
    assert "old epoch prompt" not in delta

    assert harness_main(["extract", str(fp), "--profile", "all"]) == 0
    all_epochs = capsys.readouterr().out
    assert "old epoch prompt" in all_epochs and "new epoch prompt" in all_epochs
    assert "[epoch 1/2]" in all_epochs and "[epoch 2/2]" in all_epochs

    assert harness_main(["extract", str(fp)]) == 0
    latest = capsys.readouterr().out
    assert "new epoch prompt" in latest
    assert "old epoch prompt" not in latest

    assert harness_main(["extract", str(fp), "--profile", "all", "--epochs", "2"]) == 0
    epoch_two = capsys.readouterr().out
    assert "new epoch prompt" in epoch_two
    assert "old epoch prompt" not in epoch_two


def test_extract_show_tool_calls_and_intent_without_payloads_match_debug(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    args = ["--profile", "all", "--show-tool-calls", "--show-tool-call-intent", "--no-color"]

    assert harness_main(["extract", str(fp), *args]) == 0
    extracted = capsys.readouterr().out
    assert "[tool call: Bash] List the working tree" in extracted
    assert '"command"' not in extracted

    assert harness_main(["extract-debug", str(fp), *args]) == 0
    debug = capsys.readouterr().out
    assert "[tool call: Bash] List the working tree" in debug
    assert '"command"' not in debug


def test_show_tool_call_intent_requires_visible_tool_calls(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    assert harness_main(["extract", str(fp), "--show-tool-call-intent"]) == 2
    assert "requires --show-tool-calls" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["extract", "extract-lossless"])
def test_extract_since_file_auto_detected_format_mismatch_errors_cleanly(
    tmp_path, capsys, command,
):
    fp = _write_claude_code_fixture(tmp_path)
    prior = tmp_path / "prior.json"
    prior.write_text(
        json.dumps({"format": "codex", "events": [], "last_marker": "5"}),
        encoding="utf-8",
    )

    exit_code = harness_main([command, str(fp), "--since-file", str(prior)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.err == (
        "error: --since-file was produced by the 'codex' adapter, but the "
        "session log was auto-detected as 'claude-code'\n"
    )


def test_extract_lossless_follow_reports_active_source_disappearance(
    tmp_path, capsys, monkeypatch,
):
    fp = _write_claude_code_fixture(tmp_path)

    def fail_after_disappearance(self):
        assert self._source.tailer.poll() == []  # establishes the active handle
        fp.unlink()
        try:
            self._source.tailer.poll()
        finally:
            self.close()

    monkeypatch.setattr(follow_mod.Follower, "run_forever", fail_after_disappearance)

    assert harness_main(["extract-lossless", str(fp), "--follow"]) == 1
    captured = capsys.readouterr()
    assert captured.err == (
        f"error: followed session file disappeared while following: {fp}\n"
    )


def test_extract_lossless_opencode_single_session_needs_no_session_flag(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=1)
    exit_code = harness_main(["extract-lossless", str(db)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "please look into this" in out
    assert "Let me check." in out


def test_extract_lossless_opencode_multi_session_requires_session_flag(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=2)
    exit_code = harness_main(["extract-lossless", str(db)])
    assert exit_code == 1
    assert "2 opencode sessions" in capsys.readouterr().err

    exit_code = harness_main(["extract-lossless", str(db), "--opencode-session", "s0"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "please look into this" in out


def test_extract_report_opencode_needs_session_flag_when_ambiguous(tmp_path, capsys):
    db = _write_opencode_fixture(tmp_path, n_sessions=2)
    exit_code = harness_main(["extract-report", str(db)])
    assert exit_code == 1
    assert "2 opencode sessions" in capsys.readouterr().err

    exit_code = harness_main(["extract-report", str(db), "--opencode-session", "s0", "--detailed"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "cost_usd" in out.splitlines()[0]
    assert "0.001234" in out


# -- extract-sessions (discovery: what sessions/sub-agents exist) --------


def _write_claude_code_family_fixture(tmp_path: Path) -> Path:
    """root.jsonl dispatches child1 (spawnDepth 1); child1 dispatches
    child2 (spawnDepth 2) -- the real on-disk shape confirmed this session
    against production data (E-015): a flat subagents/ dir, lineage
    resolved via toolUseId cross-reference, not isSidechain."""
    root = tmp_path / "root.jsonl"
    root.write_text("\n".join(json.dumps(r) for r in [
        _rec(type="user", uuid="u1", sessionId="root", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "please look into this"}),
        _rec(type="assistant", uuid="a1", sessionId="root", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [
                 {"type": "tool_use", "id": "tu-child1", "name": "Agent", "input": {}},
             ]}),
    ]) + "\n", encoding="utf-8")

    subagents_dir = tmp_path / "root" / "subagents"
    subagents_dir.mkdir(parents=True)

    (subagents_dir / "agent-child1.jsonl").write_text("\n".join(json.dumps(r) for r in [
        _rec(type="user", uuid="cu1", timestamp="2026-01-01T00:00:02Z", isSidechain=True,
             message={"role": "user", "content": "dispatched task"}),
        _rec(type="assistant", uuid="ca1", timestamp="2026-01-01T00:00:03Z", isSidechain=True,
             message={"role": "assistant", "content": [
                 {"type": "tool_use", "id": "tu-child2", "name": "Agent", "input": {}},
             ]}),
    ]) + "\n", encoding="utf-8")
    (subagents_dir / "agent-child1.meta.json").write_text(json.dumps({
        "agentType": "fork", "isFork": True, "description": "Child one task",
        "toolUseId": "tu-child1", "spawnDepth": 1,
    }), encoding="utf-8")

    (subagents_dir / "agent-child2.jsonl").write_text("\n".join(json.dumps(r) for r in [
        _rec(type="user", uuid="gu1", timestamp="2026-01-01T00:00:04Z", isSidechain=True,
             message={"role": "user", "content": "nested dispatched task"}),
    ]) + "\n", encoding="utf-8")
    (subagents_dir / "agent-child2.meta.json").write_text(json.dumps({
        "agentType": "fork", "isFork": True, "description": "Grandchild task",
        "toolUseId": "tu-child2", "spawnDepth": 2,
    }), encoding="utf-8")

    return root


def test_extract_sessions_claude_code_resolves_nested_lineage(tmp_path, capsys):
    root = _write_claude_code_family_fixture(tmp_path)
    exit_code = harness_main(["extract-sessions", str(root)])
    out = capsys.readouterr().out
    assert exit_code == 0

    lines = out.splitlines()
    root_idx = next(i for i, l in enumerate(lines) if "(interactive session)" in l)
    child1_idx = next(i for i, l in enumerate(lines) if "Child one task" in l)
    child2_idx = next(i for i, l in enumerate(lines) if "Grandchild task" in l)
    assert root_idx < child1_idx < child2_idx
    # child2 is nested under child1 (4-space indent = 2 levels), not under root.
    assert lines[child2_idx].startswith("    -")
    assert lines[child1_idx].startswith("  -")
    assert "spawnDepth 1" in lines[child1_idx]
    assert "spawnDepth 2" in lines[child2_idx]


def test_extract_sessions_claude_code_same_family_from_a_child_file(tmp_path, capsys):
    root = _write_claude_code_family_fixture(tmp_path)
    child2 = root.parent / "root" / "subagents" / "agent-child2.jsonl"
    exit_code = harness_main(["extract-sessions", str(child2)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "(interactive session)" in out
    assert "Child one task" in out
    assert "Grandchild task" in out


def test_extract_include_subagents_keeps_single_target_default_and_labels_family(
    tmp_path, capsys,
):
    root = _write_claude_code_family_fixture(tmp_path)
    default_status = harness_main([
        "extract", str(root), "--format", "claude-code", "--json", "--profile", "all",
    ])
    default_payload = json.loads(capsys.readouterr().out)

    family_status = harness_main([
        "extract", str(root), "--format", "claude-code", "--json", "--profile", "all",
        "--include-subagents",
    ])
    family_payload = json.loads(capsys.readouterr().out)

    assert default_status == 0
    assert default_payload["source"].get("family_members") is None
    assert all("Child one task" not in event["text"] for event in default_payload["events"])
    assert family_status == 0
    assert family_payload["source"]["family_status"] == "complete"
    family_members = family_payload["source"]["family_members"]
    assert {member["subagent_id"] for member in family_members if member["role"] == "subagent"} == {
        "child1", "child2",
    }
    primary_members = [member for member in family_members if member["role"] == "primary"]
    assert len(primary_members) == 1
    assert primary_members[0]["subagent_id"] is None
    assert any("please look into this" in event["text"] for event in family_payload["events"])
    child_events = [
        event for event in family_payload["events"] if event.get("subagent_id")
    ]
    assert {event["subagent_id"] for event in child_events} == {"child1", "child2"}
    assert all(event["parent_session_id"] == "root" for event in child_events)
    assert all("[agent family:" in event["text"] for event in child_events)


def test_extract_family_fallbacks_for_unlabelled_children_and_empty_events(
    tmp_path, monkeypatch,
):
    from types import SimpleNamespace

    from nyxloom.session_extract import locate
    from nyxloom.session_extract.events import EventKind, NormalizedEvent

    pi_path = tmp_path / "pi-child.jsonl"
    opencode_path = tmp_path / "opencode-child.jsonl"
    family = locate.SessionFamily(
        client="claude", root_session_id=None, requested_path=pi_path, primary=None,
        members=(
            locate.FamilyMember(
                client="pi", session_id="pi-child", path=pi_path,
                role="subagent", subagent_id="agent-pi",
            ),
            locate.FamilyMember(
                client="opencode", session_id="ses_child", path=opencode_path,
                role="subagent", subagent_id="agent-open",
            ),
        ),
    )
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)
    calls = []

    def fake_extract(path, _config, *, fmt, session_id):
        calls.append((path, fmt, session_id))
        if fmt == "pi":
            event = NormalizedEvent(
                seq=1, marker="pi-event", timestamp="", kind=EventKind.ASSISTANT_TEXT,
                text="pi child output",
            )
            return SimpleNamespace(
                events=[event], all_events=[], format=fmt,
                session_id="pi-child", last_marker="cursor",
            )
        return SimpleNamespace(
            events=[], all_events=[], format=fmt,
            session_id="open-child", last_marker="cursor",
        )

    monkeypatch.setattr("nyxloom.session_extract.extract", fake_extract)

    result = cli._extract_resolved_family(pi_path, None, object(), None)

    assert calls == [
        (pi_path, "pi", None),
        (opencode_path, "opencode", "ses_child"),
    ]
    assert result.session_id == "pi-child"
    assert result.last_marker is None
    assert result.all_events == []
    assert result._family_status == "complete"
    assert result._family_members[0]["parent_session_id"] is None
    event = result.events[0]
    assert event.text.startswith(
        "[agent family: parent=unknown; subagent=agent-pi; type=unknown]\n"
    )
    assert event.meta["family_parent_session_id"] == ""
    assert event.meta["family_agent_type"] == "unknown"
    assert event.meta["family_description"] == ""
    assert "family_spawn_depth" not in event.meta


def test_extract_family_sorts_timestamps_as_instants_across_offsets(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from nyxloom.session_extract import locate
    from nyxloom.session_extract.events import EventKind, NormalizedEvent

    root = tmp_path / "parent.jsonl"
    child = tmp_path / "child.jsonl"
    family = locate.SessionFamily(
        client="claude", root_session_id="parent", requested_path=root,
        primary=locate.FamilyMember("claude", "parent", root, "primary"),
        members=(
            locate.FamilyMember("claude", "parent", root, "primary"),
            locate.FamilyMember(
                "claude", "child", child, "subagent", parent_id="parent",
                subagent_id="agent-child",
            ),
        ),
    )
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: family)

    def fake_extract(path, _config, *, fmt, session_id):
        is_parent = path == root
        event_values = (
            [(1, "parent-event", "2026-12-10T10:00:00+02:00", "parent event")]
            if is_parent else [
                (1, "naive-event", "2026-12-10T08:30:00", "naive child event"),
                (2, "later-event", "2026-12-10T09:00:00Z", "later child event"),
                (3, "invalid-event", "not-a-timestamp", "invalid child event"),
            ]
        )
        events = [
            NormalizedEvent(
                seq=seq, marker=marker, timestamp=timestamp,
                kind=EventKind.ASSISTANT_TEXT, text=text,
            )
            for seq, marker, timestamp, text in event_values
        ]
        return SimpleNamespace(
            events=events, all_events=events, format=fmt,
            session_id=session_id or ("parent" if is_parent else "child"),
            last_marker="cursor",
        )

    monkeypatch.setattr("nyxloom.session_extract.extract", fake_extract)

    result = cli._extract_resolved_family(root, None, object(), None)

    assert [event.text.splitlines()[-1] for event in result.events] == [
        "parent event", "naive child event", "later child event", "invalid child event",
    ]
    assert [event.text.splitlines()[-1] for event in result.all_events] == [
        "parent event", "naive child event", "later child event", "invalid child event",
    ]


def test_extract_include_subagents_rejects_live_and_partial_modes(tmp_path, capsys):
    root = _write_claude_code_family_fixture(tmp_path)

    status = harness_main([
        "extract", str(root), "--include-subagents", "--follow",
    ])

    error = capsys.readouterr().err
    assert status == 2
    assert "cannot be combined with follow" in error


def _write_codex_family_fixture(tmp_path: Path) -> tuple[Path, Path]:
    parent = tmp_path / "rollout-parent.jsonl"
    parent.write_text("\n".join(json.dumps(r) for r in [
        {"type": "session_meta", "payload": {
            "session_id": "root-thread", "id": "root-thread",
            "thread_source": "user", "source": "exec", "cli_version": "0.154.0",
        }},
        {"type": "event_msg", "timestamp": "2026-01-01T00:00:00Z", "ordinal": 1, "payload": {
            "type": "user_message", "message": "hi",
        }},
    ]) + "\n", encoding="utf-8")

    child = tmp_path / "rollout-child.jsonl"
    child.write_text("\n".join(json.dumps(r) for r in [
        {"type": "session_meta", "payload": {
            "session_id": "root-thread", "id": "child-thread", "cli_version": "0.154.0",
            "forked_from_id": "root-thread", "thread_source": "subagent",
            "source": {"subagent": {"thread_spawn": {
                "parent_thread_id": "root-thread", "depth": 1, "agent_nickname": "Ada",
            }}},
        }},
        {"type": "event_msg", "timestamp": "2026-01-01T00:00:01Z", "ordinal": 1, "payload": {
            "type": "user_message", "message": "delegated task",
        }},
    ]) + "\n", encoding="utf-8")
    return parent, child


def test_extract_sessions_codex_finds_spawned_subagent(tmp_path, capsys):
    parent, _child = _write_codex_family_fixture(tmp_path)
    exit_code = harness_main(["extract-sessions", str(parent)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "(interactive session)" in out
    assert "Ada (depth 1)" in out
    assert "  -" in out  # child is indented under the root


def _write_opencode_family_fixture(tmp_path: Path) -> Path:
    import sqlite3

    db = tmp_path / "opencode.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE session (id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, "
        "agent TEXT, time_created INTEGER, time_updated INTEGER);"
        "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, "
        "time_updated INTEGER, data TEXT);"
        "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, "
        "time_created INTEGER, time_updated INTEGER, data TEXT);"
    )
    conn.execute("INSERT INTO session VALUES ('parent', NULL, 'Parent session', 'build', 1000, 2000)")
    conn.execute("INSERT INTO session VALUES ('kid', 'parent', 'Explore subtask', 'explore', 1100, 1200)")
    conn.commit()
    conn.close()
    return db


def test_extract_sessions_opencode_shows_forked_session(tmp_path, capsys):
    db = _write_opencode_family_fixture(tmp_path)
    exit_code = harness_main(["extract-sessions", str(db)])
    out = capsys.readouterr().out
    assert exit_code == 0
    lines = out.splitlines()
    parent_idx = next(i for i, l in enumerate(lines) if "Parent session" in l)
    kid_idx = next(i for i, l in enumerate(lines) if "Explore subtask" in l)
    assert parent_idx < kid_idx
    assert lines[kid_idx].startswith("  -")  # nested under the parent


def test_extract_sessions_opencode_accepts_the_store_directory(tmp_path, capsys):
    db = _write_opencode_family_fixture(tmp_path)
    exit_code = harness_main(["extract-sessions", str(db.parent)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "Parent session" in out and "Explore subtask" in out


def test_extract_sessions_codex_directory_scans_each_family_once(tmp_path, capsys):
    _write_codex_family_fixture(tmp_path)
    (tmp_path / "rollout-invalid.jsonl").write_text("not a rollout\n", encoding="utf-8")

    exit_code = harness_main(["extract-sessions", str(tmp_path), "--format", "codex"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert out.count("[root-thread]") == 1
    assert "Ada (depth 1)" in out
    assert "[child-thread]" in out


def test_extract_sessions_json_output(tmp_path, capsys):
    db = _write_opencode_family_fixture(tmp_path)
    exit_code = harness_main(["extract-sessions", str(db), "--json"])
    out = capsys.readouterr().out
    assert exit_code == 0
    parsed = json.loads(out)
    assert isinstance(parsed, list)
    ids = {n["id"] for n in parsed}
    assert ids == {"parent", "kid"}
    kid = next(n for n in parsed if n["id"] == "kid")
    assert kid["parent_id"] == "parent"


# -- extract-sessions on a DIRECTORY of many sessions (2026-09-11, real ---
# operator repro: pointing it at a Claude Code project directory failed) --


def test_extract_sessions_directory_lists_every_top_level_session(tmp_path, capsys):
    # Two independent top-level sessions, directly in the same directory --
    # the real ~/.claude/projects/<project>/ layout (one *.jsonl per
    # session, no shared family between them).
    for name, text in [("sessionA", "first session prompt"), ("sessionB", "second session prompt")]:
        fp = tmp_path / f"{name}.jsonl"
        fp.write_text("\n".join(json.dumps(r) for r in [
            _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
                 message={"role": "user", "content": text}),
        ]) + "\n", encoding="utf-8")

    exit_code = harness_main(["extract-sessions", str(tmp_path)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert str(tmp_path / "sessionA.jsonl") in out
    assert str(tmp_path / "sessionB.jsonl") in out
    # Both are independent roots -- neither indented under the other.
    for line in out.splitlines():
        if "sessionA.jsonl" in line or "sessionB.jsonl" in line:
            assert line.startswith("- ")


def test_extract_sessions_recurses_by_default_and_can_disable_recursion(tmp_path, capsys):
    subproj = tmp_path / "-workspaces-dstdns"
    subproj.mkdir()
    fp = subproj / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "hi"}),
    ]) + "\n", encoding="utf-8")

    # Default recursion finds a project one level down.
    exit_code = harness_main(["extract-sessions", str(tmp_path)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert str(fp) in out

    # Operators can constrain discovery to direct children when needed.
    exit_code = harness_main(["extract-sessions", str(tmp_path), "--recurse", "false"])
    err = capsys.readouterr().err
    assert exit_code == 1
    assert "did you mean" in err
    assert str(subproj) in err


def test_extract_sessions_codex_infers_environment_path_and_recurses(tmp_path, capsys, monkeypatch):
    codex_home = tmp_path / ".codex2"
    sessions_root = codex_home / "sessions"
    nested = sessions_root / "2026" / "09" / "24"
    nested.mkdir(parents=True)
    source = _write_current_codex_fixture(tmp_path)
    rollout = nested / "rollout-2026-09-24T00-00-00-current-codex-session.jsonl"
    rollout.write_text(source.read_text(encoding="utf-8") + "[]\n", encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    assert harness_main(["extract-sessions", "codex"]) == 0
    out = capsys.readouterr().out
    assert "current-codex-session" in out

    assert harness_main(["extract-sessions", "codex", "--recurse", "false"]) == 1
    assert "recursive search: false" in capsys.readouterr().err


def test_extract_sessions_empty_directory_without_a_hint_is_explicit(tmp_path, capsys):
    (tmp_path / "not-a-session-directory").mkdir()

    exit_code = harness_main(["extract-sessions", str(tmp_path)])
    err = capsys.readouterr().err

    assert exit_code == 1
    assert "no Claude Code" in err
    assert "pass a specific session-log file instead" in err


def test_extract_sessions_pi_infers_roots_and_reports_flat_listing(tmp_path, capsys, monkeypatch):
    root = tmp_path / "pi-sessions"
    record = {
        "type": "session", "version": 3, "id": "pi-session",
        "timestamp": "2026-01-01T00:00:00Z", "cwd": str(tmp_path),
    }
    path = root / "encoded" / "session.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    monkeypatch.setattr("nyxloom.session_extract.locate._pi_sessions_roots", lambda: [root])

    assert harness_main(["extract-sessions", "pi"]) == 0
    output = capsys.readouterr()
    assert "pi-session" in output.out
    assert "flat session listing" in output.err

    assert harness_main(["extract-sessions", str(root), "--format", "pi", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in payload] == ["pi-session"]


def test_extract_sessions_pi_rejects_conflict_and_empty_configured_store(
    tmp_path, capsys, monkeypatch,
):
    assert harness_main(["extract-sessions", "pi", "--format", "codex"]) == 1
    assert "conflicting with --format" in capsys.readouterr().err

    empty_root = tmp_path / "empty-pi"
    empty_root.mkdir()
    monkeypatch.setattr(
        "nyxloom.session_extract.locate._pi_sessions_roots", lambda: [empty_root],
    )
    assert harness_main(["extract-sessions", "pi"]) == 1
    assert "no Pi sessions found" in capsys.readouterr().err


def test_extract_sessions_pi_accepts_a_single_session_file(tmp_path, capsys):
    path = tmp_path / "pi-session.jsonl"
    path.write_text(json.dumps({
        "type": "session", "version": 3, "id": "single-pi",
        "timestamp": "2026-01-01T00:00:00Z", "cwd": str(tmp_path),
    }) + "\n", encoding="utf-8")

    assert harness_main(["extract-sessions", str(path), "--format", "pi"]) == 0
    output = capsys.readouterr()
    assert "single-pi" in output.out
    assert "flat session listing" in output.err


@pytest.mark.parametrize("configured_by_env", [True, False], ids=["opencode-db", "xdg-data-home"])
def test_extract_sessions_opencode_infers_database_location(
    tmp_path, capsys, monkeypatch, configured_by_env,
):
    if configured_by_env:
        database = _write_opencode_fixture(tmp_path)
        monkeypatch.setenv("OPENCODE_DB", str(database))
    else:
        data_home = tmp_path / "xdg-data"
        opencode_home = data_home / "opencode"
        opencode_home.mkdir(parents=True)
        database = _write_opencode_fixture(opencode_home)
        monkeypatch.delenv("OPENCODE_DB", raising=False)
        monkeypatch.setenv("XDG_DATA_HOME", str(data_home))

    assert harness_main(["extract-sessions", "opencode"]) == 0
    assert "s0" in capsys.readouterr().out


def test_session_discovery_rejects_an_unsupported_directory_format(tmp_path):
    from nyxloom.session_extract import sessions

    with pytest.raises(ValueError, match="does not support 'unknown'"):
        sessions.list_agents(tmp_path, fmt="unknown")


def test_session_discovery_rejects_an_adapter_without_list_agents(tmp_path, monkeypatch):
    from nyxloom.session_extract import adapters, sessions

    class Adapter:
        name = "fixture"

    monkeypatch.setattr(adapters, "get_adapter", lambda _fmt: Adapter())
    with pytest.raises(ValueError, match="does not support 'fixture'"):
        sessions.list_agents(tmp_path / "session.log", fmt="fixture")


def test_session_discovery_hint_is_indeterminate_when_directory_scan_fails(tmp_path, monkeypatch):
    from nyxloom.session_extract import sessions

    def fail_iterdir(_path):
        raise PermissionError("directory denied")

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)
    assert sessions._one_level_down_hint(tmp_path) is None


def test_render_tree_empty_is_explicit():
    from nyxloom.session_extract.sessions import render_tree

    assert render_tree([]) == "(no sessions found)\n"

# --- handoff-to-a-fresh-agent flags (--task/--task-file/--strip-stale-wakeups/
# --redact-pattern) -- session_extract/mangle.py, verified against a real
# dstdns session (design-context-lifecycle-experiments.md's E-015 follow-up).

def test_extract_task_appends_a_labeled_banner_after_the_render(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--task", "Carve the next candidate."])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "please look into this" in out
    assert out.index("nyxloom-extract: format=claude-code") < out.index("TASK FOR THIS SESSION")
    assert "Carve the next candidate." in out


def test_extract_task_file_reads_the_task_from_a_file(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    task_fp = tmp_path / "task.txt"
    task_fp.write_text("Do the thing described in this file.\n", encoding="utf-8")
    exit_code = harness_main(["extract", str(fp), "--task-file", str(task_fp)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Do the thing described in this file." in out


def test_extract_task_and_task_file_are_mutually_exclusive(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--task", "x", "--task-file", str(fp)])
    assert exit_code == 2
    assert "--task and --task-file are mutually exclusive" in capsys.readouterr().err


def _write_stale_wakeup_tail_fixture(tmp_path: Path) -> Path:
    # A trailing run of 2 near-duplicate "stale wakeup, nothing new"
    # checkpoints after a real, informative one -- mirrors the real pattern
    # found in the dstdns session this feature was built against. Each
    # block is long enough to clear the default long_comment_chars filter
    # on its own (independent of checkpoint scoring).
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "please look into this"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "The package is fully closed: merged, gate green across every lane, "
                 "worktree and all containers torn down and independently verified clean, "
                 "docs archived, memory updated with the new operational lessons learned."
             )}]}),
        _rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "This is the stale fallback wakeup I armed earlier -- everything it asks "
                 "for already completed in the meantime. Quick confirmation, then done."
             )}]}),
        _rec(type="assistant", uuid="a3", timestamp="2026-01-01T00:00:03Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "This is the same stale fallback message repeating -- already confirmed "
                 "in the previous turn that everything is done and consistent. No new "
                 "action needed."
             )}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_extract_strip_stale_wakeups_collapses_the_trailing_repeat(tmp_path, capsys):
    fp = _write_stale_wakeup_tail_fixture(tmp_path)
    # --long-threshold 0 isolates this test from select()'s independent
    # length filter -- every ASSISTANT_TEXT survives selection regardless
    # of length, so only --strip-stale-wakeups's own behavior is exercised.
    exit_code = harness_main(["extract", str(fp), "--long-threshold", "0", "--strip-stale-wakeups"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "stripped 1 stale-wakeup checkpoint(s) from the tail" in captured.err
    assert "This is the stale fallback wakeup I armed earlier" in captured.out
    assert "This is the same stale fallback message repeating" not in captured.out


def test_extract_without_the_flag_keeps_every_stale_wakeup_repeat(tmp_path, capsys):
    fp = _write_stale_wakeup_tail_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--long-threshold", "0"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "This is the same stale fallback message repeating" in out


def test_extract_redact_pattern_replaces_matching_paragraphs(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--redact-pattern", "please look"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "redacted 1 paragraph(s) matching --redact-pattern" in captured.err
    assert "please look into this" not in captured.out
    assert "redacted paragraph -- matched --redact-pattern #1" in captured.out


def test_extract_redact_pattern_rejects_an_invalid_regex(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--redact-pattern", "(unclosed"])
    assert exit_code == 1
    err = capsys.readouterr().err
    assert "invalid regex" in err
    # The MESSAGE must not echo the pattern: it is the sensitive string the
    # flag exists to remove, and an error message is a log line (NL-72).
    assert "(unclosed" not in err
    assert "--redact-pattern #1" in err


def test_extract_follow_redacts_live_phase_two_output_like_phase_one(
    tmp_path, capsys, monkeypatch,
):
    # The phase-one extract already applies mangle.redact_paragraphs. The
    # live phase must apply the same post-selection transform before writing
    # its newly-arrived event, or follow would leak the protected paragraph.
    fp = _write_claude_code_fixture(tmp_path)

    def _run_one_live_tick(self):
        with self._source.tailer.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_rec(
                type="assistant", uuid="a-live", timestamp="2026-01-01T00:00:04Z",
                message={"role": "assistant", "content": [{"type": "text", "text": (
                    "## Live status\n\nplease look at the phase-two secret\n\n"
                    "safe phase-two detail"
                )}]},
            )) + "\n")
        self.tick()
        self.close()
        return 0

    monkeypatch.setattr(
        "nyxloom.session_extract.follow.Follower.run_forever", _run_one_live_tick,
    )
    assert harness_main([
        "extract", str(fp), "--follow", "--redact-pattern", "please look",
    ]) == 0

    out = capsys.readouterr().out
    assert "please look into this" not in out
    assert "please look at the phase-two secret" not in out
    assert "safe phase-two detail" in out
    assert out.count("redacted paragraph -- matched --redact-pattern #1") == 2


def test_extract_lossless_rejects_redaction_instead_of_claiming_verbatim_output(
    tmp_path, capsys,
):
    fp = _write_claude_code_fixture(tmp_path)
    assert harness_main([
        "extract-lossless", str(fp), "--follow", "--redact-pattern", "please look",
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unrecognized arguments" in captured.err


def test_extract_accepts_a_bare_claude_code_session_uuid(tmp_path, capsys, monkeypatch):
    # Feature A wiring: every extract-* verb routes its SESSION_LOG
    # positional through locate.resolve_session_ref, so a pasted session id
    # with no path at all resolves to the file holding it (locate.py's own
    # tests cover the search/priority/ambiguity rules).
    uuid = "03b58ae4-5a21-4667-bf22-7eb364115ba3"
    home = tmp_path / "home"
    project = home / ".claude" / "projects" / escape_cwd(tmp_path)
    project.mkdir(parents=True)
    fixture = _write_claude_code_fixture(tmp_path)
    (project / f"{uuid}.jsonl").write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)

    exit_code = harness_main(["extract", uuid])
    assert exit_code == 0
    assert "please look into this" in capsys.readouterr().out


def test_extract_accepts_a_bare_codex_uuid_from_codex_home(
    tmp_path, capsys, monkeypatch,
):
    uuid = "03b58ae4-5a21-4667-bf22-7eb364115ba3"
    home = tmp_path / "home"
    codex_home = home / ".codex2"
    rollout = codex_home / "sessions" / "2026" / "09" / "12" / f"rollout-2026-09-12T10-11-40-{uuid}.jsonl"
    rollout.parent.mkdir(parents=True)
    rollout.write_text(_write_codex_fixture(tmp_path).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.chdir(tmp_path)

    exit_code = harness_main(["extract", uuid, "--format", "codex"])
    assert exit_code == 0
    assert "hi" in capsys.readouterr().out


def test_extract_bare_codex_uuid_refuses_duplicate_codex_homes(
    tmp_path, capsys, monkeypatch,
):
    uuid = "03b58ae4-5a21-4667-bf22-7eb364115ba3"
    home = tmp_path / "home"
    fixture = _write_codex_fixture(tmp_path).read_text(encoding="utf-8")
    paths = [
        home / ".codex" / "sessions" / "2026" / "09" / "12" / f"rollout-2026-09-12T10-11-40-{uuid}.jsonl",
        home / ".codex2" / "sessions" / "2026" / "09" / "12" / f"rollout-2026-09-12T10-11-40-{uuid}.jsonl",
    ]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fixture, encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.chdir(tmp_path)

    exit_code = harness_main(["extract", uuid])
    error = capsys.readouterr().err
    assert exit_code == 1
    assert "matches 2 sessions" in error
    assert all(str(path) in error for path in paths)


def test_extract_reports_an_unresolvable_session_ref(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    exit_code = harness_main(["extract", "03b58ae4-5a21-4667-bf22-7eb364115ba3"])
    assert exit_code == 1
    assert "not found under" in capsys.readouterr().err


def test_extract_sessions_accepts_a_bare_session_uuid_too(tmp_path, capsys, monkeypatch):
    uuid = "03b58ae4-5a21-4667-bf22-7eb364115ba3"
    home = tmp_path / "home"
    project = home / ".claude" / "projects" / escape_cwd(tmp_path)
    project.mkdir(parents=True)
    fixture = _write_claude_code_fixture(tmp_path)
    (project / f"{uuid}.jsonl").write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)

    exit_code = harness_main(["extract-sessions", uuid])
    assert exit_code == 0
    assert "(interactive session)" in capsys.readouterr().out


def test_extract_render_markdown_renders_blocks_but_not_the_scaffolding(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--render-markdown", "--no-color"])
    out = capsys.readouterr().out
    assert exit_code == 0
    # the '## Status' header rendered (its own '##' consumed)...
    assert "Status" in out and "## Status" not in out
    # ...while render.py's own separator and marker footer survive verbatim
    assert "\n---\n" in out
    assert "<!-- nyxloom-extract: format=claude-code marker=" in out
    assert "\x1b[" not in out


def test_extract_render_markdown_errors_with_json(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--json", "--render-markdown"])
    assert exit_code == 2
    assert "--render-markdown" in capsys.readouterr().err


def test_extract_color_alone_highlights_and_no_color_keeps_plain_source(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--color"])
    colored = capsys.readouterr().out
    assert exit_code == 0
    assert "\x1b[" in colored

    exit_code = harness_main(["extract", str(fp), "--no-color"])
    plain = capsys.readouterr().out
    assert exit_code == 0
    assert "\x1b[" not in plain


def test_extract_color_and_no_color_are_mutually_exclusive(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--render-markdown", "--color", "--no-color"])
    assert exit_code == 2
    assert "--color and --no-color are mutually exclusive" in capsys.readouterr().err


def test_extract_highlight_keeps_every_markdown_character(tmp_path, capsys):
    import re

    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--highlight", "--color"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "\x1b[" in out  # colored
    # ...and unlike --render-markdown, the markup itself survives, which is
    # the whole reason this is a separate flag.
    assert "## Status" in re.sub(r"\x1b\[[0-9;]*m", "", out)


def test_extract_lossless_highlight_colors_the_dump(tmp_path, capsys):
    import re

    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp), "--highlight", "--color"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "\x1b[" in out
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out)
    assert "===[a2 |" in plain and "## Status" in plain
    prior = tmp_path / "highlighted.txt"
    prior.write_text(out, encoding="utf-8")
    assert read_since_marker(prior) == ("claude-code", "a2")


def test_extract_lossless_no_color_disables_highlight_ansi(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    assert harness_main(["extract-lossless", str(fp), "--highlight", "--no-color"]) == 0
    assert "\x1b[" not in capsys.readouterr().out


def test_extract_render_markdown_and_highlight_are_mutually_exclusive(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--render-markdown", "--highlight"])
    assert exit_code == 2
    assert "opposite goals" in capsys.readouterr().err


@pytest.mark.parametrize("verb", ["extract", "extract-lossless"])
def test_follow_help_describes_payload_and_bounded_fingerprint_reads(verb, capsys):
    assert harness_main([verb, "--help"]) == 0
    help_text = " ".join(capsys.readouterr().out.split())
    help_text = help_text.replace("whole- file", "whole-file")
    assert "appended payload" in help_text
    assert "bounded prefix/tail fingerprints" in help_text
    assert "whole-file rescan" in help_text
    assert "only newly-appended bytes are ever read" not in help_text


def test_extract_follow_rejects_json(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--follow", "--json"])
    assert exit_code == 2
    assert "no JSON document to emit" in capsys.readouterr().err


def test_extract_follow_rejects_strip_stale_wakeups_before_phase_one(
    tmp_path, capsys, monkeypatch,
):
    fp = _write_stale_wakeup_tail_fixture(tmp_path)

    def _phase_one_must_not_run(*_args, **_kwargs):
        raise AssertionError("phase one must not run for the rejected combination")

    monkeypatch.setattr("nyxloom.session_extract.extract", _phase_one_must_not_run)

    assert harness_main([
        "extract", str(fp), "--follow", "--strip-stale-wakeups",
    ]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert (
        "extract --follow cannot be combined with --strip-stale-wakeups"
        in captured.err
    )
    assert "fixed, complete span" in captured.err


def test_extract_follow_rejects_until(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--follow", "--until", "a2"])
    assert exit_code == 2
    assert "contradictory" in capsys.readouterr().err


def test_extract_follow_rejects_a_task_banner(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--follow", "--task", "do the next thing"])
    assert exit_code == 2
    assert "contradictory" in capsys.readouterr().err


@pytest.mark.parametrize("flag,value", [
    ("--interval", "0.5"),
    ("--bell", None),
    ("--on-attention", "true"),
    ("--notify-project", "someproject"),
    ("--attention-min-chars", "100"),
])
def test_follow_only_flags_error_without_follow(tmp_path, capsys, flag, value):
    # Every one of these would silently do nothing otherwise -- the trap this
    # package consistently errors on instead.
    fp = _write_claude_code_fixture(tmp_path)
    argv = ["extract", str(fp), flag] + ([value] if value else [])
    exit_code = harness_main(argv)
    assert exit_code == 2
    assert f"{flag} only has an effect with --follow" in capsys.readouterr().err


def test_extract_lossless_follow_only_flags_error_without_follow(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp), "--bell"])
    assert exit_code == 2
    assert "--bell only has an effect with --follow" in capsys.readouterr().err


def test_extract_lossless_no_color_without_highlight_is_plain(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract-lossless", str(fp), "--no-color"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "\x1b[" not in out


def test_follow_anchor_is_taken_before_phase_one_parses(tmp_path, capsys, monkeypatch):
    # The two-phase handoff: phase 1 prints the one-shot brief, then phase 2
    # starts from the byte offset captured BEFORE that parse (so a record
    # appended mid-parse is duplicated rather than lost -- see cli.py's
    # _follow_anchor).
    from nyxloom.session_extract import follow as follow_mod

    fp = _write_claude_code_fixture(tmp_path)
    size_before = fp.stat().st_size
    seen = {}

    def _fake_run_forever(self):
        seen["offset"] = self._source.tailer.offset
        seen["lossless"] = self._lossless
        seen["interval"] = self._follow.interval
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    exit_code = harness_main(["extract", str(fp), "--follow"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "please look into this" in out  # phase 1 still printed in full
    assert seen == {"offset": size_before, "lossless": False, "interval": 1.0}


def test_follow_preserves_sidechain_only_primary_detection(tmp_path, monkeypatch):
    from nyxloom.session_extract import follow as follow_mod

    fp = tmp_path / "sidechain.jsonl"
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             isSidechain=True, message={"role": "user", "content": "subtask"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             isSidechain=True, message={"role": "assistant", "content": [
                 {"type": "text", "text": "subtask answer"},
             ]}),
    ]
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    seen = {}

    def _fake_run_forever(self):
        seen["has_primary_thread"] = self._source._state.has_primary_thread
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    assert harness_main(["extract", str(fp), "--follow"]) == 0
    assert seen == {"has_primary_thread": False}


def test_follow_keeps_primary_thread_true_for_codex_jsonl(tmp_path, monkeypatch):
    from nyxloom.session_extract import follow as follow_mod

    fp = _write_codex_fixture(tmp_path)
    seen = {}

    def _fake_run_forever(self):
        seen["has_primary_thread"] = self._source._state.has_primary_thread
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    assert harness_main(["extract", str(fp), "--follow"]) == 0
    assert seen == {"has_primary_thread": True}


def test_follow_anchor_rewinds_to_the_start_of_a_partial_jsonl_record(tmp_path):
    prefix = b'{"type":"user"}\n'
    partial = b'{"type":"assistant","message":{"content":['
    fp = tmp_path / "session.jsonl"
    fp.write_bytes(prefix + partial)

    assert cli._follow_anchor(fp, "claude-code", None) == len(prefix)


def test_follow_anchor_accepts_a_newline_at_the_start_of_the_file(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_bytes(b"\n")
    assert cli._follow_anchor(fp, "claude-code", None) == 1


def test_extract_lossless_follow_uses_lossless_semantics_for_phase_two(tmp_path, capsys, monkeypatch):
    from nyxloom.session_extract import follow as follow_mod

    fp = _write_claude_code_fixture(tmp_path)
    seen = {}

    def _fake_run_forever(self):
        seen["lossless"] = self._lossless
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    exit_code = harness_main(["extract-lossless", str(fp), "--follow"])
    assert exit_code == 0
    assert "Let me check." in capsys.readouterr().out
    assert seen == {"lossless": True}


def test_extract_follow_rejects_a_busy_loop_interval(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--follow", "--interval", "0"])
    assert exit_code == 2
    assert "busy loop" in capsys.readouterr().err


def test_follow_reports_an_unknown_notify_project_instead_of_crashing(tmp_path, capsys, monkeypatch):
    # --notify-project resolves through the ordinary project registry, so an
    # id that isn't registered has to be a clean error, not a traceback out of
    # the middle of a tail.
    from nyxloom import config as config_mod

    monkeypatch.setattr(config_mod, "load_registry", dict)
    fp = _write_claude_code_fixture(tmp_path)
    exit_code = harness_main(["extract", str(fp), "--follow", "--notify-project", "nope"])
    assert exit_code == 1
    assert "--notify-project" in capsys.readouterr().err


def test_follow_anchor_handles_empty_unterminated_and_missing_jsonl_files(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.write_bytes(b"")
    assert cli._follow_anchor(empty, "claude-code", None) == 0

    unterminated = tmp_path / "unterminated.jsonl"
    unterminated.write_bytes(b"x" * 9000)
    assert cli._follow_anchor(unterminated, "claude-code", None) == 0

    assert cli._follow_anchor(tmp_path / "missing.jsonl", "claude-code", None) == 0


def test_follow_anchor_handles_an_opencode_store_without_a_matching_message(tmp_path):
    db = _write_opencode_fixture(tmp_path)
    anchor = cli._follow_anchor(db, "opencode", "does-not-exist")
    assert anchor.cursor == (-1, "")


def test_follow_anchor_returns_the_opencode_message_and_part_fingerprint(tmp_path):
    db = _write_opencode_fixture(tmp_path)
    anchor = cli._follow_anchor(db, "opencode", "s0")
    assert anchor.cursor == (2, "m0b")
    assert anchor.fingerprint[0]  # message data JSON
    assert anchor.fingerprint[1][0][0] == "p0b"
    assert [key for key, _fingerprint in anchor.tracked] == [
        (1, "m0a"), (2, "m0b"),
    ]
    assert anchor.tracked[-1][1] == anchor.fingerprint


def test_follow_anchor_bounds_the_opencode_recent_row_fingerprint_view(tmp_path):
    from nyxloom.session_extract.follow import OPENCODE_TRACKED_ROWS

    db = _write_opencode_fixture(tmp_path)
    sid = "s0"
    conn = sqlite3.connect(db)
    for timestamp in range(3, OPENCODE_TRACKED_ROWS + 8):
        msg_id = f"late-{timestamp}"
        conn.execute(
            "INSERT INTO message VALUES (?, ?, ?, ?, ?)",
            (msg_id, sid, timestamp, timestamp, json.dumps({"role": "assistant"})),
        )
        conn.execute(
            "INSERT INTO part VALUES (?, ?, ?, ?, ?, ?)",
            (f"part-{timestamp}", msg_id, sid, timestamp, timestamp,
             json.dumps({"type": "text", "text": msg_id})),
        )
    conn.commit()
    conn.close()

    anchor = cli._follow_anchor(db, "opencode", sid)
    assert len(anchor.tracked) == OPENCODE_TRACKED_ROWS
    keys = [key for key, _fingerprint in anchor.tracked]
    assert keys == sorted(keys)
    assert keys[0] == (anchor.cursor[0] - OPENCODE_TRACKED_ROWS + 1, f"late-{keys[0][0]}")
    assert keys[-1] == anchor.cursor
    assert anchor.tracked[-1][1] == anchor.fingerprint


def test_follow_anchor_opencode_uses_a_read_only_sqlite_uri(tmp_path, monkeypatch):
    import sqlite3

    db = _write_opencode_fixture(tmp_path)
    real_connect = sqlite3.connect
    calls = []

    def _connect(*args, **kwargs):
        calls.append((args, kwargs))
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", _connect)
    cli._follow_anchor(db, "opencode", "s0")
    assert calls and calls[-1][1].get("uri") is True


def test_follow_anchor_returns_none_for_a_non_opencode_path(tmp_path):
    assert cli._follow_anchor(tmp_path, "opencode", "s0") is None


def test_extract_follow_opencode_resolves_the_single_session_and_wires_the_source(
    tmp_path, capsys, monkeypatch
):
    from nyxloom.session_extract import follow as follow_mod

    db = _write_opencode_fixture(tmp_path)
    seen = {}
    real_anchor = cli._follow_anchor

    def _anchor(path, fmt, session):
        seen["anchor_session"] = session
        return real_anchor(path, fmt, session)

    def _fake_run_forever(self):
        seen["source"] = type(self._source).__name__
        seen["session"] = self._source._session_id
        seen["anchor"] = self._source._anchor_cursor
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    monkeypatch.setattr(cli, "_follow_anchor", _anchor)
    exit_code = harness_main(["extract", str(db), "--follow"])
    assert exit_code == 0
    assert seen == {
        "source": "OpencodeSource", "session": "s0", "anchor": (2, "m0b"),
        "anchor_session": "s0",
    }
    assert "please look into this" in capsys.readouterr().out


def test_extract_follow_opencode_accepts_the_legacy_tuple_anchor_shape(
    tmp_path, monkeypatch
):
    from nyxloom.session_extract import follow as follow_mod

    db = _write_opencode_fixture(tmp_path)
    seen = {}

    def _fake_run_forever(self):
        seen["cursor"] = self._source._cursor
        seen["fingerprint"] = self._source._anchor_fingerprint
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    monkeypatch.setattr(cli, "_follow_anchor", lambda *_args: (-1, ""))
    assert harness_main(["extract", str(db), "--follow", "--opencode-session", "s0"]) == 0
    assert seen == {"cursor": (-1, ""), "fingerprint": None}


def test_extract_follow_opencode_does_not_discover_twice_when_session_is_explicit(
    tmp_path, monkeypatch
):
    from nyxloom.session_extract import follow as follow_mod
    from nyxloom.session_extract.adapters import opencode as opencode_adapter

    db = _write_opencode_fixture(tmp_path)

    calls = []
    real_list_sessions = opencode_adapter.list_sessions

    def _list_sessions(*args, **kwargs):
        calls.append((args, kwargs))
        return real_list_sessions(*args, **kwargs)

    monkeypatch.setattr(opencode_adapter, "list_sessions", _list_sessions)
    monkeypatch.setattr(follow_mod.Follower, "run_forever", lambda self: 0)
    assert harness_main([
        "extract", str(db), "--follow", "--opencode-session", "s0",
    ]) == 0
    # One call belongs to extract()'s ordinary validation. A second call would
    # mean the pre-phase follow resolver ignored the explicit id.
    assert len(calls) == 1


def test_extract_lossless_follow_opencode_resolves_a_single_session(
    tmp_path, monkeypatch
):
    from nyxloom.session_extract import follow as follow_mod

    db = _write_opencode_fixture(tmp_path)
    seen = {}

    def _fake_run_forever(self):
        seen["source"] = type(self._source).__name__
        seen["session"] = self._source._session_id
        seen["anchor"] = self._source._anchor_cursor
        return 0

    monkeypatch.setattr(follow_mod.Follower, "run_forever", _fake_run_forever)
    assert harness_main(["extract-lossless", str(db), "--follow"]) == 0
    assert seen == {"source": "OpencodeSource", "session": "s0", "anchor": (2, "m0b")}


def test_extract_lossless_follow_opencode_does_not_discover_twice_when_session_is_explicit(
    tmp_path, monkeypatch
):
    from nyxloom.session_extract import follow as follow_mod
    from nyxloom.session_extract.adapters import opencode as opencode_adapter

    db = _write_opencode_fixture(tmp_path)
    calls = []
    real_list_sessions = opencode_adapter.list_sessions

    def _list_sessions(*args, **kwargs):
        calls.append((args, kwargs))
        return real_list_sessions(*args, **kwargs)

    monkeypatch.setattr(opencode_adapter, "list_sessions", _list_sessions)
    monkeypatch.setattr(follow_mod.Follower, "run_forever", lambda self: 0)
    assert harness_main([
        "extract-lossless", str(db), "--follow", "--opencode-session", "s0",
    ]) == 0
    assert calls == []


def test_extract_follow_opencode_leaves_an_ambiguous_session_unselected(tmp_path, capsys, monkeypatch):
    db = _write_opencode_fixture(tmp_path, n_sessions=2)
    monkeypatch.setattr(
        "nyxloom.session_extract.follow.Follower.run_forever", lambda self: 0
    )
    assert harness_main(["extract", str(db), "--follow"]) == 1
    assert "holds 2 sessions" in capsys.readouterr().err


def test_extract_lossless_follow_leaves_an_ambiguous_session_unselected(tmp_path, capsys, monkeypatch):
    db = _write_opencode_fixture(tmp_path, n_sessions=2)
    monkeypatch.setattr(
        "nyxloom.session_extract.follow.Follower.run_forever", lambda self: 0
    )
    assert harness_main(["extract-lossless", str(db), "--follow"]) == 1
    assert "holds 2 opencode sessions" in capsys.readouterr().err


def test_extract_json_rejects_highlight_as_text_only(tmp_path, capsys):
    fp = _write_claude_code_fixture(tmp_path)
    assert harness_main(["extract", str(fp), "--json", "--highlight", "--color"]) == 2
    err = capsys.readouterr().err
    assert "--highlight" in err and "only affect" in err


@pytest.mark.parametrize("verb", ["extract-lossless", "extract-debug", "extract-report", "extract-sessions"])
def test_extract_family_reports_an_unresolvable_path_before_dispatch(tmp_path, capsys, verb):
    assert harness_main([verb, str(tmp_path / "missing-session.jsonl")]) == 1
    assert "neither an existing path" in capsys.readouterr().err


def test_session_log_resolution_failure_returns_no_resolution(tmp_path, capsys):
    args = type("Args", (), {"path": str(tmp_path / "missing-session.jsonl")})()
    assert cli._resolve_session_log(args) is None
    assert "neither an existing path" in capsys.readouterr().err


def test_extract_family_reports_partial_and_indeterminate_resolution_gaps(
    tmp_path, monkeypatch, capsys,
):
    from nyxloom.session_extract import locate

    source = tmp_path / "session.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    issue = locate.FamilyIssue("missing_sidecar", source, "sidecar absent", "partial", "claude")
    partial = locate.SessionFamily(
        "claude", "session", source, None, (), issues=(issue,),
    )
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: partial)
    with pytest.raises(ValueError, match="contains no readable transcripts"):
        cli._extract_resolved_family(source, None, None, None)
    assert "family partial missing_sidecar" in capsys.readouterr().err

    indeterminate_issue = locate.FamilyIssue(
        "unreadable_sidecar", source, "permission denied", "indeterminate", "claude",
    )
    indeterminate = locate.SessionFamily(
        "claude", "session", source, None, (), issues=(indeterminate_issue,),
    )
    monkeypatch.setattr(locate, "resolve_session_family", lambda *_args, **_kwargs: indeterminate)
    with pytest.raises(ValueError, match="indeterminate.*permission denied"):
        cli._extract_resolved_family(source, None, None, None)
    assert capsys.readouterr().err == ""


def test_cmd_extract_maps_family_resolution_errors_to_cli_status(
    tmp_path, monkeypatch, capsys,
):
    source = _write_claude_code_fixture(tmp_path)
    monkeypatch.setattr(
        cli, "_extract_resolved_family",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("family is indeterminate")),
    )

    status = harness_main(["extract", str(source), "--include-subagents"])

    assert status == 1
    assert "error: family is indeterminate" in capsys.readouterr().err
