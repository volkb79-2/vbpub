"""stats.py (V9 cost/timeline analysis) tests against a small synthetic
Claude Code fixture with real usage-block shapes (mirroring what real
session files actually carry, verified this session against real local
files -- see design-context-lifecycle-experiments.md's E-009).
"""

from __future__ import annotations

import json
from pathlib import Path

from nyxloom.session_extract import stats


def _rec(**kw):
    base = {"parentUuid": None, "sessionId": "s1", "isSidechain": False}
    base.update(kw)
    message = base.get("message")
    if base.get("type") == "assistant" and isinstance(message, dict):
        # Usage projections require stable message identity. Synthetic records
        # use message.id separately from the row uuid.
        message = dict(message)
        message.setdefault("id", f"message-{base['uuid']}")
        base["message"] = message
    return base


def _usage(input_tokens=2, cache_creation=0, cache_read=0, output_tokens=10, thinking_tokens=0):
    return {
        "input_tokens": input_tokens,
        "cache_creation_input_tokens": cache_creation,
        "cache_creation": {"ephemeral_1h_input_tokens": cache_creation, "ephemeral_5m_input_tokens": 0},
        "cache_read_input_tokens": cache_read,
        "output_tokens": output_tokens,
        "output_tokens_details": {"thinking_tokens": thinking_tokens},
    }


