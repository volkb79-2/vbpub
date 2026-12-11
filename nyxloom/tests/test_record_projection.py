"""Behavioral contract for the source-aware harness record projection."""

from __future__ import annotations

import pytest
from nyxloom.harness_index import HarnessSearchIndex
from nyxloom.session_extract.adapters import claude_code, codex, opencode, pi, reasonix
from nyxloom.session_extract.config import ExtractConfig
from nyxloom.session_extract.events import EventKind


def test_pi_context_edit_is_lifecycle_and_never_projects_replacement_payload(tmp_path):
    source = tmp_path / "stored.jsonl"
    replacement = pi.project_record({
        "type": "context_edit", "targetId": "entry-7",
        "replacement": {"text": "SECRET_REPLACEMENT_PAYLOAD"},
    }, source_path=source, session_id="pi-1", cwd=str(tmp_path))
    removal = pi.project_record({
        "type": "context_edit", "targetId": "entry-8", "replacement": None,
    }, source_path=source, session_id="pi-1", cwd=str(tmp_path))

    assert replacement[0].kind == "lifecycle"
    assert replacement[0].record_type == "lifecycle_marker"
    assert "action=replace" in replacement[0].text
    assert "SECRET_REPLACEMENT_PAYLOAD" not in replacement[0].text
    assert "action=remove" in removal[0].text

    events, _report = pi.parse_records_with_stats(
        [(1, {"type": "context_edit", "targetId": "entry-7",
              "replacement": {"text": "SECRET_REPLACEMENT_PAYLOAD"}})],
        0, source, ExtractConfig(),
    )
    assert any(event.kind == EventKind.LIFECYCLE_MARKER for event in events)
    assert any("content replaced" in event.text for event in events)
    assert all("SECRET_REPLACEMENT_PAYLOAD" not in event.text for event in events)
    assert replacement[0].context_target == "entry-7"
    assert replacement[0].context_action == "replace"


def test_pi_raw_compact_message_timestamp_and_stream_kind_are_explicit(tmp_path):
    source = tmp_path / "pi.jsonl"
    stored = pi.project_record({
        "type": "message", "timestamp": "2026-12-01T00:00:00Z",
        "message": {
            "role": "user", "timestamp": 1796083200123,
            "content": [{"type": "text", "text": "/compact now"}],
        },
    }, source_path=source, session_id="pi-stored")
    streamed = pi.project_record({
        "type": "message_end", "timestamp": "2026-12-01T00:00:01Z",
        "message": {"role": "assistant", "content": [
            {"type": "text", "text": "stream answer"},
        ]},
    }, source_path=source, session_id="pi-run")

    assert stored[0].record_type == "lifecycle_marker"
    assert stored[0].kind == "lifecycle" and stored[0].synthetic
    assert stored[0].text == "/compact now"
    assert stored[0].timestamp == "2026-12-01T00:00:00.123Z"
    assert stored[0].source_kind == "pi-stored-session"
    assert streamed[0].source_kind == "pi-run-stream"
    assert streamed[0].text == "stream answer"


def test_pi_file_shape_overrides_event_type_for_source_kind(tmp_path):
    stored = pi.project_record(
        {"type": "compaction_end", "result": {"summary": "stored boundary"}},
        source_path=tmp_path / "stored.jsonl", session_id="pi-stored",
        source_kind="pi-stored-session",
    )
    streamed = pi.project_record(
        {"type": "compaction_end", "result": {"summary": "stream boundary"}},
        source_path=tmp_path / "run.jsonl", session_id="pi-run",
        source_kind="pi-run-stream",
    )

    assert stored[0].source_kind == "pi-stored-session"
    assert streamed[0].source_kind == "pi-run-stream"


def test_pi_session_file_entry_metadata_is_not_conversation_text(tmp_path):
    record = pi.project_record({
        "type": "session", "version": 3, "id": "pi-id", "cwd": str(tmp_path),
    }, source_path=tmp_path / "session.jsonl", session_id="pi-id")

    assert record[0].kind == "metadata"
    assert record[0].record_type == "client_metadata"
    assert record[0].text == ""
    assert "session_id: pi-id" in record[0].metadata_text
    assert f"cwd: {tmp_path}" in record[0].metadata_text


