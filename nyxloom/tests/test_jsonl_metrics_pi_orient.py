"""Witnesses for `jsonl-metrics.py orient`'s pi stream support (`orient-pi`).

A `pi --mode json` run stream is NOT a Claude Code transcript: tool calls are
`tool_execution_start` / `tool_execution_end` records paired by `toolCallId`,
results carry their text under `result.content[].text`, and the run's own
`message_update` / `tool_execution_update` records are cumulative PARTIAL
snapshots. Measured on a real run stream: `tool_execution_update` records were
210 against 88 completed calls, so counting them (or their partial sizes)
multiplies the orientation cost by several times. These tests pin that.

The tool is a script, not an importable package module, so it is loaded the way
`test_remote_mutation_audit_tools.py` loads its subjects.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shlex
import sys
from pathlib import Path

import pytest
from nyxloom.session_extract.adapters import pi as pi_adapter

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _load_tool(filename: str):
    path = TOOLS / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def metrics():
    return _load_tool("jsonl-metrics.py")


# ---------------------------------------------------------------------------
# fixture builders — small inline streams, never a copy of a real 90k-line run
# ---------------------------------------------------------------------------

def _session() -> dict:
    return {"type": "session", "version": 3, "id": "01a2-fixture",
            "timestamp": "2026-12-04T05:58:18.157Z", "cwd": "/workspaces/vbpub"}


def _start(tid: str, name: str, args: dict) -> dict:
    return {"type": "tool_execution_start", "toolCallId": tid,
            "toolName": name, "args": args}


def _end(tid: str, name: str, text: str) -> dict:
    return {"type": "tool_execution_end", "toolCallId": tid, "toolName": name,
            "result": {"content": [{"type": "text", "text": text}]}}


def _partial(tid: str, name: str, args: dict, text: str) -> dict:
    return {"type": "tool_execution_update", "toolCallId": tid, "toolName": name,
            "args": args, "partialResult": {"content": [{"type": "text", "text": text}]}}


def _write(tmp_path: Path, name: str, records: list[dict]) -> Path:
    for index, record in enumerate(records):
        message = record.get("message")
        if (
            record.get("type") == "assistant"
            and isinstance(message, dict)
            and isinstance(message.get("usage"), dict)
        ):
            message.setdefault("id", f"synthetic-message-{index}")
    path = tmp_path / name
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def _run_cli(module, monkeypatch, capsys, *argv) -> str:
    """Run the tool's real CLI (argparse included) and return its stdout."""
    monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", *argv])
    module.main()
    return capsys.readouterr().out


# ---------------------------------------------------------------------------
# 1. boundary: the first mutating call, counted 0-based over the call order
# ---------------------------------------------------------------------------

def test_boundary_is_the_first_edit_and_only_pre_edit_calls_count(metrics, monkeypatch, capsys, tmp_path):
    """Also witnesses the two-pass read: every result FOLLOWS its own call in a
    real stream, so an engine that costs a call where it sees its start reports
    0 chars for all of them (measured: three real chain runs all read ~0 tok)."""
    stream = _write(tmp_path, "chain.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "bash", {"command": "ls nyxloom"}),
        _end("c2", "bash", "b" * 40),
        _start("c3", "edit", {"path": "nyxloom/docs/x.md"}),
        _end("c3", "edit", "ok"),
        _start("c4", "bash", {"command": "cat nyxloom/docs/y.md"}),
        _end("c4", "bash", "c" * 4000),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] == 2
    assert d["orientation_calls"] == 2
    assert d["total_chars"] == 440          # 400 + 40, the post-boundary call excluded
    assert d["total_tokens"] == 110         # chars/4, the same estimate `orient` uses
    assert d["engine"] == "pi"

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "orientation ends at call #2" in out
    assert "~110 tokens read" in out
    assert "Path report: 0 unclassified file path(s) reported" in out
    assert "ends at call #" in out and "None" not in out


def test_quoted_greater_than_in_read_commands_does_not_create_write_boundary(
    metrics, monkeypatch, capsys, tmp_path
):
    for command in (
        "awk 'NR > 5' nyxloom/src/file.py",
        "grep -rn '-> str' nyxloom/src",
        "grep -n 'a => b' nyxloom/src",
        "grep -rn 'cat > docs/x.md' docs",
        "grep -rn 'see > nyxloom/tools/jsonl-metrics.py' .",
        "echo '>' nyxloom/src/file.py",
        "printf 'a->b'",
        "printf x > ''",
        "echo x > '/dev/null'",
        'echo "unterminated > nyxloom/src/file.py',
        "awk 'NR > 5 nyxloom/src/file.py",
    ):
        assert metrics._bash_mutation_targets(command) == [], command
    assert metrics._bash_mutation_targets("printf x > 'report file.txt'") == [
        "report file.txt"
    ]

    stream = _write(tmp_path, "quoted-redirect.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "grep -rn '-> str' nyxloom/src"}),
        _end("c1", "bash", "g" * 120),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] is None
    assert d["measurement_complete"] is True

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "orientation ends at call #" not in out
    assert "Pi record measurement: complete" in out


# ---------------------------------------------------------------------------
# 2. tool_execution_update partials are NOT the cost; the END's size is
# ---------------------------------------------------------------------------