def _write_fixture(tmp_path: Path) -> Path:
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "please look into the flaky test"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:05Z", effort="high",
             message={"role": "assistant", "model": "claude-sonnet-5", "usage": _usage(cache_creation=5000),
                       "content": [
                           {"type": "text", "text": "Let me check."},
                           {"type": "tool_use", "id": "tu1", "name": "Bash", "input": {"command": "pytest"}},
                       ]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:06Z",
             message={"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "tu1", "content": "1 failed"},
             ]}),
        _rec(type="assistant", uuid="a2", timestamp="2026-01-01T00:00:20Z", effort="high",
             message={"role": "assistant", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=5000, output_tokens=400, thinking_tokens=50),
                       "content": [{"type": "text", "text": (
                           "## Status\n\nDone -- root cause confirmed, fix applied, tests green."
                       )}]}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1", timestamp="2026-01-01T00:00:25Z",
             compactMetadata={"trigger": "auto", "preTokens": 900000, "postTokens": 12000, "durationMs": 150000}),
        _rec(type="user", uuid="lcs1", timestamp="2026-01-01T00:00:26Z", isCompactSummary=True,
             message={"role": "user", "content": "Summary of prior work."}),
        _rec(type="user", uuid="u3", timestamp="2026-01-01T00:00:30Z",
             message={"role": "user", "content": "great, what's next?"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_block_cost_preserves_unknown_and_recorded_zero():
    def row(cost):
        return stats.CallRow(
            marker="call", timestamp="", elapsed_since_prev_s=None,
            kind="api_call", text_preview="", words=0,
            input_tokens=None, cache_creation_tokens=None,
            cache_creation_1h_tokens=None, cache_creation_5m_tokens=None,
            cache_read_tokens=None, output_tokens=None, thinking_tokens=None,
            cost_usd=cost,
        )

    assert stats._block_cost([row(None)]) is None
    assert stats._block_cost([row(0.0)]) == 0.0
    assert stats._block_cost([row(0.25), row(None)]) is None


def test_extract_compaction_metadata_requires_a_nonempty_structural_record():
    assert stats.extract_compaction_metadata({
        "type": "system",
        "subtype": "compact_boundary",
        "compactMetadata": {},
    }) is None
    assert stats.extract_compaction_metadata({
        "type": "user",
        "subtype": "compact_boundary",
        "compactMetadata": {"trigger": "auto"},
    }) is None
    assert stats.extract_compaction_metadata({
        "type": "system",
        "subtype": "compact_boundary",
        "compactMetadata": {
            "trigger": "auto", "preTokens": 10, "postTokens": -1, "durationMs": True,
        },
    }) == {
        "trigger": "auto", "pre_tokens": 10, "post_tokens": None, "duration_ms": None,
    }
    assert stats.extract_compaction_metadata({
        "type": "system", "subtype": "compact_boundary",
        "compactMetadata": {"trigger": "invalid/path", "preTokens": 10},
    }) == {"trigger": None, "pre_tokens": 10, "post_tokens": None, "duration_ms": None}


def test_build_call_rows_pulls_real_usage_fields(tmp_path):
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)

    op = next(r for r in rows if r.marker == "u1")
    assert op.kind == "operator"
    assert op.words == 6

    a1 = next(r for r in rows if r.marker == "a1")
    assert a1.cache_creation_tokens == 5000
    assert a1.cache_creation_1h_tokens == 5000
    assert a1.tools_called == ["Bash"]
    assert a1.model == "claude-sonnet-5"
    assert a1.effort == "high"
    assert a1.kind == "assistant_minor"  # short, no finding signal, below checkpoint threshold

    a2 = next(r for r in rows if r.marker == "a2")
    assert a2.cache_read_tokens == 5000
    assert a2.thinking_tokens == 50
    assert a2.kind == "checkpoint"  # header + closure language
    assert a2.checkpoint_score is not None and a2.checkpoint_score > 0

    lc = next(r for r in rows if r.kind == "lifecycle" and r.is_real_lifecycle)
    assert lc.compact_trigger == "auto"
    assert lc.compact_pre_tokens == 900000
    assert lc.compact_post_tokens == 12000
    assert lc.compact_duration_ms == 150000


def test_claude_usage_moves_from_boundary_copy_to_first_response_row(tmp_path):
    shared_message = {
        "role": "assistant",
        "id": "ask-user-message",
        "model": "claude-sonnet-5",
        "usage": _usage(input_tokens=12, cache_creation=3, cache_read=5, output_tokens=7),
    }
    question = _rec(
        type="assistant", uuid="ask-user-copy", timestamp="2026-01-01T00:00:01Z",
        effort="high",
        message={**shared_message, "content": [{
            "type": "tool_use", "id": "ask-1", "name": "AskUserQuestion",
            "input": {"questions": [{
                "question": "Which host?", "header": "Host",
                "options": [{"label": "A", "description": "The first host."}],
            }]},
        }]},
    )
    text = _rec(
        type="assistant", uuid="ask-user-text-copy", timestamp="2026-01-01T00:00:02Z",
        message={**shared_message, "content": [{"type": "text", "text": "Use host A."}]},
    )
    path = tmp_path / "ask-user-copy.jsonl"
    path.write_text(
        "\n".join(json.dumps(record) for record in (question, text)) + "\n",
        encoding="utf-8",
    )

    rows = stats.build_call_rows(path, fmt="claude-code")
    boundary = next(row for row in rows if row.marker == "ask-user-copy")
    response = next(row for row in rows if row.marker == "ask-user-text-copy")

    assert [row.kind for row in rows] == ["qa", "assistant_minor"]
    assert boundary is rows[0] and response is rows[1]
    assert boundary.usage_duplicate is True
    assert boundary.input_tokens is None
    assert response.kind == "assistant_minor"
    assert response.usage_duplicate is False
    assert response.input_tokens == 12
    blocks = stats.build_blocks(rows)
    assert blocks[0].first_response_input_tokens == 12
    assert blocks[0].n_trailing_calls == 0

    boundary_only_path = tmp_path / "ask-user-boundary-only.jsonl"
    boundary_only_path.write_text(json.dumps(question) + "\n", encoding="utf-8")
    boundary_only = stats.build_call_rows(boundary_only_path, fmt="claude-code")
    assert len(boundary_only) == 1
    assert boundary_only[0].kind == "qa"
    assert boundary_only[0].usage_duplicate is False
    assert boundary_only[0].usage_unowned is True
    assert boundary_only[0].input_tokens is None
    assert boundary_only[0].cache_creation_tokens is None
    assert boundary_only[0].cache_read_tokens is None
    assert boundary_only[0].output_tokens is None
    assert boundary_only[0].model == "claude-sonnet-5"
    assert boundary_only[0].effort == "high"
    assert boundary_only[0].tools_called == ["AskUserQuestion"]
    boundary_only_blocks = stats.build_blocks(boundary_only)
    assert boundary_only_blocks[0].tool_call_counts == {"AskUserQuestion": 1}
    assert boundary_only_blocks[0].n_unowned_rows == 1
    assert boundary_only_blocks[0].first_response_input_tokens is None
    assert boundary_only_blocks[0].peak_context_size is None
    condensed_boundary_only = stats.render_condensed(boundary_only_blocks)
    agent_line = next(line for line in condensed_boundary_only.splitlines() if "↳agents" in line)
    agent_fields = agent_line.split()
    assert agent_fields[2] == "—" and agent_fields[5:10] == ["—"] * 5
    assert "unowned rows excluded: 1" in condensed_boundary_only
    assert "unowned" in condensed_boundary_only.splitlines()[2]
    assert "non-owner" in condensed_boundary_only
    assert "repeated rows" not in condensed_boundary_only

    import csv
    import io

    csv_row = next(csv.DictReader(io.StringIO(stats.render_detailed_csv(boundary_only))))
    assert csv_row["usage_unowned"] == "True"
    assert csv_row["input_tokens"] == ""
    text_report = stats.render_detailed_text(boundary_only)
    assert "USAGE_STATE" in text_report
    assert "unowned" in text_report
    assert text_report.splitlines()[2].split()[3] == "unowned"
    assert "USAGE_STATE: blank = no ownership marker" in text_report

    mixed_question = _rec(
        type="assistant", uuid="mixed-question", timestamp="2026-01-01T00:00:03Z",
        message={**shared_message, "content": [{
            "type": "text", "text": "Before I answer, one question.",
        }, {
            "type": "tool_use", "id": "read-2", "name": "read",
            "input": {"file_path": "/tmp/private-read-path"},
        }, {
            "type": "tool_use", "id": "ask-2", "name": "AskUserQuestion",
            "input": {"questions": [{
                "question": "Which host?", "header": "Host",
                "options": [{"label": "A", "description": "The first host."}],
            }]},
        }]},
    )
    mixed_path = tmp_path / "ask-user-mixed.jsonl"
    mixed_path.write_text(json.dumps(mixed_question) + "\n", encoding="utf-8")
    mixed_rows = stats.build_call_rows(mixed_path, fmt="claude-code")
    prose_row = next(row for row in mixed_rows if row.kind != "qa")
    question_row = next(row for row in mixed_rows if row.kind == "qa")
    assert prose_row.tools_called == ["read"]
    assert question_row.tools_called == ["AskUserQuestion"]
    mixed_blocks = stats.build_blocks(mixed_rows)
    assert mixed_blocks[0].tool_call_counts == {"read": 1}
    assert mixed_blocks[-1].tool_call_counts == {"AskUserQuestion": 1}

    import csv
    import io

    csv_rows = list(csv.DictReader(io.StringIO(stats.render_detailed_csv(mixed_rows))))
    assert [row["tools_called"] for row in csv_rows] == ["read", "AskUserQuestion"]

    # The public marker keeps its name and means "not the usage owner" whatever
    # the source order: the owner is the first rendered NON-BOUNDARY row, so a
    # pre-owner boundary row is marked exactly like any later non-owner row.
    forward_csv = list(csv.DictReader(io.StringIO(stats.render_detailed_csv(rows))))
    assert "usage_duplicate" in forward_csv[0] and "usage_unowned" in forward_csv[0]
    assert [row["usage_duplicate"] for row in forward_csv] == ["True", "False"]
    assert [row["usage_unowned"] for row in forward_csv] == ["False", "False"]

    # Human-facing wording describes accounting ownership, not repeated
    # content: the boundary row renders before its owner and carries a
    # different body, so its USAGE_STATE cell says "non-owner" while the
    # owner row stays unmarked. Neither report defines the state as a repeat.
    detailed = stats.render_detailed_text(rows)
    boundary_line, owner_line = detailed.splitlines()[2:4]
    assert boundary_line.split()[2] == "qa"
    assert boundary_line.split()[3] == "non-owner"
    assert owner_line.split()[2] == "assistant_minor"
    assert "non-owner" not in owner_line and "unowned" not in owner_line
    assert (
        "USAGE_STATE: blank = no ownership marker; non-owner = another rendered row owns the "
        "usage; unowned = the message has usage but no rendered non-boundary owner"
    ) in detailed
    condensed = stats.render_condensed(blocks)
    assert "repeated rows" not in condensed
    assert "non-owner" in condensed
    assert "non-owner rows excluded: 1" in condensed
    assert "unowned rows excluded: 0" in condensed

    text_first = _rec(
        type="assistant", uuid="text-before-question", timestamp="2026-01-01T00:00:01Z",
        message={**shared_message, "content": [{"type": "text", "text": "Use host A."}]},
    )
    question_second = _rec(
        type="assistant", uuid="question-after-text", timestamp="2026-01-01T00:00:02Z",
        message={**shared_message, "content": [{
            "type": "tool_use", "id": "ask-3", "name": "AskUserQuestion",
            "input": {"questions": [{
                "question": "Which host?", "header": "Host",
                "options": [{"label": "A", "description": "The first host."}],
            }]},
        }]},
    )
    reversed_path = tmp_path / "ask-user-text-first.jsonl"
    reversed_path.write_text(
        "\n".join(json.dumps(record) for record in (text_first, question_second)) + "\n",
        encoding="utf-8",
    )
    reversed_rows = stats.build_call_rows(reversed_path, fmt="claude-code")
    assert [row.kind for row in reversed_rows] == ["assistant_minor", "qa"]
    assert reversed_rows[0].input_tokens == 12
    assert reversed_rows[0].usage_duplicate is False
    assert reversed_rows[1].input_tokens is None
    assert reversed_rows[1].usage_duplicate is True
    reversed_csv = list(csv.DictReader(io.StringIO(stats.render_detailed_csv(reversed_rows))))
    assert [row["usage_duplicate"] for row in reversed_csv] == ["False", "True"]
    assert [row["usage_unowned"] for row in reversed_csv] == ["False", "False"]


def test_ambiguous_claude_row_marker_keeps_usage_unknown(tmp_path):
    records = [
        _rec(
            type="assistant", uuid="reused-row", timestamp="2026-01-01T00:00:01Z",
            message={
                "role": "assistant", "id": "message-one", "model": "model-one",
                "usage": _usage(input_tokens=12),
                "content": [{"type": "text", "text": "First source row."}],
            },
        ),
        _rec(
            type="assistant", uuid="reused-row", timestamp="2026-01-01T00:00:02Z",
            message={
                "role": "assistant", "id": "message-two", "model": "model-two",
                "usage": _usage(input_tokens=20),
                "content": [{"type": "text", "text": "Second source row."}],
            },
        ),
    ]
    path = tmp_path / "ambiguous-claude-row-marker.jsonl"
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    rows = stats.build_call_rows(path, fmt="claude-code")

    assert len(rows) == 2
    assert [row.marker for row in rows] == ["reused-row", "reused-row"]
    assert all(row.input_tokens is None for row in rows)
    assert all(row.model is None for row in rows)


def test_claude_tool_names_survive_matching_discarded_sidechain_copy(tmp_path):
    from nyxloom.session_extract.usage_records import (
        ClaudeDedupeStats,
        iter_unique_claude_messages,
        iter_usage_records,
    )

    message = {
        "role": "assistant",
        "id": "same-message",
        "model": "claude-sonnet-5",
        "usage": _usage(),
        "content": [
            {"type": "text", "text": "I will inspect the file."},
            {
                "type": "tool_use", "id": "read-sidechain", "name": "read",
                "input": {"file_path": "/tmp/private-sidechain-path"},
            },
        ],
    }
    for flag_index, sidechain_flag in enumerate((True, "truthy-sidechain")):
        sidechain = _rec(
            type="assistant", uuid="same-row", timestamp="2026-01-01T00:00:04Z",
            isSidechain=sidechain_flag, message=message,
        )
        primary = {**sidechain, "isSidechain": False}
        for order_index, order in enumerate(((sidechain, primary), (primary, sidechain))):
            path = tmp_path / f"sidechain-copy-{flag_index}-{order_index}.jsonl"
            path.write_text(
                "\n".join(json.dumps(record) for record in order) + "\n",
                encoding="utf-8",
            )

            rows = stats.build_call_rows(path, fmt="claude-code")
            assert len(rows) == 1
            assert rows[0].marker == "same-row"
            assert rows[0].tools_called == ["read"]

            observations = list(iter_usage_records(path, "claude-code"))
            dedupe = ClaudeDedupeStats()
            list(iter_unique_claude_messages(
                observations, dedupe, collect_tool_names=True,
            ))
            primary_seq = next(
                row.source_seq for row in observations if not row.is_sidechain
            )
            assert dedupe.tool_names_by_source_seq[primary_seq] == ["read"]


def test_claude_tool_names_stay_aligned_after_corrupt_utf8_record(tmp_path):
    def tool_record(uuid, timestamp, text, name):
        return _rec(
            type="assistant", uuid=uuid, timestamp=timestamp,
            message={
                "role": "assistant", "model": "claude-sonnet-5", "usage": _usage(),
                "content": [
                    {"type": "text", "text": text},
                    {"type": "tool_use", "id": f"{uuid}-tool", "name": name, "input": {}},
                ],
            },
        )

    first = tool_record("first", "2026-01-01T00:00:00Z", "first answer", "read")
    corrupt = tool_record("corrupt", "2026-01-01T00:00:01Z", "corrupt answer", "wrong")
    second = tool_record("second", "2026-01-01T00:00:02Z", "second answer", "write")
    corrupt_line = json.dumps(corrupt).encode("utf-8").replace(
        b'"type": "assistant"', b'"type":\xff "assistant"', 1,
    )
    assert b"\xff" in corrupt_line
    path = tmp_path / "corrupt-utf8.jsonl"
    path.write_bytes(
        json.dumps(first).encode("utf-8") + b"\n" + corrupt_line + b"\n"
        + json.dumps(second).encode("utf-8") + b"\n"
    )

    rows = stats.build_call_rows(path, fmt="claude-code")

    assert [
        (row.marker, row.tools_called) for row in rows if row.tools_called
    ] == [("first", ["read"]), ("second", ["write"])]


def test_claude_adapter_skips_non_object_jsonl_records(tmp_path):
    def tool_record(uuid, timestamp, text, name):
        return _rec(
            type="assistant", uuid=uuid, timestamp=timestamp,
            message={
                "role": "assistant", "model": "claude-sonnet-5", "usage": _usage(),
                "content": [
                    {"type": "text", "text": text},
                    {"type": "tool_use", "id": f"{uuid}-tool", "name": name, "input": {}},
                ],
            },
        )

    first = tool_record("first", "2026-01-01T00:00:00Z", "first answer", "read")
    second = tool_record("second", "2026-01-01T00:00:02Z", "second answer", "write")
    path = tmp_path / "non-object.jsonl"
    path.write_text(
        "\n".join((json.dumps(first), "[]", json.dumps(second))) + "\n",
        encoding="utf-8",
    )

    rows = stats.build_call_rows(path, fmt="claude-code")

    assert [
        (row.marker, row.tools_called) for row in rows if row.tools_called
    ] == [("first", ["read"]), ("second", ["write"])]


def test_condensed_marks_duplicate_only_response_as_a_copy_not_a_zero_answer(tmp_path):
    message = {
        "role": "assistant",
        "id": "shared-answer",
        "model": "claude-sonnet-5",
        "usage": _usage(input_tokens=12, output_tokens=7),
        "content": [{"type": "text", "text": "The first answer."}],
    }
    records = [
        _rec(
            type="user", uuid="first-prompt", timestamp="2026-01-01T00:00:00Z",
            message={"role": "user", "content": "First ask."},
        ),
        _rec(
            type="assistant", uuid="first-answer", timestamp="2026-01-01T00:00:01Z",
            message=message,
        ),
        _rec(
            type="user", uuid="second-prompt", timestamp="2026-01-01T00:00:02Z",
            message={"role": "user", "content": "Second ask."},
        ),
        _rec(
            type="assistant", uuid="second-copy", timestamp="2026-01-01T00:00:03Z",
            message=message,
        ),
    ]
    path = tmp_path / "duplicate-only-block.jsonl"
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    rows = stats.build_call_rows(path, fmt="claude-code")
    assert next(row for row in rows if row.marker == "second-copy").usage_duplicate
    blocks = stats.build_blocks(rows)
    assert len(blocks) == 2
    assert blocks[1].has_response is False
    assert blocks[1].n_duplicate_rows == 1

    condensed = stats.render_condensed(blocks)
    second_line = next(line for line in condensed.splitlines() if "Second ask." in line)
    fields = second_line.partition("Second ask.")[0].split()
    assert fields[3:5] == ["0", "1"]  # zero unique calls, one non-owner usage row
    assert fields[8:13] == ["—"] * 5  # no measured zero response is printed
    assert "duplicates" not in condensed
    assert "repeated rows" not in condensed
    assert "non-owner" in condensed
    assert "non-owner rows excluded: 1" in condensed


def test_elapsed_since_prev_tracks_real_gaps(tmp_path):
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    a1 = next(r for r in rows if r.marker == "a1")
    assert a1.elapsed_since_prev_s == 5.0  # u1 at :00, a1 at :05


def test_context_size_sums_the_three_usage_components(tmp_path):
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    a1 = next(r for r in rows if r.marker == "a1")
    assert a1.context_size == a1.input_tokens + a1.cache_creation_tokens + a1.cache_read_tokens


def test_profile_running_words_matches_what_select_would_keep(tmp_path):
    from nyxloom.session_extract import classifier
    from nyxloom.session_extract.adapters import claude_code
    from nyxloom.session_extract.config import ExtractConfig
    from nyxloom.session_extract.select import select

    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)

    events = claude_code.parse(fp, str(fp), ExtractConfig())
    classifier.score_events(events)
    kept = select(events, ExtractConfig())

    # The oldest kept event has accumulated the full backward-walk count.
    # Lifecycle marker labels count toward the budget too.
    default_total = sum(len(e.text.split()) for e in kept)
    first_kept_row = next(r for r in rows if r.profile_running_words.get("operator-review") is not None)
    assert first_kept_row.profile_running_words["operator-review"] == default_total