def test_claude_projection_reads_only_declared_message_and_title_fields(tmp_path):
    message = claude_code.project_record({
        "type": "user", "sessionId": "claude-1", "cwd": str(tmp_path),
        "unrelated": "SECRET_ARBITRARY_JSON_VALUE",
        "message": {"content": [{"type": "text", "text": "visible prompt"}]},
    }, source_path=tmp_path / "claude.jsonl", session_id="claude-1")
    title = claude_code.project_record({
        "type": "custom-title", "customTitle": "declared title",
        "secret": "SECRET_TITLE_SIDECAR_VALUE",
    }, source_path=tmp_path / "claude.jsonl", session_id="claude-1")

    assert [row.text for row in message] == ["visible prompt"]
    assert all("SECRET_ARBITRARY_JSON_VALUE" not in row.text for row in message)
    assert title[0].kind == "metadata" and title[0].text == ""
    assert "title: declared title" in title[0].metadata_text
    assert "SECRET_TITLE_SIDECAR_VALUE" not in title[0].metadata_text


def test_claude_projection_preserves_thinking_and_open_code_tool_call_identity(tmp_path):
    source = tmp_path / "sessions.jsonl"
    thinking = claude_code.project_record({
        "type": "assistant", "timestamp": "2026-12-01T00:00:00Z",
        "message": {"content": [
            {"type": "thinking", "thinking": "declared Claude reasoning"},
        ]},
    }, source_path=source, session_id="claude-1")
    tool = opencode.project_record({
        "role": "assistant", "timestamp": 1796083200123,
        "message": {"role": "assistant"},
        "parts": [{
            "type": "tool", "callID": "call-42", "tool": "read",
            "state": {
                "input": {"path": "guide.md"},
                "output": "contents",
            },
        }],
    }, source_path=tmp_path / "opencode.db", session_id="ses-1")

    assert len(thinking) == 1
    assert thinking[0].role == "assistant"
    assert thinking[0].record_type == "assistant_thinking"
    assert thinking[0].text == "declared Claude reasoning"
    assert [row.record_type for row in tool] == ["tool_input", "tool_result"]
    assert [row.metadata_fields["tool_call_id"] for row in tool] == ["call-42", "call-42"]


def test_codex_projection_uses_canonical_prose_and_declares_tool_and_thinking_types(tmp_path):
    source = tmp_path / "rollout.jsonl"
    user = codex.project_record({
        "type": "event_msg", "timestamp": "2026-12-01T00:00:00Z",
        "payload": {"type": "user_message", "message": "operator prompt"},
    }, source_path=source, session_id="codex-1")
    duplicate = codex.project_record({
        "type": "response_item", "payload": {
            "type": "message", "role": "user", "content": "duplicate copy",
        },
    }, source_path=source, session_id="codex-1")
    tool = codex.project_record({
        "type": "response_item", "payload": {
            "type": "function_call", "name": "exec_command",
            "arguments": "{\"command\":\"echo target\"}",
        },
    }, source_path=source, session_id="codex-1")
    thinking = codex.project_record({
        "type": "event_msg", "payload": {
            "type": "reasoning", "raw_content": ["reasoning string"],
        },
    }, source_path=source, session_id="codex-1")

    assert user[0].record_type == "operator_text" and user[0].text == "operator prompt"
    assert duplicate == ()
    assert tool[0].record_type == "tool_input" and "echo target" in tool[0].text
    assert thinking[0].record_type == "assistant_thinking"
    assert thinking[0].text == "reasoning string"


def test_opencode_projection_uses_text_parts_only_and_project_metadata(tmp_path):
    source = tmp_path / "opencode.db"
    message = opencode.project_record({
        "role": "user", "timestamp": 1796083200123,
        "message": {"role": "user"},
        "parts": [
            {"type": "text", "text": "visible database text"},
            {"type": "unknown", "secret": "SECRET_UNKNOWN_PART"},
        ],
    }, source_path=source, session_id="ses_1", cwd=str(tmp_path))
    metadata = opencode.project_session_metadata(
        source_path=source, session_id="ses_1",
        fields={"title": "project title", "directory": str(tmp_path)},
    )

    assert [row.text for row in message] == ["visible database text"]
    assert "SECRET_UNKNOWN_PART" not in message[0].text
    assert message[0].timestamp == "2026-12-01T00:00:00.123Z"
    assert metadata.kind == "metadata" and metadata.text == ""
    assert "title: project title" in metadata.metadata_text