def test_partial_updates_are_never_counted(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "partials.jsonl", [
        _session(),
        # one call, three cumulative partials that are each LARGER than the
        # final result: counting any of them inflates the cost 5x or more.
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _partial("c1", "bash", {"command": "cat nyxloom/docs/x.md"}, "p" * 1000),
        _partial("c1", "bash", {"command": "cat nyxloom/docs/x.md"}, "p" * 2000),
        _partial("c1", "bash", {"command": "cat nyxloom/docs/x.md"}, "p" * 3000),
        _end("c1", "bash", "f" * 200),
        _start("c2", "edit", {"path": "nyxloom/docs/x.md"}),
        _end("c2", "edit", "ok"),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["orientation_calls"] == 1
    assert d["total_chars"] == 200
    assert d["total_tokens"] == 50

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "~50 tokens read" in out


def test_update_only_call_has_no_size(metrics, tmp_path):
    """A start whose END never arrived (a killed call) contributes a call but
    no characters — pairing is by toolCallId, never by adjacency."""
    stream = _write(tmp_path, "unpaired.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _partial("c1", "bash", {"command": "cat nyxloom/docs/x.md"}, "p" * 5000),
        _start("c2", "bash", {"command": "grep -rn needle nyxloom/src"}),
        _end("c2", "bash", "g" * 120),
        _start("c3", "edit", {"path": "nyxloom/src/x.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] == 2
    assert d["orientation_calls"] == 2
    assert d["total_chars"] == 120


# ---------------------------------------------------------------------------
# 3. kind vocabulary: whole-file vs range, on bash and read
# ---------------------------------------------------------------------------

def test_kind_slice_for_sed_range_and_full_for_whole_file(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "kinds.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "sed -n '500,720p' nyxloom/tools/jsonl-metrics.py"}),
        _end("c1", "bash", "s" * 800),
        _start("c2", "bash", {"command": "cat nyxloom/tools/other.py"}),
        _end("c2", "bash", "f" * 400),
        _start("c3", "read", {"path": "nyxloom/tools/third.py", "offset": 10, "limit": 20}),
        _end("c3", "read", "r" * 40),
        _start("c4", "edit", {"path": "nyxloom/tools/third.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["per_file"]["nyxloom/tools/jsonl-metrics.py"]["kind"] == "slice"
    assert d["per_file"]["nyxloom/tools/other.py"]["kind"] == "full"
    assert d["per_file"]["nyxloom/tools/third.py"]["kind"] == "slice"
    kinds = {ev["path"]: ev["kind"] for ev in d["events"]}
    assert kinds["nyxloom/tools/jsonl-metrics.py"] == "slice"
    assert kinds["nyxloom/tools/other.py"] == "full"

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "slice" in out and "full" in out
    # the per-tool split is the line `orient` cannot print for Claude Code
    assert "tool split: bash" in out
    assert "~310 tokens read" in out        # (800 + 400 + 40) // 4


# ---------------------------------------------------------------------------
# 4. no mutation at all: boundary None, said out loud, never a crash
# ---------------------------------------------------------------------------

def test_stream_without_mutation_reports_no_boundary(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "no-edit.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "git log --oneline -5"}),
        _end("c1", "bash", "l" * 400),
        _start("c2", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _end("c2", "bash", "d" * 400),
        {"type": "agent_end"},
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] is None
    assert d["orientation_calls"] == 2
    assert d["total_chars"] == 800

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "no recognized file mutation found" in out
    assert "whole stream is orientation" not in out
    assert "2 tool calls" in out or "2 calls" in out
    # the run-wide total is the same number the boundary branch prints
    assert "~200 tokens read" in out         # 800 chars // 4


# ---------------------------------------------------------------------------
# 4b. a path under the RUN'S OWN cwd counts, even when that directory is not in
#     the estate's REPO_TOP_DIRS list (`cmru/` is exactly that case)
# ---------------------------------------------------------------------------

def test_paths_relative_to_the_stream_cwd_are_classified(metrics, tmp_path):
    cwd = "/workspaces/vbpub/.worktrees/branch-x"
    stream = _write(tmp_path, "cwd.jsonl", [
        {"type": "session", "version": 3, "id": "01a2-cwd", "cwd": cwd},
        # relative to the run's cwd; `cmru/` matches no REPO_TOP_DIRS entry
        _start("c1", "bash", {"command": "cat cmru/src/cmru/versions.py"}),
        _end("c1", "bash", "a" * 400),
        # absolute, inside the same run's worktree: the same file afterwards
        _start("c2", "bash", {"command": f"cat {cwd}/cmru/src/cmru/versions.py"}),
        _end("c2", "bash", "b" * 400),
        _start("c3", "edit", {"path": "cmru/src/cmru/versions.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["per_file"]["cmru/src/cmru/versions.py"]["count"] == 2
    assert d["per_file"]["cmru/src/cmru/versions.py"]["chars"] == 800
    assert len(d["per_file"]) == 1
    assert d["total_tokens"] == 200


# ---------------------------------------------------------------------------
# 5. auto-detect: `orient` itself routes a pi stream to the pi engine
# ---------------------------------------------------------------------------

def test_orient_auto_detects_a_pi_stream(metrics, monkeypatch, capsys, tmp_path):
    """A pi stream routed through plain `orient` (no alias) must yield the pi
    numbers, and no Claude-only wording."""
    stream = _write(tmp_path, "auto.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "read", {"path": "nyxloom/docs/y.md"}),
        _end("c2", "read", "b" * 40),
        _start("c3", "edit", {"path": "nyxloom/docs/x.md"}),
    ])
    assert metrics.is_pi_stream(stream)
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] == 2 and d["total_tokens"] == 110

    out = _run_cli(metrics, monkeypatch, capsys, "orient", str(stream))
    assert "tool split: bash" in out        # the pi engine's own line
    assert "orientation ends at call #2" in out
    assert "~110 tokens read" in out
    assert "Edit/Write/NotebookEdit" not in out

    # the same file through the explicit alias is byte-identical
    alias_out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert alias_out == out


def test_orient_keeps_the_claude_path_for_a_claude_transcript(metrics, monkeypatch, capsys, tmp_path):
    claude = _write(tmp_path, "claude.jsonl", [
        {"type": "user", "message": {"role": "user", "content": "go"}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:00Z",
         "message": {"usage": {"input_tokens": 10, "output_tokens": 5}, "content": [
             {"type": "tool_use", "id": "t1", "name": "Read",
              "input": {"file_path": "/workspaces/dstdns/libs/x.py", "limit": 20}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "r" * 400}]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:01Z",
         "message": {"usage": {"input_tokens": 10, "output_tokens": 5}, "content": [
             {"type": "tool_use", "id": "t2", "name": "Edit",
              "input": {"file_path": "/workspaces/dstdns/libs/x.py"}}]}},
    ])
    assert not metrics.is_pi_stream(claude)
    claude_d = metrics.compute_orientation(claude)
    assert claude_d["boundary_idx"] == 1
    assert claude_d["orientation_calls"] == 1
    assert sum(v["chars"] for v in claude_d["per_file"].values()) == 400

    out = _run_cli(metrics, monkeypatch, capsys, "orient", str(claude))
    assert "tool split:" not in out                   # never routed to the pi engine
    assert "first Edit/Write/NotebookEdit" in out
    assert "1 read-tool" in out
    assert "~100 tokens read" in out                  # 400 chars read before the Edit


# ---------------------------------------------------------------------------
# 6. --handoff is reused unchanged (diff the read-set against scope.touch)
# ---------------------------------------------------------------------------

HANDOFF = """---
package: demo
scope:
  touch:
    - "nyxloom/docs/x.md"
    - "nyxloom/docs/z.md"
escalate_if:
  - "anything else"
---
body
"""


def test_handoff_diff_works_on_a_pi_stream(metrics, monkeypatch, capsys, tmp_path):
    (tmp_path / "handoff.md").write_text(HANDOFF)
    stream = _write(tmp_path, "handoff.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md nyxloom/docs/y.md"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "edit", {"path": "nyxloom/docs/x.md"}),
    ])
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream),
                   "--handoff", str(tmp_path / "handoff.md"))
    assert "[in scope.touch]" in out
    assert "[NOT in scope.touch]" in out              # the read-set is diffed, not just printed
    assert "nyxloom/docs/y.md" in out                 # read but not declared
    assert "nyxloom/docs/z.md" in out                 # declared but never read
    _, _, tail = out.partition("READ BUT NOT IN scope.touch")
    assert "nyxloom/docs/y.md" in tail               # y.md really is in the gap list
    assert "escalate_if" not in tail                 # only scope.touch entries enter the set


def test_json_output_carries_the_engine_and_tool_split(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "json.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "read", {"path": "nyxloom/docs/y.md"}),
        _end("c2", "read", "b" * 80),
        _start("c3", "edit", {"path": "nyxloom/docs/x.md"}),
    ])
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream), "--json")
    payload = json.loads(out[out.index("{"):])
    assert payload["engine"] == "pi"
    assert payload["boundary_idx"] == 2
    assert payload["tool_split"]["bash"]["calls"] == 1
    assert payload["tool_split"]["bash"]["chars"] == 400
    assert payload["tool_split"]["read"]["tokens"] == 20


# ---------------------------------------------------------------------------
# 7. detection reads the RECORD TYPE, not the words in the line
# ---------------------------------------------------------------------------

def test_a_claude_transcript_quoting_pi_event_names_stays_claude(metrics, tmp_path):
    """A controller transcript that merely DISCUSSES this tool quotes
    `tool_execution_start` verbatim. A substring sniff routes it to the pi engine,
    which finds no `tool_use` block there and reports 0 calls / 0 tokens -- a
    false zero for a real, fully populated Claude session. Only a record whose
    own `type` is pi's may select the pi engine."""
    claude = _write(tmp_path, "quoting.jsonl", [
        {"type": "user", "message": {"role": "user", "content": [
            "the pi stream uses tool_execution_start / tool_execution_end"]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:00Z",
         "message": {"usage": {"input_tokens": 10, "output_tokens": 5}, "content": [
             {"type": "tool_use", "id": "t1", "name": "Read",
              "input": {"file_path": "/workspaces/dstdns/libs/x.py"}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "r" * 400}]}},
    ])
    assert not metrics.is_pi_stream(claude)
    # the Claude engine still sees the call; the pi engine would see none
    d = metrics.compute_orientation(claude)
    assert d["orientation_calls"] == 1
    assert metrics.compute_orientation_pi(claude)["orientation_calls"] == 0


# ---------------------------------------------------------------------------
# 8. one bash result covering several files is attributed once
# ---------------------------------------------------------------------------

def test_multi_file_bash_result_is_not_attributed_to_every_file(metrics, tmp_path):
    """`cat a b` returns ONE result whose length covers both files; attributing
    its whole length to each file doubles the per-file table. The call's own cost
    (and the run total) is unchanged."""
    stream = _write(tmp_path, "multi.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md nyxloom/docs/y.md"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "edit", {"path": "nyxloom/docs/x.md"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert len(d["per_file"]) == 2                       # both files are named
    assert sum(v["chars"] for v in d["per_file"].values()) == 400   # but costed once
    assert d["total_chars"] == 400                       # the call's cost is intact
    assert d["tool_split"]["bash"]["chars"] == 400


# ---------------------------------------------------------------------------
# 9. boundaries and classification stay honest around shell commands
# ---------------------------------------------------------------------------

def test_bash_file_writes_end_orientation_and_are_reported(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "bash-writes.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "python3 - <<'PY'\nfrom pathlib import Path\nPath('nyxloom/src/nyxloom/cli.py').write_text('changed')\nPY"}),
        _end("c1", "bash", "written"),
        _start("c2", "bash", {"command": "perl -i -pe 's/old/new/' nyxloom/src/nyxloom/cli.py"}),
        _end("c2", "bash", "changed"),
        _start("c3", "edit", {"path": "nyxloom/src/nyxloom/cli.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_idx"] == 0
    assert d["boundary_kind"] == "bash_write"
    assert d["orientation_calls"] == 0
    assert d["mutating_bash_calls"] == 2
    assert d["first_mutating_bash_call"] == 0

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "mutating bash: 2 calls (first at #0)" in out


def test_stored_pi_session_is_refused_instead_of_routed_as_a_run(metrics, monkeypatch, capsys, tmp_path):
    stored = _write(tmp_path, "stored.jsonl", [
        _session(),
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "toolCall", "id": "call-1", "name": "read",
             "arguments": {"path": "nyxloom/src/nyxloom/cli.py"}},
        ]}},
    ])
    assert not metrics.is_pi_stream(stored)
    with pytest.raises(SystemExit, match="stored pi session"):
        _run_cli(metrics, monkeypatch, capsys, "orient", str(stored))


def test_stored_pi_compaction_records_do_not_turn_a_session_into_a_run(
    metrics, monkeypatch, capsys, tmp_path,
):
    stored = _write(tmp_path, "stored-compaction.jsonl", [
        _session(),
        {"type": "compaction_start", "timestamp": "2026-12-04T06:00:00Z"},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "toolCall", "id": "call-1", "name": "read",
             "arguments": {"path": "nyxloom/src/nyxloom/cli.py"}},
        ]}},
    ])

    assert metrics._pi_stream_header(stored)["shape"] == "stored"
    assert not metrics.is_pi_stream(stored)
    with pytest.raises(SystemExit, match="stored pi session"):
        _run_cli(metrics, monkeypatch, capsys, "orient", str(stored))


def test_pi_run_only_inventory_excludes_adapter_compaction_records(metrics):
    assert metrics.PI_RUN_ONLY_TYPES.isdisjoint(
        set(pi_adapter.COMPACTION_RECORD_TYPES)
    )


def test_unknown_pi_record_types_mark_the_measurement_incomplete(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "unknown-event.jsonl", [
        _session(),
        {"type": "agent_start"},
        {"type": "tool_execution_begin", "toolCallId": "c1", "toolName": "read",
         "args": {"path": "nyxloom/src/nyxloom/cli.py"}},
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["measurement_complete"] is False
    assert d["unknown_record_types"] == {"tool_execution_begin": 1}
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "unrecognized pi record types" in out
    assert "whole stream is orientation" not in out


def test_orient_refuses_unclassified_jsonl_but_accepts_zero_call_claude(
    metrics, monkeypatch, capsys, tmp_path,
):
    unknown = _write(tmp_path, "unknown.jsonl", [
        {"type": "candidate", "payload": "not a transcript"},
    ])
    with pytest.raises(SystemExit, match="unrecognized session JSONL"):
        _run_cli(metrics, monkeypatch, capsys, "orient", str(unknown))

    zero_call = _write(tmp_path, "zero-call-claude.jsonl", [
        {"type": "assistant", "message": {"usage": {}, "content": []}},
    ])
    out = _run_cli(metrics, monkeypatch, capsys, "orient", str(zero_call), "--json")
    payload = json.loads(out[out.index("{"):])
    assert payload["engine"] == "claude"
    assert payload["orientation_calls"] == 0


def test_glob_patterns_are_not_counted_as_files(metrics):
    for pattern in ("nyxloom/tests/*.py", "nyxloom/tests/test_?.py",
                    "nyxloom/{src,tests}/x.py"):
        assert metrics.extract_bash_paths(f"cat {pattern}") == []


def test_cd_and_relative_paths_normalize_to_the_stream_cwd(metrics, tmp_path):
    cwd = "/workspaces/vbpub"
    stream = _write(tmp_path, "cd-relative.jsonl", [
        {"type": "session", "version": 3, "id": "01a2-cd", "cwd": cwd},
        _start("c1", "bash", {"command": "cd nyxloom && cat src/nyxloom/cli.py && cat /workspaces/vbpub/nyxloom/src/nyxloom/cli.py"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "edit", {"path": "nyxloom/src/nyxloom/cli.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert set(d["per_file"]) == {"nyxloom/src/nyxloom/cli.py"}
    assert d["per_file"]["nyxloom/src/nyxloom/cli.py"]["count"] == 2


def test_awk_wc_and_mixed_read_kinds_are_classified_per_file(metrics, tmp_path):
    stream = _write(tmp_path, "awk-wc.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "awk 'NR <= 5' nyxloom/src/nyxloom/cli.py && wc -l nyxloom/src/nyxloom/config.py"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "bash", {"command": "sed -n '1,5p' nyxloom/src/nyxloom/cli.py && cat nyxloom/src/nyxloom/events.py"}),
        _end("c2", "bash", "b" * 400),
        _start("c3", "edit", {"path": "nyxloom/src/nyxloom/events.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["per_file"]["nyxloom/src/nyxloom/cli.py"]["count"] == 2
    assert d["per_file"]["nyxloom/src/nyxloom/config.py"]["count"] == 1
    assert d["per_file"]["nyxloom/src/nyxloom/cli.py"]["kind"] == "slice"
    assert d["per_file"]["nyxloom/src/nyxloom/events.py"]["kind"] == "full"


def test_file_paths_outside_known_roots_are_reported_unclassified(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "external-path.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat /tmp/external-project/src/module.py"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "edit", {"path": "nyxloom/src/nyxloom/cli.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["unclassified_paths"] == ["/tmp/external-project/src/module.py"]
    assert d["records_complete"] is True
    assert d["paths_complete"] is False
    assert d["measurement_complete"] is False
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "Pi record measurement: complete" in out
    assert "Path report: 1 unclassified file path(s) reported" in out
    assert "unclassified file paths from 1 calls:" in out
    assert "/tmp/external-project/src/module.py" in out


def test_python_file_reads_are_reported_as_unclassified(metrics, tmp_path):
    stream = _write(tmp_path, "python-read.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "python3 - <<'PY'\nfrom pathlib import Path\nprint(Path('nyxloom/src/nyxloom/cli.py').read_text())\nPY"}),
        _end("c1", "bash", "a" * 400),
        _start("c2", "edit", {"path": "nyxloom/src/nyxloom/cli.py"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["unclassified_paths"] == ["nyxloom/src/nyxloom/cli.py"]


def test_record_vocabulary_tracks_the_shared_pi_adapter(metrics):
    assert pi_adapter.DELIBERATE_SKIP_RECORDS <= metrics.PI_KNOWN_RECORD_TYPES
    assert set(pi_adapter.MESSAGE_RECORD_TYPES) <= metrics.PI_KNOWN_RECORD_TYPES
    assert set(pi_adapter.COMPACTION_RECORD_TYPES) <= metrics.PI_KNOWN_RECORD_TYPES
    rendered = (
        set(pi_adapter.MESSAGE_RECORD_TYPES)
        | set(pi_adapter.COMPACTION_RECORD_TYPES)
        | {"branch_summary", "custom_message", "context_edit"}
    )
    assert metrics.PI_KNOWN_RECORD_TYPES == (
        pi_adapter.DELIBERATE_SKIP_RECORDS | rendered
    )


def test_duplicate_or_orphan_results_and_killed_calls_are_visible(metrics, tmp_path):
    stream = _write(tmp_path, "result-anomalies.jsonl", [
        _session(),
        _start("c1", "bash", {"command": "cat nyxloom/docs/x.md"}),
        _end("c1", "bash", "a" * 400),
        _end("c1", "bash", "b" * 400),
        _end("orphan", "bash", "c" * 400),
        _start("c2", "bash", {"command": "cat nyxloom/docs/y.md"}),
        _start("c3", "edit", {"path": "nyxloom/docs/z.md"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["total_chars"] == 400
    assert d["duplicate_end_ids"] == ["c1"]
    assert d["orphan_ends"] == ["orphan"]
    assert d["unpaired_calls"] == ["c2"]
    assert d["measurement_complete"] is False


def test_duplicate_tool_call_start_is_reported_without_double_charging(
    metrics, monkeypatch, capsys, tmp_path
):
    stream = _write(tmp_path, "duplicate-start.jsonl", [
        _session(),
        _start("c1", "read", {"path": "nyxloom/docs/a.md"}),
        _start("c1", "read", {"path": "nyxloom/docs/a.md"}),
        _end("c1", "read", "x" * 400),
        _start("c2", "edit", {"path": "nyxloom/docs/b.md"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["tool_split"]["read"]["calls"] == 1
    assert d["total_chars"] == 400
    assert d["duplicate_start_ids"] == ["c1"]
    assert d["records_complete"] is False
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "duplicate tool-call starts: 1" in out


def test_unrecognized_result_shape_is_an_incomplete_record_measurement(
    metrics, monkeypatch, capsys, tmp_path
):
    stream = _write(tmp_path, "unknown-result.jsonl", [
        _session(),
        _start("c1", "read", {"path": "nyxloom/docs/a.md"}),
        {"type": "tool_execution_end", "toolCallId": "c1",
         "result": {"unrecognized": "opaque"}},
        _start("c2", "edit", {"path": "nyxloom/docs/b.md"}),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["total_chars"] == 0
    assert d["unmeasured_results"] == 1
    assert d["records_complete"] is False
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "Pi record measurement: incomplete" in out
    assert "tool results with unrecognized shape: 1" in out


def test_orient_refuses_unreadable_input_with_a_direct_error(
    metrics, monkeypatch, capsys, tmp_path
):
    missing = tmp_path / "missing.jsonl"
    with pytest.raises(SystemExit, match="cannot read session file"):
        _run_cli(metrics, monkeypatch, capsys, "orient", str(missing))


def test_claude_bash_external_paths_are_reported_and_costed(metrics, monkeypatch, capsys, tmp_path):
    transcript = _write(tmp_path, "claude-external.jsonl", [
        {"type": "assistant", "timestamp": "2026-12-04T00:00:00Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1},
                     "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
                                    "input": {"command": "cat /tmp/external-project/src/module.py"}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "x" * 400},
        ]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:01Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1},
                     "content": [{"type": "tool_use", "id": "t2", "name": "Edit",
                                    "input": {"file_path": "/workspaces/vbpub/nyxloom/src/x.py"}}]}},
    ])
    d = metrics.compute_orientation(transcript)
    assert d["total_chars"] == 400
    assert d["unclassified_paths"] == ["/tmp/external-project/src/module.py"]
    out = _run_cli(metrics, monkeypatch, capsys, "orient", str(transcript))
    assert "unclassified file paths" in out
    assert "Path report: 1 unclassified file path(s) reported" in out
    assert "/tmp/external-project/src/module.py" in out


def test_orientation_without_path_inventory_does_not_claim_classification(metrics, capsys):
    metrics._print_orientation(
        "legacy", {
            "per_file": {}, "boundary_idx": None, "orientation_calls": 0,
            "total_tokens": 0, "bash_calls_before_boundary": 0, "events": [],
        }, None, False, "edit", "calls", False,
    )
    assert "Path report:" not in capsys.readouterr().out


def test_claude_boundary_labels_its_assistant_message_index(metrics, monkeypatch, capsys, tmp_path):
    transcript = _write(tmp_path, "claude-batched.jsonl", [
        {"type": "assistant", "timestamp": "2026-12-04T00:00:00Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "t1", "name": "Read",
              "input": {"file_path": "/workspaces/dstdns/libs/a.py"}},
             {"type": "tool_use", "id": "t2", "name": "Read",
              "input": {"file_path": "/workspaces/dstdns/libs/b.py"}},
             {"type": "tool_use", "id": "t3", "name": "Edit",
              "input": {"file_path": "/workspaces/dstdns/libs/a.py"}},
         ]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "a" * 80},
            {"type": "tool_result", "tool_use_id": "t2", "content": "b" * 80},
        ]}},
    ])
    out = _run_cli(metrics, monkeypatch, capsys, "orient", str(transcript))
    assert "orientation ends at assistant message #0" in out
    assert "2 read-tool calls before it (including earlier calls in the boundary message)" in out


def test_path_helpers_cover_repo_cwd_and_external_boundaries(metrics):
    assert metrics._looks_like_repo_path("nyxloom/src/a.py")
    assert not metrics._looks_like_repo_path("nyxloom/*.py")
    assert metrics._normalize_path("/workspaces/dstdns/libs/a.py") == "libs/a.py"
    found = metrics.extract_bash_paths(
        "sed -n '1,5p' libs/a.py && awk 'NR < 4' applications/b.py && cat nyxloom/src/c.py",
    )
    assert found == [("libs/a.py", "sed"), ("applications/b.py", "awk"),
                     ("nyxloom/src/c.py", "cat")]
    assert metrics._unclassified_absolute_paths(
        "cat /tmp/external/src/a.py /workspaces/dstdns/libs/a.py /checkout/nyxloom/a.py "
        "/dev/null /tmp/glob/*.py", ("/checkout/",)
    ) == ["/tmp/external/src/a.py"]
    assert metrics._unclassified_python_paths(
        "python -c \"Path('/tmp/external/src/a.py').read_text()\""
    ) == ["/tmp/external/src/a.py"]
    assert metrics._unclassified_python_paths(
        "python -c \"Path('plain-name') + open('*.py') + Path('relative/a.py')\""
    ) == ["relative/a.py"]


def test_pi_bash_path_resolution_uses_cwd_then_known_roots(metrics):
    classified, outside = metrics._pi_bash_paths(
        "cat /workspaces/dstdns/libs/a.py && cat libs/b.py && "
        "cat new-project/src/c.py && cat /checkout/nyxloom/d.py",
        ("/checkout/",),
    )
    assert [row[0] for row in classified] == [
        "libs/a.py", "libs/b.py", "new-project/src/c.py", "nyxloom/d.py"]
    assert outside == []
    assert metrics._pi_bash_paths("cat unknown/a.py", ()) == ([], ["unknown/a.py"])
    assert metrics._pi_bash_paths("cat cli.py", ()) == ([], ["cli.py"])
    assert metrics._pi_bash_paths("cat cli.py", ("/checkout/",)) == (
        [("cli.py", "cat", "full")], [])
    assert metrics._pi_bash_paths("cat . ..", ("/checkout/",)) == ([], [])
    assert metrics._pi_bash_paths("cat libs/a.py", ()) == (
        [("libs/a.py", "cat", "full")], [])
    assert metrics._pi_bash_paths("cat new-project/src/b.py", ()) == (
        [], ["new-project/src/b.py"])
    assert metrics._pi_bash_paths("cd ~ && cat unknown/a.py", ("/checkout/",)) == (
        [], ["unknown/a.py"])
    assert metrics._pi_bash_paths("cd - && cat unknown/a.py", ("/checkout/",)) == (
        [], ["unknown/a.py"])
    assert metrics._pi_bash_paths("cd $ROOT && cat unknown/a.py", ("/checkout/",)) == (
        [], ["unknown/a.py"])
    assert metrics._pi_bash_paths("cat new-project/*.py && cat plain", ()) == ([], [])


def test_bash_mutation_heuristic_covers_common_writers_and_filters(metrics):
    command = (
        "printf x > report.txt && "
        "perl -i -pe 's/a/b/' src/a.py && sed -i 's/a/b/' src/b.py && "
        "tee src/c.py && cp src/a.py src/d.py && mv src/a.py src/e.py && "
        "install src/a.py src/f.py && git commit -m saved && "
        "rm src/g.py && touch src/h.py && truncate -s 0 src/i.py && "
        "mkdir build && rmdir old-build && chmod +x src/j.py && "
        "echo ignored > /dev/null && tee /dev/null && "
        "perl -i -pe 's/a/b/' src/*.py && cp src/a.py src/*.py && "
        "rm /dev/null src/*.py"
    )
    targets = set(metrics._bash_mutation_targets(command))
    assert {"report.txt", "src/a.py", "src/b.py", "src/c.py", "src/d.py",
            "src/e.py", "src/f.py", "<git worktree>", "src/g.py", "src/h.py",
            "src/i.py", "build", "old-build", "src/j.py"} <= targets
    assert "/dev/null" not in targets
    # This mixed fixture includes a cp wildcard, which the shared extractor also sees.
    # Separate cases below pin the command-specific in-place and destructive scans.
    assert "src/*.py" in targets


@pytest.mark.parametrize("command, expected", [
    ("perl -pi -e 's/x/y/' src/a.py", "src/a.py"),
    ("sed -ni 's/x/y/' src/b.py", "src/b.py"),
    ("sed --in-place=.bak 's/x/y/' src/c.py", "src/c.py"),
    ("git -C /tmp/checkout commit -m saved", "<git worktree>"),
])
def test_bash_mutation_heuristic_handles_compound_in_place_and_git_options(
    metrics, command, expected,
):
    assert expected in metrics._bash_mutation_targets(command)


@pytest.mark.parametrize("command", [
    "perl -Mstrict -e 'print 1' nyxloom/src/a.py",
    "perl -Ilib -e 'print 1' nyxloom/src/a.py",
])
def test_bash_mutation_heuristic_ignores_value_taking_perl_options(
    metrics, command,
):
    assert metrics._bash_mutation_targets(command) == []


def test_bash_write_scan_does_not_treat_sed_script_file_as_in_place_flag(metrics):
    command = "sed -f -i nyxloom/src/script.sed nyxloom/src/input.py"
    commands = metrics._bash_commands(command)

    assert metrics._bash_mutation_targets(command) == []
    assert metrics._extract_bash_writes(command, [], commands) == []


@pytest.mark.parametrize("program, tokens, expected", [
    ("other", ["-i"], False),
    ("perl", [], False),
    ("perl", ["--"], False),
    ("perl", ["-"], False),
    ("perl", ["-", "-i"], False),
    ("perl", ["source.py"], False),
    ("perl", ["--unknown"], False),
    ("perl", ["-e", "-i"], False),
    ("perl", ["-e"], False),
    ("perl", ["-e", "code", "--", "-i"], False),
    ("perl", ["-Eprint 1", "-i"], True),
    ("perl", ["-M"], False),
    ("perl", ["-Mstrict"], False),
    ("perl", ["-M", "-pi"], False),
    ("perl", ["-I", "-pi"], False),
    ("perl", ["-M", "strict", "-pi"], True),
    ("perl", ["-Mstrict", "-pi"], True),
    ("perl", ["-pni"], True),
    ("perl", ["-li"], True),
    ("perl", ["-lpi"], True),
    ("perl", ["-l5pi"], True),
    ("perl", ["-0pi"], True),
    ("perl", ["-012pi"], True),
    ("perl", ["-0xFFpi"], True),
    ("perl", ["-0xpi"], False),
    ("perl", ["-pn"], False),
    ("perl", ["-l", "-pi"], True),
    ("perl", ["-d:debugger", "-pi"], True),
    ("perl", ["-d", "-pi"], True),
    ("perl", ["-dt", "-pi"], True),
    ("perl", ["-dti"], True),
    ("perl", ["-Fpattern", "-i"], True),
    ("perl", ["-F", "-i"], True),
    ("perl", ["-C", "-pi"], True),
    ("perl", ["-x", "-pi"], True),
    ("perl", ["-Dvaluei", "-p"], False),
    ("perl", ["-pMstricti"], False),
    ("perl", ["-V", "-pi"], False),
    ("perl", ["-h", "-pi"], False),
    ("perl", ["-qpi"], False),
    ("sed", ["--in-place"], True),
    ("sed", ["--in-place=.bak"], True),
    ("sed", ["-f", "-i", "script.sed", "input.py"], False),
    ("sed", ["-e-i", "input.py"], False),
    ("sed", ["-e", "-i", "script.sed", "input.py"], False),
    ("sed", ["-e", "s/i/x/", "-i", "input.py"], True),
    ("sed", ["-f", "script.sed", "-i", "input.py"], True),
    ("sed", ["--expression", "-i", "script.sed", "input.py"], False),
    ("sed", ["--expression=s/i/x/", "--in-place", "input.py"], True),
    ("sed", ["--file", "script.sed", "--in-place", "input.py"], True),
    ("sed", ["--file=script.sed", "--in-place", "input.py"], True),
    ("sed", ["--line-length", "72", "-i", "script.sed", "input.py"], True),
    ("sed", ["--line-length=72", "-i", "script.sed", "input.py"], True),
    ("sed", ["--debug", "--in-place", "input.py"], True),
    ("sed", ["--unknown", "--in-place", "input.py"], False),
    ("sed", ["--expression"], False),
    ("sed", ["-e"], False),
    ("sed", ["--line-length"], False),
    ("sed", ["--", "script.sed", "-i"], False),
    ("sed", ["-", "--in-place", "input.py"], True),
    ("sed", ["-l", "72", "-i", "script.sed", "input.py"], True),
    ("sed", ["-l72", "-i", "script.sed", "input.py"], True),
    ("sed", ["s/a/b/", "-i", "input.py"], True),
    ("sed", ["-x", "--in-place"], False),
    ("sed", ["-n"], False),
])
def test_in_place_option_parser_is_closed_and_respects_argument_boundaries(
    metrics, program, tokens, expected,
):
    assert metrics._parse_in_place_options(tokens, program)[0] is expected


@pytest.mark.parametrize("program, tokens, expected", [
    ("perl", ["-i", "script.pl", "input.py"], (True, ["input.py"])),
    ("perl", ["-e", "code", "-i", "input.py"], (True, ["input.py"])),
    ("perl", ["-e", "code", "input.py", "-i"], (False, ["input.py", "-i"])),
    ("perl", ["-e", "code", "--", "-i", "input.py"],
     (False, ["-i", "input.py"])),
    ("sed", ["-i", "script.sed", "input.py"], (True, ["input.py"])),
    ("sed", ["-i", "-e", "script.sed", "input.py"], (True, ["input.py"])),
])
def test_in_place_option_parser_returns_only_file_operands(
    metrics, program, tokens, expected,
):
    assert metrics._parse_in_place_options(tokens, program) == expected


@pytest.mark.parametrize("tokens, expected", [
    ([], None),
    (["--"], None),
    (["--", "commit"], "commit"),
    (["--git-dir=/tmp/repo.git", "commit"], "commit"),
    (["-C/tmp/checkout", "commit"], "commit"),
    (["-cuser.name=Agent", "commit"], "commit"),
    (["--bare", "commit"], "commit"),
    (["status"], "status"),
])
def test_git_subcommand_skips_global_options(metrics, tokens, expected):
    assert metrics._git_subcommand(tokens) == expected


def test_boundary_target_does_not_claim_to_be_first_write_in_a_bash_call(
    metrics, monkeypatch, capsys, tmp_path,
):
    stream = _write(tmp_path, "redirect-order.jsonl", [
        _session(),
        _start("c1", "bash", {
            "command": "sed -i 's/x/y/' nyxloom/src/first.py > nyxloom/log.txt",
        }),
        _end("c1", "bash", "changed"),
    ])
    d = metrics.compute_orientation_pi(stream)
    assert d["boundary_target"] == "nyxloom/log.txt"

    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream))
    assert "recognized Bash-mediated write" in out
    assert "first recognized Bash-mediated write" not in out


@pytest.mark.parametrize(
    ("command", "expected_target"),
    [
        ("perl -i -pe 's/x/y/' src/*.py", "src/*.py"),
        ("rm src/*.py", "src/*.py"),
        ("install source.py src/*.py", "src/*.py"),
    ],
)
def test_bash_mutation_heuristic_keeps_glob_targets_for_mutating_commands(
    metrics, command, expected_target,
):
    assert expected_target in metrics._bash_mutation_targets(command)


@pytest.mark.parametrize(
    "command",
    [
        "perl -i -pe 's/x/y/' /dev/null",
        "cp source.py /dev/null",
    ],
)
def test_bash_mutation_heuristic_excludes_dev_targets(metrics, command):
    assert "/dev/null" not in metrics._bash_mutation_targets(command)


def test_bash_lexer_finds_writes_in_loops_wrappers_and_chains(metrics):
    loop = "for n in 1 2; do perl -i -pe 's/x/y/' src/a.py; done"
    chained = "sed -n '1,5p' a.py; sed -i 's/x/y/' b.py"
    wrapped = "sudo env MODE=x nohup time perl -i -pe 's/x/y/' src/c.py"
    nested_shell = "bash -c 'sed -i s/x/y/ src/d.py'"
    find_exec = r"find src -name '*.py' -exec perl -i -pe 's/x/y/' {} \;"

    assert "src/a.py" in metrics._bash_mutation_targets(loop)
    assert metrics._bash_mutation_targets(chained) == ["b.py"]
    assert "src/c.py" in metrics._bash_mutation_targets(wrapped)
    assert "src/d.py" in metrics._bash_mutation_targets(nested_shell)
    assert any(Path(tokens[0]).name == "perl"
               for tokens in metrics._bash_commands(find_exec))

    classified, outside = metrics._pi_bash_paths(
        "cd /checkout; cat src/a.py; grep needle src/b.py", ("/checkout/",)
    )
    assert classified == [
        ("src/a.py", "cat", "full"), ("src/b.py", "grep", "full")
    ]
    assert outside == []
    assert metrics.is_gate_command("sed -n '1,5p' a.py; pytest -q") is True


def test_nested_shell_redirects_and_unspaced_operators_are_writes(metrics):
    nested = "bash -c 'cat > /tmp/x.py'"
    find_exec = r"find . -exec sh -c 'echo x > {}' \;"

    assert metrics._bash_redirect_targets(nested) == ["/tmp/x.py"]
    assert metrics._bash_mutation_targets(nested) == ["/tmp/x.py"]
    assert "<find target>" in metrics._bash_mutation_targets(find_exec)
    assert metrics._bash_redirect_targets("cat>f.py") == ["f.py"]
    assert metrics._bash_mutation_targets("echo x>out.txt") == ["out.txt"]


def test_mutation_scan_reuses_redirect_and_command_scans(metrics, monkeypatch):
    redirect_calls = []
    command_calls = []
    original_redirect_scan = metrics._bash_redirect_targets
    original_command_scan = metrics._bash_commands

    def track_redirect_scan(command):
        redirect_calls.append(command)
        return original_redirect_scan(command)

    def track_command_scan(command):
        command_calls.append(command)
        return original_command_scan(command)

    monkeypatch.setattr(metrics, "_bash_redirect_targets", track_redirect_scan)
    monkeypatch.setattr(metrics, "_bash_commands", track_command_scan)

    assert metrics._bash_mutation_targets("printf x > output.txt") == ["output.txt"]
    assert len(redirect_calls) == 1
    assert len(command_calls) == 1


def test_nested_shell_scanner_deduplicates_repeated_script_text(metrics):
    command = "bash -c 'echo x > out.txt'; sh -c 'echo x > out.txt'"

    assert metrics._bash_nested_scripts(command) == ["echo x > out.txt"]


def test_nested_shell_scanner_has_a_named_depth_limit(metrics, monkeypatch):
    # Re-quoting a shell string at every nesting level grows exponentially.
    # Scale the test limit down so the real public scanner boundary stays
    # covered without constructing an enormous argv.
    depth_limit = min(metrics.MAX_SHELL_NESTING, 6)
    monkeypatch.setattr(metrics, "MAX_SHELL_NESTING", depth_limit)
    command = "cat > out.txt"
    for _ in range(depth_limit):
        command = f"bash -c {shlex.quote(command)}"

    assert metrics._bash_redirect_targets(command) == ["out.txt"]
    assert metrics._bash_commands(command) == [["cat", ">", "out.txt"]]

    too_deep = f"bash -c {shlex.quote(command)}"
    assert len(metrics._bash_nested_scripts(too_deep)) <= depth_limit
    assert metrics._bash_redirect_targets(too_deep) == []
    assert metrics._bash_commands(too_deep) == []
    assert metrics._bash_mutation_targets(too_deep) == []
    assert metrics._bash_commands("echo x", depth=metrics.MAX_SHELL_NESTING + 1) == []
    assert metrics._bash_commands_from_tokens(
        ["echo", "x"], depth=metrics.MAX_SHELL_NESTING + 1,
    ) == []
    assert metrics._bash_nested_script_targets(
        "bash -c 'echo x'", depth=metrics.MAX_SHELL_NESTING,
    ) == []
    assert metrics._nested_shell_script_targets_from_tokens(
        ["bash", "-c", "echo x"], depth=metrics.MAX_SHELL_NESTING + 1,
    ) == []


def test_extract_bash_writes_uses_shared_scans(metrics):
    assert metrics.extract_bash_writes("printf x > src/output.txt") == [
        "src/output.txt",
    ]


@pytest.mark.parametrize("command, expected", [
    (
        "perl -I lib -pi -e 's/x/y/' nyxloom/src/input.py",
        "nyxloom/src/input.py",
    ),
    (
        "perl -e 's/x/y/' -i nyxloom/src/input.py",
        "nyxloom/src/input.py",
    ),
    (
        "sed -i -e 's/a/b/' -f nyxloom/src/script.sed nyxloom/src/input.py",
        "nyxloom/src/input.py",
    ),
])
def test_in_place_scans_return_only_input_file_targets(metrics, command, expected):
    assert metrics._bash_mutation_targets(command) == [expected]
    assert metrics.extract_bash_writes(command) == [expected]


def test_bash_path_scanner_trims_closing_shell_punctuation(metrics):
    assert metrics._pi_bash_paths(
        "cat $(wc -l src/a.py)", ("/checkout/",),
    ) == ([("src/a.py", "cat", "full")], [])
    assert metrics._pi_bash_paths(
        "(cd src && cat a.py)", ("/checkout/",),
    ) == ([("src/a.py", "cat", "full")], [])
    assert metrics._pi_bash_paths(
        "cat 'src/a.py,'", ("/checkout/",),
    ) == ([("src/a.py,", "cat", "full")], [])


def test_bash_lexer_unwraps_control_words_and_wrapper_options(metrics):
    assert metrics._bash_commands("") == []
    assert metrics._unwrap_shell_prefix([]) == []
    assert metrics._unwrap_shell_prefix(["(", "cd", "src"]) == ["cd", "src"]
    assert metrics._bash_commands_from_tokens([]) == []
    assert metrics._shell_c_script([]) is None
    assert metrics._bash_mutation_targets("MODE=x perl -i -pe 's/x/y/' src/a.py") == [
        "src/a.py"
    ]
    control = (
        "if true; then while true; do sed -i 's/x/y/' src/b.py; done; "
        "else until false; do perl -i -pe 's/x/y/' src/c.py; done; fi"
    )
    assert {"src/b.py", "src/c.py"} <= set(metrics._bash_mutation_targets(control))
    assert "src/d.py" in metrics._bash_mutation_targets(
        "! perl -i -pe 's/x/y/' src/d.py"
    )
    assert "src/e.py" in metrics._bash_mutation_targets(
        "{ perl -i -pe 's/x/y/' src/e.py; }"
    )
    assert "src/f.py" in metrics._bash_mutation_targets(
        "sudo -u vscode -- perl -i -pe 's/x/y/' src/f.py"
    )
    assert metrics._bash_commands("sudo -u") == []
    assert "src/g.py" in metrics._bash_mutation_targets(
        "env --unset TEMP MODE=x perl -i -pe 's/x/y/' src/g.py"
    )
    assert "src/h.py" in metrics._bash_mutation_targets(
        "time -o /tmp/time.log perl -i -pe 's/x/y/' src/h.py"
    )
    assert "src/i.py" in metrics._bash_mutation_targets(
        "xargs -n 1 perl -i -pe 's/x/y/' src/i.py"
    )
    assert "src/j.py" in metrics._bash_mutation_targets(
        "nohup -- perl -i -pe 's/x/y/' src/j.py"
    )
    assert "src/k.py" in metrics._bash_mutation_targets(
        "bash -- -c 'sed -i s/x/y/ src/k.py'"
    )
    assert "src/l.py" in metrics._bash_mutation_targets(
        "sh -lc 'sed -i s/x/y/ src/l.py'"
    )
    assert metrics._bash_commands("bash -c") == []
    assert metrics._bash_commands("bash -x script.sh") == [["bash", "-x", "script.sh"]]
    assert metrics._bash_commands("pytest '") == []

    assert metrics._find_exec_commands(["find", ".", "-exec", ";"]) == []
    assert metrics._find_exec_commands(["find", ".", "-exec", "perl", ";"]) == [
        ["perl"]
    ]
    assert metrics._find_exec_commands(
        ["find", ".", "-exec", "perl", "{}", "+"]
    ) == [["perl", "<find target>"]]

    assert metrics.is_gate_command("grep pytest README.md") is False
    assert metrics.is_gate_command("sudo env PATH=/usr/bin pytest -q") is True
    assert metrics.is_gate_command("pytest '") is False


def test_claude_orientation_counts_paths_before_bash_and_native_writes(metrics, tmp_path):
    transcript = _write(tmp_path, "claude-mutations.jsonl", [
        {"type": "assistant", "timestamp": "2026-12-04T00:00:00Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "ignored", "name": "TaskCreate", "input": {}},
         ]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:01Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "read", "name": "Bash",
              "input": {"command": "cat nyxloom/docs/a.md nyxloom/docs/b.md"}},
         ]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "read", "content": "r" * 400},
        ]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:02Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "write1", "name": "Bash",
              "input": {"command": "echo x > nyxloom/docs/out.txt"}},
         ]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:03Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "write2", "name": "Bash",
              "input": {"command": "tee nyxloom/docs/later.txt"}},
         ]}},
        {"type": "assistant", "timestamp": "2026-12-04T00:00:04Z",
         "message": {"usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
             {"type": "tool_use", "id": "late-read", "name": "Bash",
              "input": {"command": "cat nyxloom/docs/after.md"}},
         ]}},
    ])
    d = metrics.compute_orientation(transcript)
    assert d["boundary_idx"] == 2
    assert d["boundary_kind"] == "bash_write"
    assert d["boundary_target"] == "nyxloom/docs/out.txt"
    assert d["orientation_calls"] == 1
    assert d["mutating_bash_calls"] == 2
    assert d["first_mutating_bash_call"] == 2
    assert d["per_file"]["nyxloom/docs/a.md"]["chars"] == 400
    assert d["per_file"]["nyxloom/docs/b.md"]["chars"] == 0


def test_pi_reader_helpers_reject_bad_shapes_without_losing_valid_records(metrics, tmp_path):
    missing = tmp_path / "missing.jsonl"
    assert metrics._pi_stream_header(missing) == {
        "shape": "unreadable", "version": None, "cwd": ""}
    assert metrics._pi_stream_prefixes(missing) == ()
    assert metrics._pi_stream_header(_write(tmp_path, "empty.jsonl", []))["shape"] == "other"
    assert metrics._pi_stream_prefixes(tmp_path / "empty.jsonl") == ()
    full_prefix = tmp_path / "full-prefix.jsonl"
    full_prefix.write_text("\n".join(
        json.dumps({"type": "turn_start", "n": i})
        for i in range(metrics.PI_LINE_PEEK)
    ) + "\n")
    assert metrics._pi_stream_prefixes(full_prefix) == ()

    header = tmp_path / "header.jsonl"
    header.write_text("\nnot-json\n[]\n{\"type\": 7}\n{bad, \"session\"}\n"
                      "{\"quoted\":\"session\"}\n"
                      + json.dumps(_session()) + "\n"
                      + json.dumps({"type": "turn_start"}) + "\n")
    info = metrics._pi_stream_header(header)
    assert info == {"shape": "run", "version": 3, "cwd": "/workspaces/vbpub"}
    assert metrics._pi_stream_prefixes(header) == ("/workspaces/vbpub/",)

    stored = _write(tmp_path, "stored-header.jsonl", [_session()])
    assert metrics._pi_stream_header(stored)["shape"] == "stored"
    no_cwd = _write(tmp_path, "no-cwd.jsonl", [
        {"type": "session", "version": 3, "id": "x"}, {"type": "turn_start"},
    ])
    assert metrics._pi_stream_prefixes(no_cwd) == ()

    assert metrics._pi_result_chars({}) is None
    assert metrics._pi_result_chars({"result": []}) is None
    assert metrics._pi_result_chars({"result": {"content": "plain"}}) == 5
    assert metrics._pi_result_chars({"result": {"content": 7}}) is None
    assert metrics._pi_result_chars({"result": {"content": [
        {"type": "text", "text": "abc"}, {"type": "image", "text": "ignored"},
    ]}}) == 3
    assert metrics._pi_result_chars({"result": {"content": [
        {"type": "text", "text": 9},
    ]}}) is None
    assert metrics._pi_result_chars({"result": {"content": [
        {"type": 7},
    ]}}) is None
    assert metrics._pi_result_chars({"result": {"content": ["bad"]}}) is None

    import io
    records = io.StringIO("not-json\n{bad, \"tool_execution_start\"}\n"
                         + json.dumps({"type": "tool_execution_start"}) + "\n"
                         + json.dumps({"type": "tool_execution_end"}) + "\n"
                         + json.dumps({"quoted": "tool_execution_start"}) + "\n")
    assert list(metrics._pi_relevant_lines(records, "tool_execution_start")) == [
        {"type": "tool_execution_start"}]
    assert metrics._pi_args_repr({"z": "last", "a": "x" * 45}) == (
        "a=" + "x" * 40 + ", z=last")


def test_pi_cli_reports_malformed_records_and_refuses_unsupported_shapes(
        metrics, monkeypatch, capsys, tmp_path):
    path = tmp_path / "malformed.jsonl"
    path.write_text("\n".join([
        json.dumps(_session()),
        "",
        "not-json",
        json.dumps("not-an-object"),
        json.dumps({"type": 7}),
        json.dumps({"type": "tool_execution_end", "result": {}}),
        json.dumps({"type": "tool_execution_start", "toolName": "read",
                    "args": {"path": "nyxloom/docs/no-id.py"}}),
        json.dumps({"type": "tool_execution_start", "toolCallId": 7,
                    "toolName": 9, "args": []}),
        json.dumps({"type": "tool_execution_start", "toolCallId": "bad-bash",
                    "toolName": "bash", "args": {"command": 3}}),
        json.dumps({"type": "tool_execution_start", "toolCallId": "g1",
                    "toolName": "grep", "args": {}}),
        json.dumps({"type": "tool_execution_end", "toolCallId": "g1",
                    "result": {"content": "grep result"}}),
        json.dumps({"type": "tool_execution_start", "toolCallId": "f1",
                    "toolName": "find", "args": {"path": "nyxloom/docs"}}),
        json.dumps({"type": "tool_execution_end", "toolCallId": "f1",
                    "result": {"content": [{"type": "text", "text": "find result"}]}}),
        json.dumps({"type": "tool_execution_start", "toolCallId": "x1",
                    "toolName": "custom", "args": {"foo": "bar"}}),
        json.dumps({"type": "tool_execution_end", "toolCallId": "orphan",
                    "result": {"content": "orphan"}}),
        json.dumps({"type": "edit", "toolCallId": "edit", "toolName": "edit",
                    "args": {"path": "nyxloom/docs/a.py"}}),
        json.dumps({"type": "tool_execution_start", "toolCallId": "later",
                    "toolName": "write", "args": {"path": "nyxloom/docs/a.py"}}),
    ]) + "\n")

    d = metrics.compute_orientation_pi(path)
    assert d["measurement_complete"] is False
    assert d["malformed_records"] > 0
    assert d["orphan_ends"] == ["orphan"]
    assert {"grep", "find", "custom"} <= set(d["tool_split"])
    assert any(event["path"].startswith("foo=") for event in d["events"])
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(path))
    assert "malformed pi records" in out
    assert "results without tool calls: 1" in out

    bad_version = _write(tmp_path, "version-2.jsonl", [
        {"type": "session", "version": 2, "id": "x", "cwd": "/workspaces/vbpub"},
        {"type": "turn_start"},
    ])
    with pytest.raises(SystemExit, match="unsupported pi run-stream schema version"):
        _run_cli(metrics, monkeypatch, capsys, "orient", str(bad_version))
    claude = _write(tmp_path, "not-pi.jsonl", [
        {"type": "assistant", "message": {"usage": {}, "content": []}},
    ])
    with pytest.raises(SystemExit, match="orient-pi requires a recognized"):
        _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(claude))


def test_one_pi_record_with_multiple_bad_fields_counts_as_one_malformed_record(
    metrics, monkeypatch, capsys, tmp_path,
):
    path = _write(tmp_path, "multi-defect-record.jsonl", [
        _session(),
        {"type": "tool_execution_start", "toolCallId": 7,
         "toolName": 9, "args": []},
    ])

    d = metrics.compute_orientation_pi(path)
    assert d["malformed_records"] == 1
    out = _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(path))
    assert "malformed pi records: 1" in out


def test_missing_handoff_file_is_a_concise_refusal(metrics, monkeypatch, capsys, tmp_path):
    stream = _write(tmp_path, "handoff-missing.jsonl", [_session()])
    missing = tmp_path / "not-present.md"

    with pytest.raises(SystemExit) as exc:
        _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream),
                 "--handoff", str(missing))
    assert "cannot read handoff file" in str(exc.value)
    assert str(missing) in str(exc.value)