def test_build_blocks_groups_by_prompt_boundary_and_flags_real_compaction(tmp_path):
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)

    # u1 opens block 1 (a1 + a2's tool-result-only turn folds in as
    # agent-induced calls); the compact_boundary opens its own block; u3
    # opens the final block.
    assert blocks[0].trigger_kind == "operator"
    assert blocks[0].trigger_text_preview.startswith("please look into")
    assert blocks[0].has_response
    assert "Bash" in blocks[0].tool_call_counts

    lifecycle_block = next(b for b in blocks if b.contains_real_lifecycle_marker)
    # A real compaction is coalesced into its own kind="compaction" block
    # (see build_blocks's _coalesce_compaction_clusters), not left as an
    # ordinary "lifecycle"-kind block.
    assert lifecycle_block.trigger_kind == "compaction"
    assert lifecycle_block.compact_trigger == "auto"
    assert lifecycle_block.compact_pre_tokens == 900000
    assert lifecycle_block.compact_post_tokens == 12000
    assert lifecycle_block.compact_duration_ms == 150000

    assert blocks[-1].trigger_text_preview.startswith("great, what's next")


def test_build_blocks_first_response_carries_its_own_tokens_not_a_sum(tmp_path):
    # The boundary row (u1) itself never carries usage in any format
    # (confirmed against real data, see Block's own docstring) -- the
    # cache-warmth signal lives on the FIRST REAL RESPONSE (a1) instead,
    # and must NOT be folded into the trailing aggregate (which here is
    # only a2, since a1 IS the first response).
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)

    a1 = next(r for r in rows if r.marker == "a1")
    a2 = next(r for r in rows if r.marker == "a2")
    block = blocks[0]
    assert block.trigger_marker == "u1"
    assert block.has_response is True
    assert block.first_response_cache_creation_tokens == a1.cache_creation_tokens
    # a2's real usage (cache_read=5000) shows up only in the trailing sum,
    # never folded into the first response's own fields.
    assert block.sum_cache_read_tokens == a2.cache_read_tokens