def test_projection_and_index_schema_versions_are_linked_and_metadata_is_not_counted(tmp_path):
    index = HarnessSearchIndex(tmp_path / "index.db")
    source = tmp_path / "pi.jsonl"
    source.write_text("fixture source\n", encoding="utf-8")
    header = pi.project_record({
        "type": "session", "version": 3, "id": "pi-1", "cwd": str(tmp_path),
    }, source_path=source, session_id="pi-1")[0]
    message = pi.project_record({
        "type": "message", "message": {"role": "user", "content": [
            {"type": "text", "text": "one conversation record"},
        ]},
    }, source_path=source, session_id="pi-1")[0]
    items = []
    for row in (header, message):
        items.append((row.session_id, {
            "role": {"operator": "user", "metadata": "meta"}.get(row.role, row.role),
            "kind": "metadata" if row.kind == "metadata" else "record",
            "timestamp": row.timestamp,
            "text": row.text,
            "synthetic": row.synthetic,
            "projection_kind": row.kind,
            "record_type": row.record_type,
            "source_kind": row.source_kind,
            "projection_role": row.role,
            "metadata_fields": dict(row.metadata_fields or {}),
        }))

    index.refresh_source(
        client="pi", source=source, size=source.stat().st_size,
        mtime_ns=source.stat().st_mtime_ns,
        sessions={"pi-1": {"metadata_fields": {
            "session_id": "pi-1", "cwd": str(tmp_path),
            "source_kind": "pi-stored-session",
        }}},
        records=items,
        force=True,
    )

    session = index.get_sessions(keys=(("pi", "pi-1", str(source.resolve())),))[0]
    projected = list(index.iter_projection_records((
        ("pi", "pi-1", str(source.resolve())),
    )))
    assert session.record_count == 1
    assert [row.projection_kind for row in projected] == ["metadata", "conversation"]
    assert projected[0].metadata_fields["cwd"] == str(tmp_path)
    assert index.path.is_file()
    HarnessSearchIndex(index.path, read_only=True)


def test_extractors_consume_shared_lifecycle_and_text_projection(tmp_path):
    codex_compact = codex.parse_record(
        {"type": "event_msg", "payload": {
            "type": "user_message", "message": "/compact retain this",
        }},
        0, "0", ExtractConfig(), codex.StreamState(),
    )
    assert len(codex_compact) == 1
    assert codex_compact[0].kind is EventKind.LIFECYCLE_MARKER
    assert codex_compact[0].text == "/compact retain this"

    claude_compact = claude_code.parse_record(
        {"type": "user", "uuid": "u1", "message": {
            "content": [{"type": "text", "text": "/compact retain this"}],
        }},
        0, "line0", ExtractConfig(), claude_code.StreamState(),
    )
    assert len(claude_compact) == 1
    assert claude_compact[0].kind is EventKind.LIFECYCLE_MARKER

    claude_blocks = claude_code.parse_record(
        {"type": "user", "uuid": "u2", "message": {"content": [
            {"type": "text", "text": "/compact"},
            {"type": "text", "text": "retain this ordinary note"},
        ]}},
        1, "line1", ExtractConfig(), claude_code.StreamState(),
    )
    assert [event.kind for event in claude_blocks] == [
        EventKind.LIFECYCLE_MARKER, EventKind.OPERATOR_TEXT,
    ]
    assert "retain this ordinary note" in claude_blocks[1].text

    from nyxloom.session_extract import record_projection
    from nyxloom.session_extract.adapters import opencode as opencode_adapter
    assert "tool_call_id" in record_projection.SEARCHABLE_METADATA_FIELDS
    opencode_tool = opencode_adapter.project_record({
        "role": "assistant", "message": {"role": "assistant"},
        "parts": [{"type": "tool", "callID": "call-42", "tool": "read",
                   "state": {"input": {"path": "guide.md"}}}],
    }, session_id="ses-1")
    assert "tool_call_id: call-42" in opencode_tool[0].metadata_text

    opencode_compact = opencode.event_for_texts(
        0, "m1", 1796083200123, '{"role":"user"}', ["/compact retain this"],
    )
    assert opencode_compact is not None
    assert opencode_compact.kind is EventKind.LIFECYCLE_MARKER
    assert opencode_compact.text == "/compact retain this"

    reasonix_events = reasonix.parse_record(
        {"role": "assistant", "content": "projected answer",
         "reasoning_content": "projected reasoning"},
        1, "line1", ExtractConfig(include_thinking=True),
    )
    assert [(event.kind, event.text) for event in reasonix_events] == [
        (EventKind.ASSISTANT_TEXT, "projected answer"),
        (EventKind.THINKING, "projected reasoning"),
    ]