def test_embedded_nul_handoff_path_is_a_concise_refusal(
    metrics, monkeypatch, capsys, tmp_path,
):
    stream = _write(tmp_path, "handoff-nul.jsonl", [_session()])

    with pytest.raises(SystemExit) as exc:
        _run_cli(metrics, monkeypatch, capsys, "orient-pi", str(stream),
                 "--handoff", "\0")
    assert "cannot read handoff file" in str(exc.value)
    assert "Traceback" not in capsys.readouterr().err


def test_claude_printer_does_not_infer_engine_from_pi_only_fields(
    metrics, capsys, tmp_path,
):
    transcript = _write(tmp_path, "claude-printer.jsonl", [
        {"type": "assistant", "message": {"usage": {}, "content": []}},
    ])
    result = metrics.compute_orientation(transcript)
    result.update(engine="claude", measurement_complete=True, records_complete=True,
                  schema_version=3, unknown_record_types={}, malformed_records=0)

    metrics._print_orientation(
        transcript.name, result, None, False,
        boundary_phrase="first Edit/Write/NotebookEdit",
        calls_noun="read-tool calls", tool_split=False,
        boundary_unit="assistant message",
    )
    assert "Pi record measurement:" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# 9. the --help text says what the code does, and is reachable as `--help`
# ---------------------------------------------------------------------------