def test_build_blocks_first_response_timestamp_is_the_first_responses_own_ts(tmp_path):
    # 2026-09-10, second round of operator feedback: "a row's elapsed time is
    # from its first call's start to its last call's return" -- corrects the
    # first cut's elapsed_since_prev_block_s (gap to the PREVIOUS block's
    # trigger, which mixes in operator think-time). first_response_timestamp
    # is what render_condensed now uses to compute each printed row's own
    # span (trigger -> first_response for the numbered row, first_response
    # -> end_ts for the trailing ↳agents row).
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)
    a1 = next(r for r in rows if r.marker == "a1")
    assert blocks[0].first_response_timestamp == a1.timestamp
    # A block with no real response at all carries no first_response_timestamp.
    assert blocks[-1].first_response_timestamp == ""


def test_render_detailed_csv_has_a_header_and_one_row_per_call(tmp_path):
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    csv_text = stats.render_detailed_csv(rows)
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("marker,timestamp")
    assert len(lines) == 1 + len(rows)


def test_render_condensed_shows_a_typed_compaction_row(tmp_path):
    # 2026-09-10, second round of operator feedback: a real compaction is an
    # ordinary numbered ROW (kind="compaction"), not a separate divider line
    # -- the type/stats move into the bracketed trigger-text field instead.
    fp = _write_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)
    text = stats.render_condensed(blocks)
    assert "=====" not in text  # no more divider chrome
    assert " compaction " in text  # the kind column
    # The fixture's compactMetadata.trigger is "auto" -> "Auto" label.
    assert "[Auto, LLM-Endpoint, 900,000→12,000 tok, 150.0s]" in text
    assert str(len(blocks)) + " blocks total" in text


