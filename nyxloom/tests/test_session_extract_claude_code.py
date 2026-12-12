"""Claude Code adapter + end-to-end extract() tests, against a small
synthetic fixture built to exercise every case the adapter's own docstring
claims to handle: real operator text, harness-injected isMeta noise, an
AskUserQuestion Q&A pair, an unrelated tool call (noise), a sidechain
record (excluded), a compact_boundary, and an explicit /compact command.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nyxloom.session_extract import ExtractConfig, extract
from nyxloom.session_extract.adapters import claude_code
from nyxloom.session_extract.events import EventKind


def _rec(**kw):
    base = {"parentUuid": None, "sessionId": "s1", "isSidechain": False, "cwd": "/x", "gitBranch": "main"}
    base.update(kw)
    return base


def _write_fixture(tmp_path: Path) -> Path:
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "so how about the telegram alternative?"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{"type": "text", "text": "Let me check that."}]}),
        _rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "assistant", "content": [
                 {"type": "tool_use", "id": "tu1", "name": "Bash", "input": {"command": "ls"}},
             ]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:03Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu1", "content": "file1\nfile2"},
             ]}),
        _rec(type="user", uuid="u3", timestamp="2026-01-01T00:00:04Z", isMeta=True,
             message={"role": "user", "content": "<local-command-caveat>Caveat: ...</local-command-caveat>"}),
        _rec(type="user", uuid="u3b", timestamp="2026-01-01T00:00:04.5Z",
             interruptedMessageId="msg_01xyz",
             message={"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}),
        _rec(type="assistant", uuid="a3", timestamp="2026-01-01T00:00:05Z",
             message={"role": "assistant", "content": [
                 {"type": "tool_use", "id": "aq1", "name": "AskUserQuestion",
                  "input": {"questions": [{"question": "Which host?", "header": "Host",
                                            "options": [{"label": "A", "description": "d"}], "multiSelect": False}]}},
             ]}),
        _rec(type="user", uuid="u4", timestamp="2026-01-01T00:00:06Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "aq1",
                  "content": 'The user answered: "Which host?"="A"'},
             ]}),
        _rec(type="assistant", uuid="a4-sidechain", timestamp="2026-01-01T00:00:07Z", isSidechain=True,
             message={"role": "assistant", "content": [{"type": "text", "text": "x" * 5000}]}),
        _rec(type="assistant", uuid="a5", timestamp="2026-01-01T00:00:08Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Status update\n\nDone -- everything landed. All four parts landed, "
                 "main clean at `abc123`. " + ("filler " * 200)
             )}]}),
        _rec(type="user", uuid="u5", timestamp="2026-01-01T00:00:09Z",
             message={"role": "user", "content": "proceed"}),
        _rec(type="user", uuid="u6", timestamp="2026-01-01T00:00:10Z",
             message={"role": "user",
                      "content": "<command-name>/compact</command-name>\n<command-message>compact</command-message>"}),
        _rec(type="system", uuid="sys1", timestamp="2026-01-01T00:00:11Z", subtype="compact_boundary"),
        _rec(type="assistant", uuid="a6", timestamp="2026-01-01T00:00:12Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "Found it -- this line should surface because it postdates the "
                 "compact boundary, not because of its own length or shape."
             )}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_sniff_and_list_sessions(tmp_path):
    fp = _write_fixture(tmp_path)
    assert claude_code.sniff(fp)
    assert claude_code.list_sessions(fp) == [str(fp)]
    assert not claude_code.sniff(tmp_path / "nope.jsonl")


def test_parse_shapes(tmp_path):
    fp = _write_fixture(tmp_path)
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    kinds = [e.kind for e in events]

    # sidechain and the plain tool_use/tool_result pair are absent
    assert not any(e.marker == "a4-sidechain" for e in events)
    assert not any(e.marker == "u2" for e in events)
    # the mid-work narration IS emitted as ASSISTANT_TEXT (classifier decides checkpoint-ness later)
    assert any(e.marker == "a1" and e.kind is EventKind.ASSISTANT_TEXT for e in events)
    # isMeta framing is dropped entirely
    assert not any(e.marker == "u3" for e in events)
    # a Ctrl+C interrupt's own synthetic record is dropped entirely too --
    # not a real operator turn, and never shows up as an all-zero row
    assert not any(e.marker == "u3b" for e in events)
    # AskUserQuestion answer becomes one QA_PAIR: question, its options as a
    # bullet list, then the operator's actual answer -- not the harness's
    # own flattened '"Q"="A"' string verbatim (operator-reported, 2026-09-10)
    qa = next(e for e in events if e.marker == "u4")
    assert qa.kind is EventKind.QA_PAIR
    assert qa.text == "INTERVIEW: Which host?\nHeader: Host\n- A: d\n\nOPERATOR: A"
    prompt = next(e for e in events if e.marker == "a3")
    assert prompt.kind is EventKind.QA_PAIR
    assert prompt.text == "INTERVIEW: Which host?\nHeader: Host\n- A: d"
    # /compact is promoted to a lifecycle marker, not plain operator text
    compact_ev = next(e for e in events if e.marker == "u6")
    assert compact_ev.kind is EventKind.LIFECYCLE_MARKER
    # the system compact_boundary is also a lifecycle marker
    assert any(e.marker == "sys1" and e.kind is EventKind.LIFECYCLE_MARKER for e in events)
    # parse() itself does not truncate at a lifecycle marker -- that's
    # select()'s job (see test_end_to_end_extract_stops_at_lifecycle_boundary)
    assert any(e.marker == "a6" for e in events)
    # order is preserved (source order == chronological here)
    assert [e.seq for e in events] == sorted(e.seq for e in events)


def test_readback_preserves_source_text_when_search_projection_is_narrower(monkeypatch):
    monkeypatch.setattr(claude_code, "project_record", lambda *args, **kwargs: ())
    events = claude_code.parse_record(
        _rec(type="user", uuid="u-source", message={
            "role": "user",
            "content": "<system-reminder>not evidence</system-reminder>\nvalid source prose",
        }),
        0, "line0", ExtractConfig(), claude_code.StreamState(),
    )

    assert len(events) == 1
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert events[0].text == "valid source prose"


def test_since_marker_slices_forward(tmp_path):
    fp = _write_fixture(tmp_path)
    cfg = ExtractConfig(since_marker="u4")
    events = claude_code.parse(fp, str(fp), cfg)
    assert not any(e.marker in ("u1", "a1", "u4") for e in events)
    assert any(e.marker == "a5" for e in events)


@pytest.mark.parametrize("flag", ["isMeta", "isVisibleInTranscriptOnly"])
def test_assistant_text_with_each_transcript_visibility_flag_is_ignored(tmp_path, flag):
    path = tmp_path / "flagged.jsonl"
    path.write_text(
        json.dumps({
            "type": "user",
            "uuid": "flagged",
            "timestamp": "2026-01-01T00:00:00Z",
            flag: True,
            "message": {
                "role": "user",
                "content": "framing only",
            },
        }) + "\n",
        encoding="utf-8",
    )
    assert claude_code.parse(path, str(path), ExtractConfig()) == []


def test_since_marker_unknown_raises(tmp_path):
    fp = _write_fixture(tmp_path)
    with pytest.raises(ValueError):
        claude_code.parse(fp, str(fp), ExtractConfig(since_marker="does-not-exist"))


def test_until_marker_slices_backward_inclusive(tmp_path):
    fp = _write_fixture(tmp_path)
    cfg = ExtractConfig(until_marker="a1")
    events = claude_code.parse(fp, str(fp), cfg)
    assert any(e.marker == "a1" for e in events)
    assert not any(e.marker == "a5" for e in events)


def test_since_and_until_together_bound_a_span(tmp_path):
    fp = _write_fixture(tmp_path)
    cfg = ExtractConfig(since_marker="u4", until_marker="a5")
    events = claude_code.parse(fp, str(fp), cfg)
    markers = {e.marker for e in events}
    assert "a5" in markers
    assert not markers & {"u1", "a1", "u4"}
    assert "u5" not in markers  # after the until marker


def test_until_marker_unknown_raises(tmp_path):
    fp = _write_fixture(tmp_path)
    with pytest.raises(ValueError):
        claude_code.parse(fp, str(fp), ExtractConfig(until_marker="does-not-exist"))


def test_default_extract_crosses_compaction_and_zero_limit_stops_at_it(tmp_path):
    fp = _write_fixture(tmp_path)
    result = extract(fp)
    assert result.format == "claude-code"
    text = result.render()
    assert "postdates the compact boundary" in text
    # The boundary's own marker text is now a terse trigger/token hint
    # (2026-09-11, operator direction), not the old bare "[compact
    # boundary]" label -- this fixture's compact_boundary record has no
    # compactMetadata at all, so trigger falls back to "unknown".
    assert "[compaction: unknown happened]" in text
    assert "telegram alternative" in text
    assert "Which host?" in text
    bounded = extract(fp, ExtractConfig(max_compactions=0))
    bounded_text = bounded.render()
    assert "postdates the compact boundary" in bounded_text
    assert "telegram alternative" not in bounded_text
    # last_marker reflects the true end of the FULL parse, not just what survived selection
    assert result.last_marker == "a6"


def test_json_output_marks_checkpoint(tmp_path):
    # A dedicated, boundary-free fixture: the shared _write_fixture's
    # compact_boundary sits right before its checkpoint, which would always
    # exclude it (see test_end_to_end_extract_stops_at_lifecycle_boundary) --
    # this isolates "does a real checkpoint surface in --json output" from
    # that separate boundary behavior.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "status?"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Status update\n\nDone -- everything landed. All four parts landed, "
                 "main clean at `abc123`."
             )}]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": "proceed"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    cfg = ExtractConfig(output_format="json")
    result = extract(fp, cfg)
    payload = json.loads(result.render())
    checkpoint_events = [e for e in payload["events"] if e["checkpoint"]]
    assert any("Status update" in e["text"] for e in checkpoint_events)


def test_sniff_skips_malformed_json_lines_and_directories(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_text("not json at all\n" + json.dumps(_rec(type="user", uuid="u1")) + "\n", encoding="utf-8")
    assert claude_code.sniff(fp)

    a_dir = tmp_path / "adir.jsonl"
    a_dir.mkdir()
    assert not claude_code.sniff(a_dir)  # open() raises IsADirectoryError (an OSError) -> False


def test_sniff_accepts_non_jsonl_suffix_when_content_matches(tmp_path):
    # 2026-09-11 fix: a Claude Code Agent-tool subagent's own transcript is
    # reachable via the Agent tool's `output_file` result, a symlink ending
    # in `.output` -- genuinely this exact format, just not `.jsonl`-named.
    # sniff() must not reject it on extension alone.
    fp = tmp_path / "agent-abc123.output"
    fp.write_text(json.dumps(_rec(type="user", uuid="u1")) + "\n")
    assert claude_code.sniff(fp)


def test_sniff_rejects_content_that_doesnt_match_the_schema(tmp_path):
    # The content check (sessionId + parentUuid), not the suffix, is the
    # real discriminator -- confirm it still actually rejects a mismatch,
    # `.jsonl` suffix or not.
    fp = tmp_path / "session.jsonl"
    fp.write_text(json.dumps({"foo": "bar"}) + "\n", encoding="utf-8")
    assert not claude_code.sniff(fp)


def test_sniff_skips_blank_lines(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n   \n" + json.dumps(_rec(type="user", uuid="u1")) + "\n", encoding="utf-8")
    assert claude_code.sniff(fp)


def test_list_agents_keeps_malformed_metadata_and_does_not_infer_parent_from_depth(tmp_path):
    root = tmp_path / "root.jsonl"
    root.write_text("{}\n", encoding="utf-8")
    subagents = tmp_path / "root" / "subagents"
    subagents.mkdir(parents=True)

    (subagents / "agent-bad.meta.json").write_text("not json", encoding="utf-8")
    (subagents / "agent-bad.jsonl").write_text("{}\n", encoding="utf-8")
    (subagents / "agent-orphan.meta.json").write_text(json.dumps({
        "description": "orphan",
        "toolUseId": "not-dispatched",
        "spawnDepth": 1,
    }), encoding="utf-8")
    (subagents / "agent-orphan.jsonl").write_text("{}\n", encoding="utf-8")

    nodes = claude_code.list_agents(root)

    bad = next(node for node in nodes if node.id.endswith("agent-bad.jsonl"))
    orphan = next(node for node in nodes if node.id.endswith("agent-orphan.jsonl"))
    assert bad.label == "(sub-agent)"
    assert bad.parent_id is None
    assert orphan.parent_id is None
    assert "orphan (spawnDepth 1)" == orphan.label


def test_list_agents_includes_transcript_without_meta_as_unresolved(tmp_path):
    root = tmp_path / "root.jsonl"
    root.write_text("{}\n", encoding="utf-8")
    child = tmp_path / "root" / "subagents" / "agent-no-meta.jsonl"
    child.parent.mkdir(parents=True)
    child.write_text("{}\n", encoding="utf-8")

    nodes = claude_code.list_agents(root)

    no_meta = next(node for node in nodes if node.id == str(child))
    assert no_meta.parent_id is None


def test_sniff_gives_up_past_the_scan_window(tmp_path):
    # A real match beyond _SNIFF_SCAN_LINES (50) must NOT be found -- the
    # scan-forward-a-bit design is deliberately bounded, not unlimited.
    housekeeping = [json.dumps({"type": "mode", "value": "plan"}) for _ in range(60)]
    real = json.dumps(_rec(type="user", uuid="u1"))
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(housekeeping + [real]) + "\n", encoding="utf-8")
    assert not claude_code.sniff(fp)


def test_load_records_skips_malformed_json_lines(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_text(
        "garbage, not json\n"
        + json.dumps(_rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
                           message={"role": "user", "content": "hello"}))
        + "\n",
        encoding="utf-8",
    )
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert [e.marker for e in events] == ["u1"]


def test_load_records_skips_blank_lines(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_text(
        "\n   \n"
        + json.dumps(_rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
                           message={"role": "user", "content": "hello"}))
        + "\n",
        encoding="utf-8",
    )
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert [e.marker for e in events] == ["u1"]


def test_user_content_neither_list_nor_string_is_dropped(tmp_path):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": None}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events == []


def test_operator_text_that_is_only_harness_tags_is_dropped(tmp_path):
    # After stripping harness wrapper tags, nothing real is left -- must not
    # surface as an empty-string OPERATOR_TEXT event.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "<local-command-caveat>Caveat: ...</local-command-caveat>"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events == []


def test_thinking_block_included_only_when_configured(tmp_path):
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [
                 "not-a-dict-block",
                 {"type": "thinking", "thinking": "reasoning about the bug"},
             ]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    default_events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert not any(e.kind is EventKind.THINKING for e in default_events)

    with_thinking = claude_code.parse(fp, str(fp), ExtractConfig(include_thinking=True))
    thinking_ev = next(e for e in with_thinking if e.kind is EventKind.THINKING)
    assert thinking_ev.text == "reasoning about the bug"


def test_wholly_sidechain_file_is_auto_detected_as_its_own_primary_thread(tmp_path):
    # 2026-09-11: a dispatched Agent-tool subagent's OWN transcript file
    # carries isSidechain=true on every record (real, operator-verified
    # against live subagent transcripts). No flag is needed for this --
    # parse() auto-detects that the file has no non-sidechain "primary"
    # record at all and treats the sidechain content as primary instead of
    # silently dropping the entire file to zero events.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z", isSidechain=True,
             message={"role": "user", "content": "dispatch prompt"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z", isSidechain=True,
             message={"role": "assistant", "content": [{"type": "text", "text": (
                 "## Status\n\nDone -- everything landed, main clean at `abc123`."
             )}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert any("dispatch prompt" in e.text for e in events if e.kind is EventKind.OPERATOR_TEXT)
    assert any("Status" in e.text for e in events if e.kind is EventKind.ASSISTANT_TEXT)


def test_sidechain_records_still_dropped_as_noise_alongside_a_primary_thread(tmp_path):
    # The original (still-correct) case this filter exists for: a genuine
    # primary thread present in the same file, with a sidechain branch
    # (e.g. parallel tool-call fan-out) interleaved -- the sidechain
    # content is dropped, the primary thread is kept.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "real operator prompt"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z", isSidechain=True,
             message={"role": "assistant", "content": [{"type": "text", "text": "fan-out noise"}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert any("real operator prompt" in e.text for e in events if e.kind is EventKind.OPERATOR_TEXT)
    assert not any("fan-out noise" in e.text for e in events)


def test_sidechain_askuserquestion_reply_keeps_its_question_metadata(tmp_path):
    records = [
        _rec(type="assistant", uuid="side-a1", isSidechain=True,
             timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [{
                 "type": "tool_use", "id": "side-qa", "name": "AskUserQuestion",
                 "input": {"questions": [{
                     "question": "Which sidechain label?",
                     "options": [{"label": "Yes"}, {"label": "No"}],
                 }]},
             }]}),
        _rec(type="user", uuid="side-u1", isSidechain=True,
             timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": [{
                 "type": "tool_result", "tool_use_id": "side-qa",
                 "content": 'The user answered: "Which sidechain label?"="Yes"',
             }]}),
    ]
    fp = tmp_path / "agent-sidechain.jsonl"
    fp.write_text("\n".join(json.dumps(record) for record in records) + "\n",
                  encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    qa = next(event for event in events if event.marker == "side-u1")
    assert qa.kind is EventKind.QA_PAIR
    assert qa.text == (
        "INTERVIEW: Which sidechain label?\n- Yes\n- No\n\nOPERATOR: Yes"
    )


def test_is_compact_summary_flag_is_a_lifecycle_marker(tmp_path):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z", isCompactSummary=True,
             message={"role": "user", "content": "whatever the summary body is"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.LIFECYCLE_MARKER
    assert events[0].text == "[compact summary]"


def test_assistant_compact_summary_uses_the_same_lifecycle_projection(tmp_path):
    record = _rec(
        type="assistant", uuid="a-summary", timestamp="2026-01-01T00:00:00Z",
        isCompactSummary=True,
        message={"role": "assistant", "content": "retained context summary"},
    )
    fp = tmp_path / "session.jsonl"
    fp.write_text(json.dumps(record) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())

    assert len(events) == 1
    assert events[0].kind is EventKind.LIFECYCLE_MARKER
    assert events[0].text == "[compact summary]"


def test_user_list_content_with_only_text_blocks_becomes_operator_text(tmp_path):
    # A real operator turn can arrive as a list containing a lone "text"
    # block instead of a plain string -- both shapes mean the same thing.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": [
                 "not-a-dict-block",
                 {"type": "text", "text": "please continue"},
             ]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert events[0].text == "please continue"


def test_user_list_content_with_no_text_and_no_tool_result_is_dropped(tmp_path):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": [{"type": "image", "source": {}}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events == []


def test_askuserquestion_answer_with_non_string_content_is_json_dumped(tmp_path):
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [
                 {"type": "tool_use", "id": "aq1", "name": "AskUserQuestion",
                  "input": {"questions": [{"question": "Which?", "header": "H",
                                            "options": [{"label": "A", "description": "d"}],
                                            "multiSelect": False}]}},
             ]}),
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "aq1", "content": {"answer": "A"}},
             ]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    qa = next(e for e in events if e.kind is EventKind.QA_PAIR and e.marker == "u1")
    assert json.loads(qa.text) == {"answer": "A"}


# Adversarial-review regression tests, one per finding.


def test_custom_command_args_survive_as_operator_text(tmp_path):
    # Review finding: <command-args> was stripped along with its content --
    # a custom command's typed argument text (real operator intent, not
    # harness noise) was silently dropped entirely, with zero trace.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 "<command-name>my-custom-cmd</command-name>\n"
                 "<command-message>my-custom-cmd</command-message>\n"
                 "<command-args>please review the auth module for security holes</command-args>"
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert "please review the auth module for security holes" in events[0].text


def test_compact_dispatch_is_hinted_by_default_not_repeated_verbatim(tmp_path):
    # 2026-09-11, operator direction: an operator-issued /compact <prompt>
    # dispatch is hint-only by default -- the guidance text ("focus on X,
    # drop Y") is genuinely redundant here (it almost always just re-quotes
    # a compaction prompt the model already produced as ordinary,
    # kept-in-full ASSISTANT_TEXT moments earlier, and extract's own
    # concatenated prose already IS the context that would otherwise be
    # repeated). This SUPERSEDES an earlier regression test with the
    # opposite assertion (this same fixture, pre-2026-09-11 default) --
    # that older bug was TOTAL silent loss with zero trace at all; this is
    # a deliberate, explicit hint, not a regression of that bug, and
    # --show-compaction-content (below) is the escape hatch that recovers
    # the exact old behavior when the verbatim text is genuinely needed.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 "<command-name>compact</command-name>\n"
                 "<command-args>focus on the auth bug, drop the docs tangent</command-args>"
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events[0].kind is EventKind.LIFECYCLE_MARKER
    assert events[0].text == "[compaction: steered dispatched]"
    assert "focus on the auth bug" not in events[0].text


def test_show_compaction_content_restores_the_verbatim_compact_argument(tmp_path):
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 "<command-name>compact</command-name>\n"
                 "<command-args>focus on the auth bug, drop the docs tangent</command-args>"
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig(hide_compaction_content=False))
    assert events[0].kind is EventKind.LIFECYCLE_MARKER
    assert "focus on the auth bug" in events[0].text


def test_compact_boundary_label_reflects_trigger_and_token_counts(tmp_path):
    records = [
        _rec(type="system", uuid="sys1", subtype="compact_boundary", timestamp="2026-01-01T00:00:00Z",
             compactMetadata={"trigger": "manual", "preTokens": 305120, "postTokens": 14154,
                               "durationMs": 143814}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.LIFECYCLE_MARKER
    assert events[0].text == "[compaction: steered happened, 305,120→14,154 tok, 143.8s]"


def test_compact_boundary_label_for_an_auto_trigger(tmp_path):
    records = [
        _rec(type="system", uuid="sys1", subtype="compact_boundary", timestamp="2026-01-01T00:00:00Z",
             compactMetadata={"trigger": "auto", "preTokens": 471179, "postTokens": 17919,
                               "durationMs": 182708}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events[0].text == "[compaction: automatic happened, 471,179→17,919 tok, 182.7s]"


def test_command_name_tag_merely_mentioned_in_prose_is_not_a_real_command(tmp_path):
    # Review finding: an unanchored search matched <command-name> ANYWHERE
    # in the text, so prose merely discussing this tool's own tag format
    # was misclassified as a real /compact invocation and hard-stopped the
    # backward walk.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 "Please note the format looks like <command-name>compact</command-name> "
                 "in the logs, can you handle that case?"
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert "in the logs, can you handle that case?" in events[0].text


def test_task_notification_embedded_mid_message_is_stripped_not_the_whole_message(tmp_path):
    # Review finding: the old check only looked at the START of the text,
    # so a notification appearing anywhere else survived verbatim as
    # OPERATOR_TEXT -- a provenance-smuggling risk (controller-injected
    # content rendered as trustworthy operator intent). The fix strips the
    # notification block wherever it appears, preserving real surrounding
    # operator text rather than either keeping the raw block or discarding
    # genuine commentary along with it.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 "By the way, <task-notification><task-id>x</task-id>"
                 "<result>should not survive</result></task-notification> "
                 "please keep going"
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert "should not survive" not in events[0].text
    assert "By the way" in events[0].text and "please keep going" in events[0].text


def test_is_harness_tag_only_true_for_a_bare_task_notification():
    # The exact condition parse() itself uses (`if not cleaned: continue`)
    # to drop such a record without ever emitting a NormalizedEvent --
    # exposed publicly for extract-debug's own reason-labeling
    # (debug_diff.py), verified against a real dstdns session where this
    # is precisely why a lossless-only block had no adapter-side
    # counterpart at all.
    assert claude_code.is_harness_tag_only(
        "<task-notification><task-id>x</task-id><summary>bg event</summary></task-notification>"
    )


def test_is_harness_tag_only_false_when_real_text_surrounds_the_tag():
    assert not claude_code.is_harness_tag_only(
        "By the way, <task-notification><result>x</result></task-notification> please keep going"
    )


def test_is_harness_tag_only_false_for_ordinary_prose():
    assert not claude_code.is_harness_tag_only("Just ordinary assistant prose, nothing tagged.")


def test_real_text_alongside_an_unrelated_tool_result_is_not_dropped(tmp_path):
    # Review finding: a user record mixing a real text block with an
    # unrelated tool_result block (not an AskUserQuestion answer) in the
    # same content list dropped the real text entirely.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu1", "content": "irrelevant"},
                 {"type": "text", "text": "actually stop, use a different approach instead"},
             ]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].kind is EventKind.OPERATOR_TEXT
    assert "actually stop" in events[0].text


def test_since_marker_resolves_a_uuid_less_record_via_the_same_fallback(tmp_path):
    # Review finding: a record without a uuid gets a synthetic f"line{seq}"
    # marker at generation time, but resolution compared only against the
    # raw uuid field, never replicating that fallback -- an extraction
    # ending on a marker-less record produced a last_marker that could
    # never be fed back in as --since.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "first"}),
        _rec(type="system", subtype="compact_boundary", timestamp="2026-01-01T00:00:01Z"),  # no uuid
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": "after the boundary"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    full = claude_code.parse(fp, str(fp), ExtractConfig())
    boundary = next(e for e in full if e.kind is EventKind.LIFECYCLE_MARKER)
    assert boundary.marker == "line1"

    resumed = claude_code.parse(fp, str(fp), ExtractConfig(since_marker="line1"))
    assert [e.text for e in resumed] == ["after the boundary"]


def test_chained_since_on_uuid_less_records_never_reindexes_from_zero(tmp_path):
    # Adversarial-review finding: marker resolution (before slicing) and
    # marker emission (after slicing) each independently re-enumerated
    # `records`, so a marker minted from an already-sliced parse used a
    # DIFFERENT fallback index space than a fresh, unsliced parse would
    # resolve it against. A second --since hop, chained off a first hop's
    # own output marker, would then resolve to the wrong record and
    # silently re-emit content already flushed to a prior snapshot -- the
    # exact "tears the cache" failure this tool's whole design forbids.
    # None of these four records carry a uuid, forcing every marker through
    # the f"line{i}" fallback.
    records = [
        _rec(type="user", timestamp="2026-01-01T00:00:00Z", message={"role": "user", "content": "msg0"}),
        _rec(type="user", timestamp="2026-01-01T00:00:01Z", message={"role": "user", "content": "msg1"}),
        _rec(type="user", timestamp="2026-01-01T00:00:02Z", message={"role": "user", "content": "msg2"}),
        _rec(type="user", timestamp="2026-01-01T00:00:03Z", message={"role": "user", "content": "msg3"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    hop1 = claude_code.parse(fp, str(fp), ExtractConfig())
    assert [e.marker for e in hop1] == ["line0", "line1", "line2", "line3"]

    # First hop: resume after msg1 -- the two survivors must keep their
    # TRUE absolute-position markers (line2/line3), not re-based-from-zero
    # ones (line0/line1), or this hop's own output would already collide
    # with markers used as --since input.
    hop2 = claude_code.parse(fp, str(fp), ExtractConfig(since_marker="line1"))
    assert [(e.text, e.marker) for e in hop2] == [("msg2", "line2"), ("msg3", "line3")]

    # Second hop, chained off hop2's own last marker: everything was
    # already emitted, so nothing should come back. Under the bug this
    # resolved "line3" against the wrong record and re-emitted msg3 (or
    # worse) a second time.
    hop3 = claude_code.parse(fp, str(fp), ExtractConfig(since_marker=hop2[-1].marker))
    assert hop3 == []


def test_since_preserves_qa_pair_state_from_the_unsliced_prefix(tmp_path):
    records = [
        _rec(type="assistant", uuid="question", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [{
                 "type": "tool_use", "id": "aq1", "name": "AskUserQuestion",
                 "input": {"questions": [{"question": "Deploy where?", "options": [
                     {"label": "staging"}, {"label": "production"},
                 ]}]},
             }]}),
        _rec(type="user", uuid="cut", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": "continue"}),
        _rec(type="user", uuid="answer", timestamp="2026-01-01T00:00:02Z",
             message={"role": "user", "content": [{
                 "type": "tool_result", "tool_use_id": "aq1",
                 "content": '"Deploy where?"="staging"',
             }]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig(since_marker="cut"))

    assert len(events) == 1
    assert events[0].kind is EventKind.QA_PAIR
    assert "INTERVIEW: Deploy where?" in events[0].text
    assert "OPERATOR: staging" in events[0].text


def test_since_preserves_primary_thread_detection_from_the_unsliced_prefix(tmp_path):
    records = [
        _rec(type="user", uuid="primary-before", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "primary"}),
        _rec(type="user", uuid="cut", timestamp="2026-01-01T00:00:01Z",
             message={"role": "user", "content": "anchor"}),
        _rec(type="assistant", uuid="side-after", timestamp="2026-01-01T00:00:02Z",
             isSidechain=True,
             message={"role": "assistant", "content": [{"type": "text", "text": "sidechain leak"}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig(since_marker="cut"))

    assert events == []


def test_task_notification_with_attributes_and_body_is_fully_stripped(tmp_path):
    # Adversarial-review finding: the harness-tag regex only fully
    # consumed a tag's body when its opening tag had zero attributes; an
    # attributed opening tag (e.g. a real id="...") matched only the
    # opening-tag fallback branch, leaking the body and the stray closing
    # tag into what became OPERATOR_TEXT.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": (
                 '<task-notification id="55">should not survive</task-notification> keep this'
             )}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert len(events) == 1
    assert events[0].text == "keep this"


def test_task_notification_is_dropped_as_noise(tmp_path):
    # Found by comparing this tool's output against the operator's own
    # hand-curated excerpt of a real session: a background-agent completion
    # push arrives as a genuine "user"-type, plain-string-content record
    # (same shape as real operator text -- no isMeta flag) but is
    # controller-injected tool output, not something the operator said, and
    # the operator's own curation never kept these raw blocks.
    notification_text = (
        "<task-notification>\n<task-id>abc123</task-id>\n<status>completed</status>\n"
        "<summary>Agent finished</summary>\n<result>some long nested review report "
        + ("filler " * 100) + "</result>\n</task-notification>"
    )
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": notification_text}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{"type": "text", "text": "Real bug confirmed, fixing it."}]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert not any(e.marker == "u1" for e in events)
    assert any(e.marker == "a1" for e in events)


def test_api_error_message_is_tagged_not_mistaken_for_model_prose(tmp_path):
    # A real 429/overloaded_error arrives as an ordinary "assistant" record
    # (model="<synthetic>") -- shape verified against a real rate-limit hit.
    # Operator question: "how are encountered errors like 429 or so
    # handled in the logs and subsequently by us?" -- answer, before this
    # fix: not at all, it rendered as indistinguishable model prose and (at
    # this length) was likely dropped entirely by select()'s length filter.
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "model": "<synthetic>", "content": [
                 {"type": "text", "text": "You've hit your session limit · resets 12:20am (UTC)"},
             ]}),
    ]
    records[0]["error"] = "rate_limit"
    records[0]["isApiErrorMessage"] = True
    records[0]["apiErrorStatus"] = 429
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    ev = next(e for e in events if e.marker == "a1")
    assert ev.kind is EventKind.ASSISTANT_TEXT
    assert ev.text == "[API ERROR: rate_limit, HTTP 429] You've hit your session limit · resets 12:20am (UTC)"


def test_api_error_message_skips_a_non_dict_content_entry_without_crashing(tmp_path):
    # The text-block comprehension's guard is `isinstance(b, dict) and
    # b.get("type") == "text"` -- with a non-dict entry mixed into content,
    # `and` short-circuits before ever calling .get() on it (skips it
    # cleanly); a broken `or` guard would instead evaluate b.get("type")
    # on the non-dict entry and raise AttributeError. A stray non-text
    # block (no "text" key) alongside it must also be skipped, not KeyError.
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "model": "<synthetic>", "content": [
                 "not-a-dict",
                 {"type": "other"},
                 {"type": "text", "text": "rate limited"},
             ]}),
    ]
    records[0]["isApiErrorMessage"] = True
    records[0]["error"] = "rate_limit"
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    ev = next(e for e in events if e.marker == "a1")
    assert ev.text == "[API ERROR: rate_limit] rate limited"


def test_api_error_message_with_no_text_content_still_gets_a_tagged_event(tmp_path):
    records = [
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "model": "<synthetic>", "content": []}),
    ]
    records[0]["isApiErrorMessage"] = True
    records[0]["error"] = "overloaded_error"
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    ev = next(e for e in events if e.marker == "a1")
    assert ev.text == "[API ERROR: overloaded_error]"


# ---------------------------------------------------------------------------
# _format_qa_pairs / _split_qa_pairs (operator-reported, 2026-09-10): the
# raw AskUserQuestion tool_result is the harness's own flattened
# '"Q1"="A1", "Q2"="A2", ...' string, unreadable for a batch of more than
# one question. Reformatted per question as: question text, its options as
# a bullet list, a blank line, `OPERATOR: <answer>` -- blank line between
# question blocks in a batch. Real-data note: the harness's own trailing
# boilerplate sentence after the LAST answer has been observed in at least
# two different exact wordings ("Read the answers carefully..." vs "You can
# now continue with these answers in mind.") -- these tests cover both,
# which is why the split anchors on the answer's own quote pairing rather
# than either exact phrase.
# ---------------------------------------------------------------------------

def _q(question, *labels):
    return {"question": question, "multiSelect": False,
            "options": [{"label": lbl, "description": ""} for lbl in labels]}


def test_format_qa_pairs_single_question_read_carefully_boilerplate():
    text = ('The user answered: "Pick one?"="B". Read the answers carefully -- they may '
            "request clarification, changes, or that you not proceed -- and follow what "
            "they actually say.")
    out = claude_code._format_qa_pairs(text, [_q("Pick one?", "A", "B", "C")])
    assert out == "INTERVIEW: Pick one?\n- A\n- B\n- C\n\nOPERATOR: B"


def test_format_qa_pairs_single_question_continue_boilerplate():
    text = 'Your questions have been answered: "Pick one?"="B". You can now continue with these answers in mind.'
    out = claude_code._format_qa_pairs(text, [_q("Pick one?", "A", "B", "C")])
    assert out == "INTERVIEW: Pick one?\n- A\n- B\n- C\n\nOPERATOR: B"


def test_format_qa_pairs_multi_question_batch_gets_one_block_each():
    text = ('The user answered: "First?"="yes", "Second?"="custom free text here". '
            "Read the answers carefully -- they may request clarification, changes, or "
            "that you not proceed -- and follow what they actually say.")
    out = claude_code._format_qa_pairs(text, [_q("First?", "yes", "no"), _q("Second?", "x", "y")])
    assert out == (
        "INTERVIEW: First?\n- yes\n- no\n\nOPERATOR: yes"
        "\n\n"
        "INTERVIEW: Second?\n- x\n- y\n\nOPERATOR: custom free text here"
    )


def test_format_qa_pairs_rejected_question_envelope_labels_free_text_and_missing_answer():
    text = (
        "The user doesn't want to proceed with this tool use. The tool use was rejected.\n"
        "The user wants to clarify these questions.\n\n"
        "Questions asked:\n"
        '- "Which prompt label should be used?"\n'
        "  Answer: Something else\n"
        '- "Should an unanswered row be explicit?"\n'
        "  (No answer provided)"
    )
    out = claude_code._format_qa_pairs(
        text,
        [
            _q("Which prompt label should be used?", "Labeled prose", "Plain prose"),
            _q("Should an unanswered row be explicit?", "Yes", "No"),
        ],
    )
    assert out == (
        "INTERVIEW: Which prompt label should be used?\n"
        "- Labeled prose\n- Plain prose\n\nOPERATOR: Something else\n\n"
        "INTERVIEW: Should an unanswered row be explicit?\n"
        "- Yes\n- No\n\nOPERATOR: (No answer provided)"
    )


def test_askuserquestion_prose_preserves_header_option_descriptions_and_multiselect():
    question = {
        "question": "Which prompt label should be used?",
        "header": "Prompt",
        "multiSelect": True,
        "options": [
            {"label": "Labeled prose", "description": "Mark the displayed question."},
            {"label": "Plain prose", "description": "Plain prose"},
        ],
    }
    expected = (
        "INTERVIEW: Which prompt label should be used?\n"
        "Header: Prompt\n"
        "- Labeled prose: Mark the displayed question.\n"
        "- Plain prose\n"
        "Multiple selections are allowed."
    )
    assert claude_code._format_askuserquestion_prompt(question) == expected
    assert claude_code._format_qa_pairs(
        'The user answered: "Which prompt label should be used?"="Labeled prose".',
        [question],
    ) == expected + "\n\nOPERATOR: Labeled prose"


def test_askuserquestion_prompt_omits_empty_header_and_non_string_labels():
    question = {
        "question": "Which option?",
        "header": "",
        "options": [
            {"label": 7},
            {"label": ""},
            {"label": "Keep this label"},
        ],
    }
    assert claude_code._format_askuserquestion_prompt(question) == (
        "INTERVIEW: Which option?\n- Keep this label"
    )


@pytest.mark.parametrize("question", [None, "not a question object", {}, {"question": ""}, {"question": 7}])
def test_askuserquestion_prompt_formatter_omits_malformed_questions(question):
    assert claude_code._format_askuserquestion_prompt(question) is None


def test_malformed_askuserquestion_tool_inputs_do_not_emit_empty_prompts(tmp_path):
    records = [
        _rec(type="assistant", uuid="bad-string", timestamp="2026-01-01T00:00:00Z",
             message={"role": "assistant", "content": [{
                 "type": "tool_use", "id": "bad-string", "name": "AskUserQuestion",
                 "input": {"questions": "not a list"},
             }]}),
        _rec(type="assistant", uuid="bad-question", timestamp="2026-01-01T00:00:01Z",
             message={"role": "assistant", "content": [{
                 "type": "tool_use", "id": "bad-question", "name": "AskUserQuestion",
                 "input": {"questions": [{"question": ""}]},
             }]}),
        _rec(type="assistant", uuid="bad-input-type", timestamp="2026-01-01T00:00:02Z",
             message={"role": "assistant", "content": [{
                 "type": "tool_use", "id": "bad-input-type", "name": "AskUserQuestion",
                 "input": ["questions are not an object"],
             }]}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert events == []


def test_format_qa_pairs_rejected_envelope_with_unknown_question_falls_back():
    text = 'Questions asked:\n- "Changed prompt?"\n  Answer: yes'
    assert claude_code._format_qa_pairs(text, [_q("Original prompt?", "yes")]) == text


def test_format_qa_pairs_rejected_envelope_with_extra_question_falls_back():
    text = (
        'Questions asked:\n- "Known prompt?"\n  Answer: yes\n'
        '- "Unexpected prompt?"\n  Answer: keep this too'
    )
    assert claude_code._format_qa_pairs(text, [_q("Known prompt?", "yes")]) == text


def test_format_qa_pairs_rejected_envelope_matches_json_escaped_unicode_question():
    question = "Which caf\u00e9 should we use?"
    text = 'Questions asked:\n- "Which caf\\u00e9 should we use?"\n  Answer: North'
    assert claude_code._format_qa_pairs(text, [_q(question, "North", "South")]) == (
        "INTERVIEW: Which caf\u00e9 should we use?\n- North\n- South\n\nOPERATOR: North"
    )


def test_format_qa_pairs_rejected_envelope_with_unrecognized_bullet_falls_back():
    text = 'Questions asked:\n- "Known prompt?"\n  Answer: yes\n- unexpected extra row'
    assert claude_code._format_qa_pairs(text, [_q("Known prompt?", "yes")]) == text


def test_format_qa_pairs_rejected_envelope_preserves_multiline_free_text_answers():
    text = (
        'Questions asked:\n- "First?"\n  Answer: First paragraph.\n'
        "Second line.\n\nThird paragraph.\n"
        '- "Second?"\n  Answer: Final answer.\nLast line.'
    )
    assert claude_code._format_qa_pairs(
        text, [_q("First?", "yes"), _q("Second?", "no")],
    ) == (
        "INTERVIEW: First?\n- yes\n\n"
        "OPERATOR: First paragraph.\nSecond line.\n\nThird paragraph.\n\n"
        "INTERVIEW: Second?\n- no\n\n"
        "OPERATOR: Final answer.\nLast line."
    )


def test_format_qa_pairs_rejected_envelope_falls_back_on_ambiguous_answer_bullet():
    text = 'Questions asked:\n- "Pick?"\n  Answer: First line\n- a user bullet'
    assert claude_code._format_qa_pairs(text, [_q("Pick?", "yes")]) == text


def test_format_qa_pairs_rejected_envelope_falls_back_on_extra_answer_row():
    text = (
        'Questions asked:\n- "Pick?"\n  Answer: yes\n'
        "  Answer: unexpected extra row"
    )
    assert claude_code._format_qa_pairs(text, [_q("Pick?", "yes")]) == text


@pytest.mark.parametrize(
    ("text", "questions"),
    [
        ("Questions asked:\nNo question row", [_q("Pick?", "A")]),
        ('Questions asked:\n- "Pick?"', [_q("Pick?", "A")]),
        ('Questions asked:\n- "Pick?"\n  Unlabeled answer', [_q("Pick?", "A")]),
        ('Questions asked:\n- "Pick?"\n  Answer:', [_q("Pick?", "A")]),
        ('Questions asked:\n- "Pick?"\n  Answer: yes', [None]),
        ('Questions asked:\n- "Pick?"\n  Answer: yes', [{"question": ""}]),
        ('Questions asked:\n- "Pick?\n  Answer: yes', [_q("Pick?", "A")]),
        ('Questions asked:\n- ""\n  Answer: yes', [{"question": ""}]),
        (
            'Questions asked:\nAnswer: orphan\n- "Pick?"\n  Answer: yes',
            [_q("Pick?", "A")],
        ),
        (
            'Questions asked:\n(No answer provided)\n- "Pick?"\n  Answer: yes',
            [_q("Pick?", "A")],
        ),
    ],
)
def test_malformed_rejected_question_envelopes_preserve_raw_text(text, questions):
    assert claude_code._format_qa_pairs(text, questions) == text


def test_rejected_qa_question_decoder_returns_none_for_invalid_json():
    assert claude_code._rejected_qa_question_text('- "Pick?') is None


def test_format_qa_pairs_falls_back_to_raw_text_when_marker_not_found():
    # A harness rendering this adapter has never seen -- must not raise or
    # silently drop content, just hand back the raw string unmodified.
    text = "some totally different shape the harness might emit someday"
    out = claude_code._format_qa_pairs(text, [_q("Pick one?", "A", "B")])
    assert out == text


def test_split_qa_pairs_returns_none_when_a_question_has_no_question_text():
    text = 'The user answered: "Pick one?"="A".'
    malformed = {"header": "h", "multiSelect": False, "options": []}  # no "question" key
    assert claude_code._split_qa_pairs(text, [malformed]) is None


def test_split_qa_pairs_returns_none_when_the_second_questions_text_is_missing():
    text = 'The user answered: "First?"="A", "Second?"="B".'
    malformed = {"header": "h", "multiSelect": False, "options": []}
    assert claude_code._split_qa_pairs(text, [_q("First?", "A", "B"), malformed]) is None


def test_split_qa_pairs_returns_none_when_the_second_marker_is_not_in_the_text():
    text = 'The user answered: "First?"="A". Read the answers carefully...'
    assert claude_code._split_qa_pairs(text, [_q("First?", "A"), _q("Never appears?", "X")]) is None


def test_split_qa_pairs_last_answer_not_quote_wrapped_is_taken_verbatim():
    # A harness rendering that doesn't wrap the final answer in quotes at
    # all -- the non-quoted fallback branch.
    text = 'The user answered: "Pick one?"=B unquoted trailing text'
    assert claude_code._split_qa_pairs(text, [_q("Pick one?", "A", "B")]) == (
        [("Pick one?", "B unquoted trailing text")]
    )


def test_split_qa_pairs_middle_answer_with_no_trailing_comma():
    # A middle question's segment that doesn't end in "," after rstrip --
    # the harness always separates pairs with ", " in every real example
    # seen, but nothing guarantees it always will.
    text = 'The user answered: "First?"="yes" "Second?"="no".'
    out = claude_code._split_qa_pairs(text, [_q("First?", "yes", "no"), _q("Second?", "yes", "no")])
    assert out == [("First?", "yes"), ("Second?", "no")]


def test_split_qa_pairs_middle_answer_that_is_only_an_empty_quoted_pair():
    # answer == '""' (len exactly 2) must still be unwrapped to "" -- this
    # is the boundary that distinguishes the `len(answer) >= 2` guard from
    # an off-by-one `> 2` (which would leave the literal '""' untouched
    # instead of stripping it to an empty string).
    text = 'The user answered: "First?"="", "Second?"="B".'
    out = claude_code._split_qa_pairs(text, [_q("First?", "", "B"), _q("Second?", "A", "B")])
    assert out == [("First?", ""), ("Second?", "B")]


def test_split_qa_pairs_middle_answer_starting_but_not_ending_with_a_quote_is_kept_verbatim():
    # answer.startswith('"') is True but answer.endswith('"') is False --
    # the strip-quotes guard requires BOTH (an `and`), so this answer must
    # be left untouched. Distinguishes the guard's `and` from an `or`
    # (which would fire on startswith alone and wrongly chop both ends).
    text = 'The user answered: "First?"="abc, "Second?"="B".'
    out = claude_code._split_qa_pairs(text, [_q("First?", "A", "B"), _q("Second?", "A", "B")])
    assert out == [("First?", '"abc'), ("Second?", "B")]


def test_format_qa_pairs_skips_a_question_whose_options_is_not_a_list():
    text = 'The user answered: "Pick one?"="A".'
    malformed = {"question": "Pick one?", "header": "h", "multiSelect": False, "options": None}
    out = claude_code._format_qa_pairs(text, [malformed])
    assert out == "INTERVIEW: Pick one?\nHeader: h\n\nOPERATOR: A"


def test_format_qa_pairs_skips_an_option_with_no_label():
    text = 'The user answered: "Pick one?"="A".'
    q = {"question": "Pick one?", "header": "h", "multiSelect": False,
         "options": [{"description": "no label here"}, {"label": "A", "description": "d"}]}
    out = claude_code._format_qa_pairs(text, [q])
    assert out == "INTERVIEW: Pick one?\nHeader: h\n- A: d\n\nOPERATOR: A"


def test_format_qa_pairs_no_questions_returns_text_unchanged():
    assert claude_code._format_qa_pairs("anything", []) == "anything"


def test_parse_record_is_the_same_per_record_rule_parse_itself_uses(tmp_path):
    # The seam --follow tails through (follow.py) must not be a second
    # implementation: feeding parse()'s own record list through parse_record
    # one at a time has to reproduce parse()'s output exactly.
    fp = _write_fixture(tmp_path)
    config = ExtractConfig()
    expected = claude_code.parse(fp, str(fp), config)

    records = claude_code._load_records(fp)
    state = claude_code.StreamState(has_primary_thread=claude_code.has_primary_thread(fp))
    streamed = []
    for seq, rec in enumerate(records):
        streamed += claude_code.parse_record(rec, seq, f"line{seq}", config, state)

    assert [(e.kind, e.text, e.marker) for e in streamed] == [
        (e.kind, e.text, e.marker) for e in expected
    ]


def test_parse_record_registers_an_askuserquestion_before_its_answer_arrives():
    # Forward-only state: the tool_use always precedes its tool_result in
    # real file order, so a stream can pair them without a whole-file
    # pre-pass. The answer record alone (empty state) must NOT become a
    # QA_PAIR.
    config = ExtractConfig()
    assert claude_code.StreamState().has_primary_thread is True
    question = _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:00Z",
                     message={"role": "assistant", "content": [
                         {"type": "tool_use", "id": "tu1", "name": "AskUserQuestion",
                          "input": {"questions": [{"question": "Ship it?", "options": [{"label": "yes"}]}]}},
                     ]})
    answer = _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:01Z",
                   message={"role": "user", "content": [
                       {"type": "tool_result", "tool_use_id": "tu1", "content": '"Ship it?"="yes"'},
                   ]})

    cold = claude_code.StreamState()
    assert claude_code.parse_record(answer, 0, "line0", config, cold) == []

    state = claude_code.StreamState()
    prompt_events = claude_code.parse_record(question, 0, "line0", config, state)
    assert len(prompt_events) == 1
    assert prompt_events[0].kind is EventKind.QA_PAIR
    assert prompt_events[0].text == "INTERVIEW: Ship it?\n- yes"
    assert "tu1" in state.askuserquestion_inputs
    events = claude_code.parse_record(answer, 1, "line1", config, state)
    assert [e.kind for e in events] == [EventKind.QA_PAIR]
    assert "INTERVIEW: Ship it?" in events[0].text
    assert "OPERATOR: yes" in events[0].text


def test_parse_record_surfaces_an_askuserquestion_tool_without_an_id():
    record = _rec(
        type="assistant",
        uuid="no-id",
        message={"role": "assistant", "content": [{
            "type": "tool_use",
            "name": "AskUserQuestion",
            "input": {"questions": [{"question": "Unnamed?"}]},
        }]},
    )
    events = claude_code.parse_record(
        record, 0, "line0", ExtractConfig(), claude_code.StreamState()
    )
    assert [(event.kind, event.text, event.marker) for event in events] == [
        (EventKind.QA_PAIR, "INTERVIEW: Unnamed?", "no-id"),
    ]


def test_parse_surfaces_an_askuserquestion_tool_without_an_id_in_whole_file_state(
    tmp_path,
):
    fp = tmp_path / "session.jsonl"
    fp.write_text(json.dumps(_rec(
        type="assistant",
        uuid="no-id",
        message={"role": "assistant", "content": [{
            "type": "tool_use",
            "name": "AskUserQuestion",
            "input": {"questions": [{"question": "Unnamed?"}]},
        }]},
    )) + "\n", encoding="utf-8")
    events = claude_code.parse(fp, str(fp), ExtractConfig())
    assert [(event.kind, event.text, event.marker) for event in events] == [
        (EventKind.QA_PAIR, "INTERVIEW: Unnamed?", "no-id"),
    ]


def test_parse_record_uses_the_fallback_marker_only_when_a_record_has_no_uuid():
    config = ExtractConfig()
    with_uuid = _rec(type="user", uuid="u9", timestamp="t",
                      message={"role": "user", "content": "hello"})
    without = _rec(type="user", timestamp="t", message={"role": "user", "content": "hello"})
    assert claude_code.parse_record(with_uuid, 0, "FALLBACK", config, claude_code.StreamState())[0].marker == "u9"
    assert claude_code.parse_record(without, 0, "FALLBACK", config, claude_code.StreamState())[0].marker == "FALLBACK"


def test_has_primary_thread_distinguishes_a_subagent_transcript(tmp_path):
    # The signal parse() auto-detects and follow.py must know up front: an
    # all-sidechain file IS someone's subagent conversation, not noise.
    normal = _write_fixture(tmp_path)
    assert claude_code.has_primary_thread(normal) is True

    sub = tmp_path / "agent-a36c6ff1d3cc69767.jsonl"
    sub.write_text("\n".join(json.dumps(r) for r in [
        _rec(type="user", uuid="s1", isSidechain=True, timestamp="t",
             message={"role": "user", "content": "do the delegated thing"}),
        _rec(type="assistant", uuid="s2", isSidechain=True, timestamp="t",
             message={"role": "assistant", "content": [{"type": "text", "text": "Done."}]}),
    ]) + "\n", encoding="utf-8")
    assert claude_code.has_primary_thread(sub) is False


def test_prime_stream_state_handles_empty_missing_partial_and_malformed_prefixes(tmp_path):
    config = ExtractConfig()
    state = claude_code.StreamState()
    claude_code.prime_stream_state(tmp_path / "missing.jsonl", state, 1)
    claude_code.prime_stream_state(tmp_path / "missing.jsonl", state, 0)

    fp = tmp_path / "prefix.jsonl"
    fp.write_text(
        "not json\n" + json.dumps(_rec(type="mode")) + "\n" +
        json.dumps(_rec(type="assistant", isSidechain=True, message={
            "content": [{"type": "tool_use", "id": "side", "name": "AskUserQuestion",
                         "input": {"questions": [{"question": "side?"}]}}]})) + "\n" +
        json.dumps(_rec(type="assistant", message={
            "content": [{"type": "tool_use", "id": "tu1", "name": "AskUserQuestion",
                         "input": {"questions": [{"question": "real?"}]}}]})) + "\n",
        encoding="utf-8",
    )
    # Stop before the final complete line once, exercising the bounded-prefix
    # guard; then prime the complete prefix and confirm sidechain metadata is
    # ignored for a primary transcript.
    state = claude_code.StreamState(has_primary_thread=True)
    claude_code.prime_stream_state(fp, state, fp.stat().st_size - 1)
    assert "tu1" not in state.askuserquestion_inputs
    claude_code.prime_stream_state(fp, state, fp.stat().st_size)
    assert state.askuserquestion_inputs == {"tu1": [{"question": "real?"}]}


def test_prime_stream_state_zero_bound_does_not_open_the_existing_file(tmp_path, monkeypatch):
    fp = tmp_path / "prefix.jsonl"
    fp.write_text(json.dumps(_rec(type="assistant")) + "\n", encoding="utf-8")

    def _unexpected_open(*args, **kwargs):
        raise AssertionError("zero-byte prefix must not open the file")

    monkeypatch.setattr(Path, "open", _unexpected_open)
    claude_code.prime_stream_state(fp, claude_code.StreamState(), 0)


def test_prime_stream_state_skips_a_non_conversation_dict_before_remembering(
    tmp_path, monkeypatch
):
    fp = tmp_path / "prefix.jsonl"
    fp.write_text(json.dumps(_rec(type="mode")) + "\n", encoding="utf-8")
    remembered = []
    monkeypatch.setattr(
        claude_code, "_remember_askuserquestion",
        lambda rec, state: remembered.append(rec),
    )

    claude_code.prime_stream_state(fp, claude_code.StreamState(), fp.stat().st_size)
    assert remembered == []


def test_prime_stream_state_tolerates_non_object_askuserquestion_input(tmp_path):
    fp = tmp_path / "prefix.jsonl"
    fp.write_text(json.dumps(_rec(type="assistant", message={
        "content": [{
            "type": "tool_use", "id": "bad-input", "name": "AskUserQuestion",
            "input": ["not an object"],
        }],
    })) + "\n", encoding="utf-8")
    state = claude_code.StreamState()

    claude_code.prime_stream_state(fp, state, fp.stat().st_size)

    assert state.askuserquestion_inputs == {"bad-input": []}


def test_parse_record_covers_empty_and_non_conversation_shapes():
    config = ExtractConfig(include_thinking=True)
    state = claude_code.StreamState()
    assert claude_code.parse_record({"type": "system", "subtype": "other"}, 0, "m", config, state) == []
    assert claude_code.parse_record({"type": "assistant", "message": {"content": [
        {}, {"type": "text", "text": ""}, {"type": "thinking", "thinking": ""}
    ]}}, 0, "m", config, state) == []
    assert claude_code.parse_record({"type": "user", "message": {"content": [
        {}, {"type": "tool_result", "tool_use_id": "other", "content": "noise"}
    ]}}, 0, "m", config, state) == []
    assert claude_code.parse_record({"type": "user", "message": {"content": 42}}, 0, "m", config, state) == []
    assert claude_code.parse_record({"type": "user", "message": {"content": "<local-command-caveat>x</local-command-caveat>"}}, 0, "m", config, state) == []
    assert claude_code.parse_record({"type": "attachment"}, 0, "m", config, state) == []


def test_update_interview_pending_ignores_non_tool_user_blocks_and_other_records():
    pending = {"old": "old question"}
    assert claude_code.update_interview_pending(
        {"type": "user", "message": {"content": [{}, {"type": "text", "text": "answer"}]}},
        pending,
    ) is None
    assert pending == {"old": "old question"}
    assert claude_code.update_interview_pending(
        {"type": "assistant", "message": {"content": "not a list"}}, pending
    ) is None
    assert claude_code.update_interview_pending({"type": "system"}, pending) is None
    assert claude_code.update_interview_pending(
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "empty", "name": "AskUserQuestion",
             "input": {"questions": []}},
        ]}},
        pending,
    ) == "(question)"


def test_update_interview_pending_requires_user_type_for_tool_results():
    pending = {"old": "old question"}
    assert claude_code.update_interview_pending(
        {"type": "assistant", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "old", "content": "answer"},
        ]}},
        pending,
    ) is None
    assert pending == {"old": "old question"}


def test_update_interview_pending_tolerates_non_object_question_input():
    pending = {}
    assert claude_code.update_interview_pending(
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "bad", "name": "AskUserQuestion",
             "input": ["not an object"]},
        ]}},
        pending,
    ) == "(question)"
    assert pending == {"bad": "(question)"}


def test_resolve_agent_lineage_handles_conflicting_and_unresolved_sources():
    metadata = {
        "claimed-root": {"parentAgentId": "parent", "toolUseId": "t1"},
        "claimed-known": {"parentAgentId": "parent", "toolUseId": "t2"},
        "claimed-unknown": {"parentAgentId": "parent", "toolUseId": "t3"},
        "claimed-many": {"parentAgentId": "parent", "toolUseId": "t4"},
        "unknown-claim-root": {"parentAgentId": "missing-parent", "toolUseId": "t5"},
        "unknown-claim-known": {"parentAgentId": "missing-parent", "toolUseId": "t6"},
        "unknown-claim-unknown": {"parentAgentId": "missing-parent", "toolUseId": "t7"},
        "unknown-claim-many": {"parentAgentId": "missing-parent", "toolUseId": "t8"},
        "missing-metadata": {},
        "ambiguous-owner": {"toolUseId": "t9"},
        "missing-owner": {"toolUseId": "t10"},
        "root-owner": {"toolUseId": "t11"},
        "known-owner": {"toolUseId": "t12"},
        "unknown-owner": {"toolUseId": "t13"},
    }
    owners = {
        "t1": {None},
        "t2": {"known-parent"},
        "t3": {"unknown-parent"},
        "t4": {"known-parent", "unknown-parent"},
        "t5": {None},
        "t6": {"known-parent"},
        "t7": {"unknown-parent"},
        "t8": {"known-parent", "unknown-parent"},
        "t9": {"known-parent", "unknown-parent"},
        "t11": {None},
        "t12": {"known-parent"},
        "t13": {"unknown-parent"},
    }
    known = set(metadata) | {"parent", "known-parent"}

    result = claude_code.resolve_agent_lineage(
        metadata, owners, known_agent_ids=known, root_available=True,
    )

    assert result["claimed-root"].parent_is_root is True
    assert result["claimed-root"].status == "resolved_tool_use_id_parent_metadata_conflict"
    assert result["claimed-known"].parent_agent_id == "known-parent"
    assert result["claimed-unknown"].status == "unresolved_unknown_parent"
    assert result["claimed-many"].status == "unresolved_parent_conflict"
    assert result["unknown-claim-root"].parent_is_root is True
    assert result["unknown-claim-known"].parent_agent_id == "known-parent"
    assert result["unknown-claim-unknown"].status == "unresolved_unknown_parent"
    assert result["unknown-claim-many"].status == "unresolved_unknown_parent"
    assert result["missing-metadata"].status == "unresolved_missing_lineage_metadata"
    assert result["ambiguous-owner"].status == "unresolved_ambiguous_tool_use"
    assert result["missing-owner"].status == "unresolved_missing_tool_use_owner"
    assert result["root-owner"].parent_is_root is True
    assert result["known-owner"].parent_agent_id == "known-parent"
    assert result["unknown-owner"].status == "unresolved_missing_parent_source"

    without_root = claude_code.resolve_agent_lineage(
        {"claimed-root": metadata["claimed-root"]}, {"t1": {None}},
        known_agent_ids={"claimed-root", "parent"}, root_available=False,
    )
    assert without_root["claimed-root"].status == "unresolved_unknown_parent"


def test_tool_use_ids_ignores_non_object_assistant_messages(tmp_path):
    path = tmp_path / "tool-use.jsonl"
    path.write_text("\n".join([
        json.dumps({"type": "assistant", "message": {
            "content": [{"type": "tool_use", "id": "safe-tool-id"}],
        }}),
        json.dumps({"type": "assistant", "message": []}),
    ]) + "\n", encoding="utf-8")

    assert claude_code._tool_use_ids(path) == {"safe-tool-id"}