def test_reasonix_and_controller_runs_use_source_declared_text(tmp_path):
    from nyxloom.session_extract.record_projection import project_controller_run_record

    reasonix_record = reasonix.project_record({
        "role": "assistant", "content": "visible answer",
        "reasoning_content": "visible reasoning",
        "secret": "SECRET_ARBITRARY_FIELD",
    }, source_path=tmp_path / "reasonix.jsonl", session_id="reasonix-1")
    run_record = project_controller_run_record({
        "type": "item.completed",
        "item": {"type": "agent_message", "text": "controller answer"},
    }, source_path=tmp_path / "run.jsonl", run_id="run-1", parent_session_id="parent-1")

    assert [(row.record_type, row.text) for row in reasonix_record] == [
        ("assistant_prose", "visible answer"),
        ("assistant_thinking", "visible reasoning"),
    ]
    assert all("SECRET_ARBITRARY_FIELD" not in row.text for row in reasonix_record)
    assert run_record[0].source_kind == "controller-run-log"
    assert run_record[0].metadata_fields["parent_session_id"] == "parent-1"
    assert run_record[0].text == "controller answer"


def test_projection_rejects_values_outside_the_closed_contract():
    import pytest
    from nyxloom.session_extract.record_projection import ProjectedRecord

    base = {
        "client": "claude", "session_id": "s1", "source_path": "session.jsonl",
        "source_kind": "claude-transcript", "timestamp": None,
        "role": "assistant", "record_type": "assistant_prose",
        "kind": "conversation", "text": "answer",
    }
    for field, value, message in (
        ("kind", "unknown", "unknown projection kind"),
        ("role", "unknown", "unknown projection role"),
        ("record_type", "unregistered-record", "unknown projected record type"),
        ("source_kind", "unknown", "unknown projected source kind"),
        ("metadata_fields", {"unregistered": "value"}, "unknown projection metadata field"),
        ("context_action", "append", "unknown projected context action"),
    ):
        with pytest.raises(ValueError, match=message):
            ProjectedRecord(**(base | {field: value}))


def test_projection_timestamp_content_and_empty_claude_metadata_cases(tmp_path):
    from nyxloom.session_extract import record_projection

    assert record_projection.normalize_timestamp(True) is None
    assert record_projection.normalize_timestamp(object()) is None
    assert record_projection.normalize_timestamp("2026-12-01T00:00:00") == (
        "2026-12-01T00:00:00.000Z"
    )
    assert record_projection._content_text([
        {"type": "text", "text": "first"},
        {"type": "output_text", "text": "second"},
        {"type": "image", "text": "not text"},
        "not an object",
        {"type": "text", "text": 7},
    ]) == "first\nsecond"
    assert record_projection._content_text({"text": "undeclared"}) == ""

    assert claude_code.project_record(
        {"type": "custom-title", "customTitle": ""},
        source_path=tmp_path / "claude.jsonl", session_id="claude-1",
    ) == ()
    tool = claude_code.project_record({
        "type": "assistant", "message": {"content": [
            {"type": "tool_use", "input": {"command": "echo hi"}},
        ]},
    }, source_path=tmp_path / "claude.jsonl", session_id="claude-1")
    assert tool == ()


def test_codex_response_item_reasoning_and_tool_output_projection(tmp_path):
    source = tmp_path / "rollout.jsonl"
    reasoning = codex.project_record({
        "type": "response_item", "payload": {
            "type": "item_completed", "item": {
                "type": "Reasoning", "raw_content": ["first", 4, "second"],
            },
        },
    }, source_path=source, session_id="codex-1")
    tool_result = codex.project_record({
        "type": "response_item", "payload": {
            "type": "function_call_output", "output": [
                {"type": "text", "text": "tool output"},
            ],
        },
    }, source_path=source, session_id="codex-1")

    assert [(row.record_type, row.text) for row in reasoning] == [
        ("assistant_thinking", "first\nsecond"),
    ]
    assert tool_result[0].record_type == "tool_result"
    assert tool_result[0].text == "tool output"