def _run_help(module, monkeypatch, capsys, *argv) -> str:
    """Run the tool's CLI with `--help` and return its stdout, unwrapped.

    argparse exits, so the SystemExit(0) it raises is the success signal, not an
    error. Help text is WRAPPED to the terminal width, so `AUTO-DETECTS` can arrive
    split as `AUTO-\nDETECTS`; flattening whitespace and re-joining a hyphen split
    across a line break is what makes the assertions below read the text, not the
    layout."""
    monkeypatch.setattr(sys, "argv", ["jsonl-metrics.py", *argv])
    with pytest.raises(SystemExit) as exc:
        module.main()
    assert exc.value.code == 0
    out = capsys.readouterr().out
    return re.sub(r"-\s+", "-", " ".join(out.split()))


def test_help_states_auto_detection_and_the_alias(metrics, monkeypatch, capsys):
    """`sub.add_parser(..., help=...)` only feeds the parent command's LIST; the
    subcommand's own `--help` prints `description`, so a parser built with `help`
    alone documents the auto-detection to nobody who asks `orient --help`. That
    was true here until the description was added."""
    out = _run_help(metrics, monkeypatch, capsys, "orient", "--help")
    assert "AUTO-DETECTS" in out                     # the auto-detection, in orient's own help
    assert "Claude Code transcript" in out
    assert "tool split" in out                       # why the pi engine prints the extra line
    assert "orient-pi" in out                        # the escape hatch is named here

    alias = _run_help(metrics, monkeypatch, capsys, "orient-pi", "--help")
    assert "Force the pi engine" in alias
    assert "Stored pi sessions" in alias
    assert "unsupported run-stream schema versions" in alias