def test_render_condensed_suppresses_uncoalesced_lifecycle_marker_rows():
    # render_condensed's OWN suppression only ever sees kind=="lifecycle" --
    # a REAL compaction never reaches it that way (build_blocks's
    # _coalesce_compaction_clusters already relabels it kind="compaction"
    # before render_condensed runs); this test exercises render_condensed in
    # isolation, feeding it raw lifecycle-kind blocks directly, the shape
    # it would see for the "no real member in this run" edge case
    # _coalesce_compaction_clusters deliberately leaves untouched.
    from nyxloom.session_extract.stats import Block

    real = Block(
        trigger_marker="lc1", trigger_kind="lifecycle", trigger_text_preview="[compact boundary]",
        trigger_timestamp="2026-01-01T00:00:00Z",
        has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
        first_response_timestamp="", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=0,
        contains_real_lifecycle_marker=True, compact_trigger="manual",
        compact_pre_tokens=500000, compact_post_tokens=10000, compact_duration_ms=100000,
    )
    summary = Block(
        trigger_marker="lcs1", trigger_kind="lifecycle", trigger_text_preview="[compact summary]",
        trigger_timestamp="2026-01-01T00:00:01Z",
        has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
        first_response_timestamp="", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=0,
        contains_real_lifecycle_marker=False,
    )
    text = stats.render_condensed([real, summary])
    assert "[compact boundary]" not in text
    assert "[compact summary]" not in text
    assert "0 rows shown, 2 blocks total" in text


def test_render_condensed_suppresses_bare_compact_dispatch_rows():
    from nyxloom.session_extract.stats import Block

    real_ask = Block(
        trigger_marker="op1", trigger_kind="operator", trigger_text_preview="give me a compaction prompt",
        trigger_timestamp="2026-01-01T00:00:00Z",
        has_response=True, first_response_input_tokens=1, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=1,
        first_response_timestamp="2026-01-01T00:00:05Z", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=1,
        contains_real_lifecycle_marker=False,
    )
    dispatch = Block(
        trigger_marker="op2", trigger_kind="operator", trigger_text_preview="/compact KEEP: exact per-package state",
        trigger_timestamp="2026-01-01T00:00:01Z",
        has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
        first_response_timestamp="", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=0,
        contains_real_lifecycle_marker=False,
    )
    text = stats.render_condensed([real_ask, dispatch])
    assert "give me a compaction prompt" in text
    assert "/compact KEEP" not in text
    assert "1 rows shown, 2 blocks total" in text


def test_render_condensed_shows_first_response_and_trailing_rows_separately():
    from nyxloom.session_extract.stats import Block

    block = Block(
        trigger_marker="op1", trigger_kind="operator", trigger_text_preview="do the thing",
        trigger_timestamp="2026-01-01T00:00:00Z",
        has_response=True, first_response_input_tokens=5, first_response_cache_creation_tokens=100,
        first_response_cache_read_tokens=200000, first_response_output_tokens=0,
        first_response_context_size=200105, first_response_timestamp="2026-01-01T00:00:05Z",
        start_ts="", end_ts="2026-01-01T00:01:00Z",
        n_trailing_calls=3, n_checkpoints=1, n_minor_updates=2,
        tool_call_counts={"Bash": 5, "Edit": 2},
        sum_input_tokens=10, sum_cache_creation_tokens=5000, sum_cache_read_tokens=1000,
        sum_output_tokens=900, sum_cost_usd=0.0, peak_context_size=210000,
        contains_real_lifecycle_marker=False,
    )
    text = stats.render_condensed([block])
    lines = [line for line in text.splitlines() if line.strip()]
    trigger_line = next(line for line in lines if "do the thing" in line)
    agent_line = next(line for line in lines if "↳agents" in line)
    # The first response's own high cache_read (200000) must appear on ITS
    # row -- this is the actual cache-warmth signal for the operator's
    # prompt -- not summed with the trailing aggregate's much smaller
    # cache_read (1000).
    assert "200000" in trigger_line
    assert "1000" in agent_line and "200000" not in agent_line
    assert "Bash×5" in agent_line