def test_pi_labels_and_bash_execution_have_declared_projection_types(tmp_path):
    source = tmp_path / "pi.jsonl"
    title = pi.project_record({
        "type": "label", "label": "useful checkpoint",
    }, source_path=source, session_id="pi-1")
    bash = pi.project_record({
        "type": "message", "message": {
            "role": "bashExecution", "content": [
                {"type": "text", "text": "printf hello"},
            ],
        },
    }, source_path=source, session_id="pi-1")

    assert title[0].kind == "metadata"
    assert "title: useful checkpoint" in title[0].metadata_text
    assert (bash[0].role, bash[0].record_type, bash[0].text) == (
        "tool", "tool_input", "printf hello",
    )


def test_opencode_ignores_malformed_envelopes_and_preserves_structured_tool_results(
    tmp_path,
):
    from nyxloom.session_extract.record_projection import project_jsonl_record

    source = tmp_path / "opencode.db"
    assert opencode.project_record(
        {"role": "user", "message": "not an object", "parts": []},
        source_path=source, session_id="ses-1",
    ) == ()
    rows = opencode.project_record({
        "role": "assistant", "message": {"role": "assistant"},
        "parts": ["not a part", {
            "type": "tool", "tool": "read", "state": {"output": {"ok": True}},
        }],
    }, source_path=source, session_id="ses-1")
    assert rows[0].record_type == "tool_result"
    assert rows[0].text == '{"ok": true}'
    with pytest.raises(ValueError, match="no session record projection"):
        project_jsonl_record("unsupported", {}, source_path=source)


def test_controller_run_projection_handles_each_declared_event_family(tmp_path):
    from nyxloom.session_extract.record_projection import project_controller_run_record

    common = {"source_path": tmp_path / "run.jsonl", "run_id": "run-1",
              "parent_session_id": "parent-1"}
    codex_message = project_controller_run_record({
        "type": "event_msg", "payload": {
            "type": "user_message", "message": "codex stream text",
        },
    }, **common)
    reasoning = project_controller_run_record({
        "type": "item.completed", "item": {
            "type": "reasoning", "content": [
                {"type": "text", "text": "thought one"},
                {"type": "text", "text": "thought two"},
            ],
        },
    }, **common)
    command = project_controller_run_record({
        "type": "item.completed", "item": {
            "type": "command_execution", "command": "git status",
        },
    }, **common)
    streamed_text = project_controller_run_record({
        "type": "text", "timestamp": "2026-12-10T00:00:00Z",
        "part": {"text": "OpenCode stream text"},
    }, **common)
    tool_input = project_controller_run_record({
        "type": "tool_call", "timestamp": "2026-12-10T00:00:01Z",
        "tool": {"name": "read", "args": {"path": "README.md"}},
    }, **common)
    tool_result = project_controller_run_record({
        "type": "tool_output", "text": "read complete",
    }, **common)
    ignored = project_controller_run_record({"type": "unknown"}, **common)

    assert (codex_message[0].client, codex_message[0].source_kind) == (
        "controller", "controller-run-log",
    )
    assert reasoning[0].record_type == "assistant_thinking"
    assert reasoning[0].text == "thought one\nthought two"
    assert (command[0].record_type, command[0].text) == ("tool_input", "git status")
    assert (streamed_text[0].timestamp, streamed_text[0].text) == (
        "2026-12-10T00:00:00.000Z", "OpenCode stream text",
    )
    assert tool_input[0].record_type == "tool_input"
    assert "README.md" in tool_input[0].text
    assert (tool_result[0].record_type, tool_result[0].text) == (
        "tool_result", "read complete",
    )
    assert ignored == ()


def test_controller_projection_uses_empty_content_as_no_text(tmp_path):
    from nyxloom.session_extract.record_projection import project_controller_run_record

    common = {"source_path": tmp_path / "run.jsonl", "run_id": "run-1"}
    assert project_controller_run_record({
        "type": "item.completed", "item": {"type": "agent_message", "text": ""},
    }, **common) == ()
    assert project_controller_run_record({
        "type": "tool_call", "name": 42,
    }, **common) == ()
    assert project_controller_run_record({
        "type": "tool_result", "part": {"text": "result"},
    }, **common)[0].text == "result"