def test_render_condensed_numbers_the_agents_row_too_and_stays_sequential():
    # Operator feedback (2026-09-10): an unnumbered `↳agents` row made it
    # impossible to reference it directly -- every PRINTED row (trigger AND
    # ↳agents) gets its own # now, counting up across both, not one number
    # per block.
    from nyxloom.session_extract.stats import Block

    def _block(marker, preview, n_trailing):
        return Block(
            trigger_marker=marker, trigger_kind="operator", trigger_text_preview=preview,
            trigger_timestamp="2026-01-01T00:00:00Z",
            has_response=True, first_response_input_tokens=1, first_response_cache_creation_tokens=0,
            first_response_cache_read_tokens=0, first_response_output_tokens=0,
            first_response_context_size=1, first_response_timestamp="2026-01-01T00:00:05Z",
            start_ts="", end_ts="2026-01-01T00:01:00Z",
            n_trailing_calls=n_trailing, n_checkpoints=0, n_minor_updates=0,
            tool_call_counts={"Bash": 1} if n_trailing else {},
            sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
            sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=1,
            contains_real_lifecycle_marker=False,
        )

    blocks = [_block("op1", "first ask", n_trailing=2), _block("op2", "second ask", n_trailing=0)]
    text = stats.render_condensed(blocks)
    lines = [line for line in text.splitlines() if line.strip()]
    first_line = next(line for line in lines if "first ask" in line)
    agent_line = next(line for line in lines if "↳agents" in line)
    second_line = next(line for line in lines if "second ask" in line)
    assert first_line.strip().startswith("1 ")
    assert agent_line.strip().startswith("2 ")
    assert second_line.strip().startswith("3 ")


def test_render_condensed_no_cost_column():
    from nyxloom.session_extract.stats import Block

    block = Block(
        trigger_marker="op1", trigger_kind="operator", trigger_text_preview="hi",
        trigger_timestamp="2026-01-01T00:00:00Z",
        has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
        first_response_timestamp="", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=1.2345, peak_context_size=0,
        contains_real_lifecycle_marker=False,
    )
    text = stats.render_condensed([block])
    assert "cost" not in text.lower()
    assert "1.2345" not in text


def _write_compaction_recovery_fixture(tmp_path: Path) -> Path:
    # Reproduces the exact real-data pattern found in the dstdns 8ebff140
    # replay (2026-09-10, second round of operator feedback): a raw-typed
    # `/compact ...` dispatch (kind=operator, since it's not wrapped in
    # Claude Code's own <command-name> harness tag), immediately followed by
    # the real `[compact boundary]` system record and a `[compact summary]`
    # synthetic one -- THREE back-to-back near-content-free boundary rows --
    # and only THEN the real post-compaction recovery work. The first cut of
    # this view suppressed every lifecycle-triggered block outright, which
    # silently dropped that recovery work (a3/a4 below) from the rendered
    # output entirely, not just the three boundary markers.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user", "content": "give me a compaction prompt"}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:00:05Z",
             message={"role": "assistant", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=900000), "content": [{"type": "text", "text": "Here it is."}]}),
        _rec(type="user", uuid="u_dispatch", timestamp="2026-01-01T00:00:06Z",
             message={"role": "user", "content": "/compact KEEP: exact per-package state"}),
        _rec(type="assistant", uuid="a1-cluster-copy", timestamp="2026-01-01T00:00:07Z",
             message={"role": "assistant", "id": "message-a1", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=900000),
                       "content": [{"type": "text", "text": "Repeated before compaction."}]}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1", timestamp="2026-01-01T00:00:10Z",
             compactMetadata={"trigger": "manual", "preTokens": 500000, "postTokens": 10000, "durationMs": 100000}),
        _rec(type="user", uuid="lcs1", timestamp="2026-01-01T00:00:11Z", isCompactSummary=True,
             message={"role": "user", "content": "Summary of prior work."}),
        _rec(type="assistant", uuid="a3", timestamp="2026-01-01T00:00:15Z",
             message={"role": "assistant", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=40000), "content": [{"type": "text", "text": "Resuming work."}]}),
        _rec(type="assistant", uuid="a4", timestamp="2026-01-01T00:00:20Z",
             message={"role": "assistant", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=45000), "content": [
                           {"type": "text", "text": "Continuing."},
                           {"type": "tool_use", "id": "tu2", "name": "Bash", "input": {"command": "git status"}},
                       ]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:00:25Z",
             message={"role": "user", "content": "what's next?"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_coalesce_compaction_cluster_keeps_the_real_post_compaction_work_visible(tmp_path):
    fp = _write_compaction_recovery_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)
    a3 = next(r for r in rows if r.marker == "a3")
    a4 = next(r for r in rows if r.marker == "a4")
    repeated = next(r for r in rows if r.marker == "a1-cluster-copy")
    assert repeated.usage_duplicate

    # u1 ("give me a compaction prompt"), the merged compaction cluster
    # (u_dispatch + lc1 + lcs1), and u2 -- three blocks, not five: the run
    # of three back-to-back boundary-only records collapses into one.
    assert len(blocks) == 3
    compaction = blocks[1]
    assert compaction.trigger_kind == "compaction"
    assert compaction.contains_real_lifecycle_marker is True
    # Earliest timestamp in the cluster (the raw dispatch), not the system
    # record's own (later) timestamp -- closest to "when did the operator
    # actually trigger this."
    assert compaction.trigger_timestamp == "2026-01-01T00:00:06Z"
    assert compaction.compact_trigger == "manual"
    assert compaction.compact_pre_tokens == 500000
    assert compaction.compact_post_tokens == 10000
    # The real post-compaction work (a3/a4) is NOT dropped -- it's the
    # merged block's own first_response/trailing content, inherited from
    # the run's LAST member (lcs1's own block), exactly as if lcs1 itself
    # had opened this block.
    assert compaction.has_response is True
    assert compaction.first_response_cache_read_tokens == a3.cache_read_tokens
    assert compaction.n_trailing_calls == 1
    assert compaction.sum_cache_read_tokens == a4.cache_read_tokens
    assert compaction.n_duplicate_rows == 1

    text = stats.render_condensed(blocks)
    assert "[Steered, LLM-Endpoint, 500,000→10,000 tok, 100.0s]" in text
    # The recovered work is visible in the rendered table, not silently
    # absorbed into a suppressed block's totals.
    assert "40000" in text
    assert "45000" in text
    assert "Bash×1" in text
    assert "non-owner rows excluded: 1" in text


def _write_auto_compaction_swallowed_ask_fixture(tmp_path: Path) -> Path:
    # Real dstdns shape (2026-09-11, operator direction): an ORDINARY
    # multi-part ask ("check if you have in your standing guidelines...")
    # with ZERO response before an AUTO compaction fires -- unlike the
    # fixture above, u1 is NOT itself a `/compact` dispatch, it is a real
    # instruction that just happened to land right as the context limit hit.
    # The compact boundary/summary follow immediately, then the real work
    # that directly acts on u1's own ask.
    records = [
        _rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
             message={"role": "user",
                      "content": "check if you have in your standing guidelines..."}),
        _rec(type="system", subtype="compact_boundary", uuid="lc1", timestamp="2026-01-01T00:02:48Z",
             compactMetadata={"trigger": "auto", "preTokens": 628386, "postTokens": 10301,
                               "durationMs": 168091}),
        _rec(type="user", uuid="lcs1", timestamp="2026-01-01T00:02:49Z", isCompactSummary=True,
             message={"role": "user", "content": "Summary of prior work."}),
        _rec(type="assistant", uuid="a1", timestamp="2026-01-01T00:02:52Z",
             message={"role": "assistant", "model": "claude-sonnet-5",
                       "usage": _usage(cache_read=48255),
                       "content": [{"type": "text",
                                     "text": "Let me check current state directly."}]}),
        _rec(type="user", uuid="u2", timestamp="2026-01-01T00:05:00Z",
             message={"role": "user", "content": "great, what's next"}),
    ]
    fp = tmp_path / "session.jsonl"
    fp.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return fp


def test_auto_compaction_swallowed_ask_attributes_real_response_to_the_real_trigger(tmp_path):
    fp = _write_auto_compaction_swallowed_ask_fixture(tmp_path)
    rows = stats.build_call_rows(fp)
    blocks = stats.build_blocks(rows)
    a1 = next(r for r in rows if r.marker == "a1")

    # u1 is fully absorbed into the merged block -- two blocks, not three:
    # the ordinary zero-response ask, and the compaction cluster that
    # follows it, collapse into one.
    assert len(blocks) == 2
    merged = blocks[0]
    # The real trigger is u1's own kind/text, NOT "compaction" -- that is
    # what actually influenced the session; the compaction is real cost,
    # folded in as a suffix rather than replacing the identity.
    assert merged.trigger_kind == "operator"
    assert merged.trigger_text_preview.startswith("check if you have in your standing guidelines")
    assert "[Auto, LLM-Endpoint, 628,386→10,301 tok, 168.1s]" in merged.trigger_text_preview
    assert merged.trigger_timestamp == "2026-01-01T00:00:00Z"
    assert merged.contains_real_lifecycle_marker is True
    assert merged.compact_trigger == "auto"
    assert merged.compact_pre_tokens == 628386
    assert merged.compact_post_tokens == 10301
    # No zero-value row anywhere -- the real response's own tokens are
    # right there on the SAME row the operator's ask is labeled on.
    assert merged.has_response is True
    assert merged.first_response_cache_read_tokens == a1.cache_read_tokens

    assert blocks[1].trigger_text_preview.startswith("great, what's next")

    text = stats.render_condensed(blocks)
    # A single row carries both the real ask and the real compaction cost --
    # no separate zero-stat row exists to be misread as "dropped."
    assert "check if you have in your standing guidelines" in text
    assert "[Auto, LLM-Endpoint, 628,386→10,301 tok, 168.1s]" in text
    assert text.count("check if you have in your standing guidelines") == 1


def test_coalesce_compaction_clusters_leaves_a_run_with_no_real_member_untouched():
    # _coalesce_compaction_clusters's own docstring: a lifecycle-kind
    # cluster run where NEITHER member carries a real compaction "shouldn't
    # normally happen, but not assumed away" -- left block-for-block, not
    # merged into a synthetic kind="compaction" block.
    from nyxloom.session_extract.stats import Block

    def _lifecycle_block(marker, preview, ts):
        return Block(
            trigger_marker=marker, trigger_kind="lifecycle", trigger_text_preview=preview,
            trigger_timestamp=ts,
            has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
            first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
            first_response_timestamp="", start_ts="", end_ts="",
            n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
            sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
            sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=0,
            contains_real_lifecycle_marker=False,
        )

    b1 = _lifecycle_block("lc1", "[compact boundary]", "2026-01-01T00:00:00Z")
    b2 = _lifecycle_block("lc2", "[compact summary]", "2026-01-01T00:00:01Z")
    assert stats._coalesce_compaction_clusters([b1, b2]) == [b1, b2]


def test_fmt_elapsed_formats_hours_and_minutes_branches():
    assert stats._fmt_elapsed(None) == ""
    assert stats._fmt_elapsed(45) == "45s"
    assert stats._fmt_elapsed(125) == "2m05s"
    assert stats._fmt_elapsed(3725) == "1h02m"


def _minimal_block(**overrides):
    from nyxloom.session_extract.stats import Block

    base = dict(
        trigger_marker="op1", trigger_kind="operator", trigger_text_preview="x",
        trigger_timestamp="2026-01-01T00:00:00Z",
        has_response=False, first_response_input_tokens=0, first_response_cache_creation_tokens=0,
        first_response_cache_read_tokens=0, first_response_output_tokens=0, first_response_context_size=0,
        first_response_timestamp="", start_ts="", end_ts="",
        n_trailing_calls=0, n_checkpoints=0, n_minor_updates=0, tool_call_counts={},
        sum_input_tokens=0, sum_cache_creation_tokens=0, sum_cache_read_tokens=0,
        sum_output_tokens=0, sum_cost_usd=0.0, peak_context_size=0,
        contains_real_lifecycle_marker=False,
    )
    base.update(overrides)
    return Block(**base)


def test_compaction_label_falls_back_to_the_raw_trigger_for_an_unrecognized_value():
    # _COMPACT_LABEL only maps "auto"/"manual" -- an unrecognized value
    # (a future compactMetadata.trigger this package hasn't seen) must show
    # ITS OWN text, not silently collapse to the same "unknown" string a
    # genuinely absent trigger gets.
    b = _minimal_block(compact_trigger="some-new-trigger-kind")
    assert stats._compaction_label(b) == "[some-new-trigger-kind, LLM-Endpoint]"


def test_compaction_label_unknown_when_trigger_is_absent():
    b = _minimal_block(compact_trigger=None)
    assert stats._compaction_label(b) == "[unknown, LLM-Endpoint]"