def test_projection_skips_empty_optional_payloads_and_links_claude_tool_results(tmp_path):
    source = tmp_path / "transcript.jsonl"
    claude_result = claude_code.project_record({
        "type": "user", "message": {"content": [{
            "type": "tool_result", "tool_use_id": "call-7", "content": "finished",
        }]},
    }, source_path=source, session_id="claude-1")
    assert claude_result[0].metadata_fields["tool_call_id"] == "call-7"

    assert codex.project_record({
        "type": "event_msg", "payload": {"type": "reasoning", "raw_content": []},
    }, source_path=source, session_id="codex-1") == ()
    assert codex.project_record({
        "type": "response_item", "payload": {
            "type": "item_completed", "item": {"type": "Reasoning", "raw_content": []},
        },
    }, source_path=source, session_id="codex-1") == ()
    assert codex.project_record({
        "type": "response_item", "payload": {"type": "function_call_output", "output": ""},
    }, source_path=source, session_id="codex-1") == ()

    pi_thinking = pi.project_record({
        "type": "message", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "considered"},
            {"type": "thinking", "thinking": ""},
        ]},
    }, source_path=source, session_id="pi-1")
    assert [(row.record_type, row.text) for row in pi_thinking] == [
        ("assistant_thinking", "considered"),
    ]

    assert opencode.project_record({
        "role": "assistant", "message": {"role": "assistant"},
        "parts": [
            {"type": "text", "text": ""},
            {"type": "tool", "state": {"output": ""}},
        ],
    }, source_path=tmp_path / "opencode.db", session_id="ses-1") == ()

    from nyxloom.session_extract.record_projection import project_controller_run_record

    assert project_controller_run_record({
        "type": "item.completed", "item": {"type": "command_execution", "command": ""},
    }, source_path=tmp_path / "run.jsonl", run_id="run-1") == ()


def test_pi_extraction_requires_matching_shared_projection_and_counts_unprojected_events(
    monkeypatch,
):
    record = {"type": "message"}
    message = {"role": "assistant", "content": [
        {"type": "text", "text": "projected answer"},
        {"type": "text", "text": "unprojected envelope"},
        {"type": "thinking", "thinking": "projected thought"},
        {"type": "thinking", "thinking": "unprojected thought"},
        {"type": "toolCall", "id": "call-1", "name": "read", "arguments": {}},
    ]}
    projections = pi.project_record({"type": "message", "message": message})
    admitted = tuple(
        item for item in projections
        if item.text in {"projected answer", "projected thought"}
    )
    monkeypatch.setattr(pi, "project_record", lambda _record: admitted)
    report = pi.PiSkipReport()
    events = pi.message_events(
        record, message, "marker", ExtractConfig(include_thinking=True), {}, 1, report,
    )
    assert [(event.kind, event.text) for event in events] == [
        (EventKind.ASSISTANT_TEXT, "projected answer"),
        (EventKind.THINKING, "projected thought"),
    ]

    monkeypatch.setattr(pi, "project_record", lambda _record: ())
    lifecycle_report = pi.PiSkipReport()
    lifecycle = pi.message_events(
        {"type": "message"},
        {"role": "user", "content": [{"type": "text", "text": "/compact"}]},
        "marker", ExtractConfig(), {}, 2, lifecycle_report,
    )
    assert [event.kind for event in lifecycle] == []

    branch = pi._record_events(
        {"type": "branch_summary", "summary": "unprojected"},
        3, "branch", ExtractConfig(), {}, lifecycle_report,
    )
    edit = pi._record_events(
        {"type": "context_edit", "targetId": "entry-1"},
        4, "edit", ExtractConfig(), {}, lifecycle_report,
    )
    assert branch == [] and edit == []
    assert lifecycle_report.unknown_records == {
        "branch_summary (unprojected)": 1,
        "context_edit (unprojected)": 1,
    }


def test_claude_and_codex_extractors_drop_unprojected_lifecycle_and_calls(monkeypatch):
    original_claude_projection = claude_code.project_record
    monkeypatch.setattr(claude_code, "project_record", lambda _record: ())
    assert claude_code.parse_record(
        {"type": "system", "subtype": "compact_boundary"},
        0, "system", ExtractConfig(), claude_code.StreamState(),
    ) == []
    assert claude_code.parse_record({
        "type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": None, "input": {}},
        ]},
    }, 1, "tool", ExtractConfig(), claude_code.StreamState()) == []
    unprojected_plain_text = claude_code.parse_record({
        "type": "user", "message": {"content": [{"type": "text", "text": "/compact"}]},
    }, 2, "compact", ExtractConfig(), claude_code.StreamState())
    assert [event.kind for event in unprojected_plain_text] == [EventKind.OPERATOR_TEXT]
    assert unprojected_plain_text[0].text == "/compact"

    with monkeypatch.context() as projection_patch:
        projection_patch.setattr(claude_code, "project_record", original_claude_projection)
        summary = claude_code.parse_record({
            "type": "assistant", "isCompactSummary": True,
            "message": {"content": [{"type": "text", "text": "summary"}]},
        }, 3, "summary", ExtractConfig(), claude_code.StreamState())
        assert [event.kind for event in summary] == [EventKind.LIFECYCLE_MARKER]

        ordinary = claude_code.parse_record({
            "type": "user", "uuid": "ordinary", "message": {"content": [
                {"type": "text", "text": "first part"},
                {"type": "text", "text": "second part"},
            ]},
        }, 4, "ordinary", ExtractConfig(), claude_code.StreamState())
        assert len(ordinary) == 1 and "first part" in ordinary[0].text
        assert "second part" in ordinary[0].text

        compact_records = [
            {"type": "user", "uuid": "compact-hidden", "message": {"content": [
                {"type": "text", "text": " /compact"},
                {"type": "text", "text": ""},
            ]}},
            {"type": "user", "uuid": "compact-visible", "message": {"content": [
                {"type": "text", "text": " /compact"},
                {"type": "text", "text": "continued context"},
            ]}},
        ]
        projection_by_record = {
            id(record): original_claude_projection(record) for record in compact_records
        }
        projection_patch.setattr(
            claude_code, "project_record", lambda record: projection_by_record[id(record)],
        )
        projection_patch.setattr(claude_code, "_command_name", lambda _text: "unrecognized")
        hidden = claude_code.parse_record(
            compact_records[0], 5, "compact-hidden", ExtractConfig(hide_compaction_content=True),
            claude_code.StreamState(),
        )
        visible = claude_code.parse_record(
            compact_records[1], 6, "compact-visible", ExtractConfig(hide_compaction_content=False),
            claude_code.StreamState(),
        )
        assert hidden[0].text == "[compaction: steered dispatched]"
        assert visible[0].kind is EventKind.LIFECYCLE_MARKER

    monkeypatch.setattr(codex, "project_record", lambda _record: ())
    assert codex.parse_record(
        {"type": "compacted", "payload": {"message": "boundary"}},
        7, "compact", ExtractConfig(), codex.StreamState(),
    ) == []


def test_optional_tool_link_and_unknown_codex_completion_are_omitted(tmp_path):
    without_call_id = claude_code.project_record({
        "type": "user", "message": {"content": [{
            "type": "tool_result", "tool_use_id": "", "content": "finished",
        }]},
    }, source_path=tmp_path / "transcript.jsonl", session_id="claude-1")
    assert without_call_id[0].record_type == "tool_result"
    assert "tool_call_id" not in without_call_id[0].metadata_fields

    unknown_completion = codex.project_record({
        "type": "response_item", "payload": {
            "type": "item_completed", "item": {"type": "FutureItem"},
        },
    }, source_path=tmp_path / "rollout.jsonl", session_id="codex-1")
    assert unknown_completion == ()


def test_unprojected_claude_compact_records_do_not_gain_lifecycle_events(monkeypatch):
    monkeypatch.setattr(claude_code, "project_record", lambda _record: ())

    summary = claude_code.parse_record({
        "type": "assistant", "uuid": "summary", "isCompactSummary": True,
        "message": {"content": []},
    }, 1, "summary", ExtractConfig(), claude_code.StreamState())
    assert all(event.kind is not EventKind.LIFECYCLE_MARKER for event in summary)

    command = claude_code.parse_record({
        "type": "user", "uuid": "command", "message": {"content": [
            {"type": "text", "text": "<command-name>compact</command-name>"},
        ]},
    }, 2, "command", ExtractConfig(), claude_code.StreamState())
    assert command == []