def test_compaction_label_omits_detail_when_only_one_token_count_is_present():
    # Both pre AND post are required for the detail clause -- a real
    # compactMetadata always carries both together, but this guards against
    # a partial/malformed record silently rendering a nonsense detail.
    b = _minimal_block(compact_trigger="auto", compact_pre_tokens=500000, compact_post_tokens=None)
    assert stats._compaction_label(b) == "[Auto, LLM-Endpoint]"
    b2 = _minimal_block(compact_trigger="auto", compact_pre_tokens=None, compact_post_tokens=10000)
    assert stats._compaction_label(b2) == "[Auto, LLM-Endpoint]"


def test_compaction_label_does_not_invent_missing_duration():
    b = _minimal_block(
        compact_trigger="auto", compact_pre_tokens=500000,
        compact_post_tokens=10000, compact_duration_ms=None,
    )
    assert stats._compaction_label(b) == "[Auto, LLM-Endpoint, 500,000→10,000 tok]"
    assert "0.0s" not in stats._compaction_label(b)


def test_row_duration_s_is_none_when_either_timestamp_is_unparseable():
    assert stats._row_duration_s("2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z") == 60.0
    assert stats._row_duration_s("", "2026-01-01T00:01:00Z") is None
    assert stats._row_duration_s("2026-01-01T00:00:00Z", "") is None
    assert stats._row_duration_s("", "") is None


def test_build_blocks_on_an_empty_row_list_returns_no_blocks():
    assert stats.build_blocks([]) == []


def test_raw_scan_skips_blank_and_malformed_lines(tmp_path):
    fp = tmp_path / "session.jsonl"
    fp.write_text(
        "\n   \nnot json at all\n"
        + json.dumps(_rec(type="user", uuid="u1", timestamp="2026-01-01T00:00:00Z",
                           message={"role": "user", "content": "hi"}))
        + "\n",
        encoding="utf-8",
    )
    rows = stats.build_call_rows(fp)
    assert [r.marker for r in rows] == ["u1"]


def test_simulate_profile_agrees_with_select_across_checkpoint_and_length_branches():
    # Drives _simulate_profile's checkpoint-limit break and long-comment
    # branch directly via hand-built events (precise control over score/
    # length), cross-checked against the real select() it duplicates.
    from nyxloom.session_extract.config import ExtractConfig
    from nyxloom.session_extract.events import EventKind, NormalizedEvent
    from nyxloom.session_extract.select import select

    ts = "2026-01-01T00:00:00Z"
    events = [
        NormalizedEvent(-1, "too_old", ts, EventKind.ASSISTANT_TEXT, "checkpoint too old", checkpoint_score=5.0),
        NormalizedEvent(0, "cp0", ts, EventKind.ASSISTANT_TEXT, "checkpoint zero", checkpoint_score=5.0),
        NormalizedEvent(1, "long1", ts, EventKind.ASSISTANT_TEXT, "x " * 100, checkpoint_score=0.0),
        NormalizedEvent(2, "cp2", ts, EventKind.ASSISTANT_TEXT, "checkpoint two", checkpoint_score=5.0),
        NormalizedEvent(3, "cp3", ts, EventKind.ASSISTANT_TEXT, "checkpoint three", checkpoint_score=5.0),
    ]
    config = ExtractConfig(max_checkpoints=3, long_comment_chars=10)

    running = stats._simulate_profile(events, config)
    kept = select(events, config)
    kept_total = sum(len(e.text.split()) for e in kept if e.kind is not EventKind.LIFECYCLE_MARKER)

    # max_checkpoints=3 walks past long1 (clears long_comment_chars=10, so
    # it survives on length alone) on the way to cp0, the 3rd checkpoint,
    # where the walk finally stops -- too_old (the 4th checkpoint) must
    # never appear.
    assert "long1" in running
    assert "too_old" not in running
    assert running["cp0"] == kept_total


def test_profile_simulation_obeys_epoch_selection():
    from nyxloom.session_extract.config import PROFILES
    from nyxloom.session_extract.events import EventKind, NormalizedEvent

    events = [
        NormalizedEvent(0, "old", "2026-01-01T00:00:00Z", EventKind.OPERATOR_TEXT,
                        "old epoch content", meta={"epoch": "1"}),
        NormalizedEvent(1, "new", "2026-01-01T00:00:01Z", EventKind.OPERATOR_TEXT,
                        "new epoch content", meta={"epoch": "2"}),
    ]

    review = stats._simulate_profile(events, PROFILES["operator-review"])
    all_content = stats._simulate_profile(events, PROFILES["all"])

    assert "old" not in review and review["new"] == 3
    assert all_content["old"] == 6 and all_content["new"] == 3


def test_profile_simulation_counts_lifecycle_words_before_hitting_word_limit():
    from nyxloom.session_extract.config import ExtractConfig
    from nyxloom.session_extract.events import EventKind, NormalizedEvent
    from nyxloom.session_extract.select import select

    ts = "2026-01-01T00:00:00Z"
    events = [
        NormalizedEvent(0, "old", ts, EventKind.OPERATOR_TEXT, "old words"),
        NormalizedEvent(1, "compact", ts, EventKind.LIFECYCLE_MARKER, "[compact boundary]"),
        NormalizedEvent(2, "new", ts, EventKind.OPERATOR_TEXT, "new words"),
    ]
    config = ExtractConfig(max_checkpoints=-1, max_words=3)

    running = stats._simulate_profile(events, config)
    kept = select(events, config)

    assert "old" not in running
    assert {event.marker for event in kept} == {"compact", "new"}
    assert running["compact"] == sum(len(event.text.split()) for event in kept)


def test_unsupported_format_raises_not_implemented(tmp_path):
    # codex/opencode are now both supported (see test_session_extract_stats_codex.py
    # and test_session_extract_stats_opencode.py) -- this exercises the
    # still-unsupported-format branch with an explicit fmt override, since
    # every REAL adapter this package ships is now wired up.
    fp = tmp_path / "session.jsonl"
    fp.write_text(json.dumps({"foo": "bar"}) + "\n", encoding="utf-8")
    try:
        stats.build_call_rows(fp, fmt="some-future-cli")
        assert False, "expected NotImplementedError"
    except NotImplementedError as e:
        assert "some-future-cli" in str(e)
