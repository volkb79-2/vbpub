"""orca test for ``agctl.state`` — the closed session-state vocabulary (AGC-25).

The tests are the contract: every refusal here is a way a reader could otherwise be handed a
wrong answer (an unknown that looks like a default, a quotation that looks like a claim, a
phase that was invented rather than declared).
"""

from __future__ import annotations

import pytest

from agctl import state


def test_every_declared_phase_renders_and_round_trips() -> None:
    for phase in state.PHASES:
        word = state.SessionState(session="vbpub-agctl", phase=phase, next="gate 574ce621f")
        line = word.render(at="2026-12-14T13:20:00Z")
        assert line == (
            f'STATE session=vbpub-agctl at=2026-12-14T13:20:00Z phase={phase} next="gate 574ce621f"'
        )
        parsed = state.parse(line)
        assert (parsed.session, parsed.phase, parsed.next) == (
            word.session,
            word.phase,
            word.next,
        )
        assert parsed.at == "2026-12-14T13:20:00Z"


def test_an_invented_phase_is_refused_by_name_with_the_closed_set() -> None:
    with pytest.raises(state.StateError) as refused:
        state.SessionState(session="s", phase="WAITING-ON-OPS")
    assert "not in the closed set" in str(refused.value)
    assert "AT-BOUNDARY" in str(refused.value)


def test_next_over_the_limit_is_refused_rather_than_truncated() -> None:
    with pytest.raises(state.StateError) as refused:
        state.SessionState(session="s", phase="CONVERGING", next="x" * (state.NEXT_LIMIT + 1))
    assert str(state.NEXT_LIMIT) in str(refused.value)
    state.SessionState(session="s", phase="CONVERGING", next="x" * state.NEXT_LIMIT)  # exactly at it


def test_a_quote_in_next_is_refused_because_consumers_split_on_it() -> None:
    with pytest.raises(state.StateError) as refused:
        state.SessionState(session="s", phase="CONVERGING", next='say "done"')
    assert "double quote" in str(refused.value)


def test_a_session_id_with_whitespace_or_a_quote_is_refused() -> None:
    for bad in ("two words", "", 'a"b'):
        with pytest.raises(state.StateError):
            state.SessionState(session=bad, phase="CONVERGING")


def test_a_non_utc_at_is_refused_so_no_reader_has_to_guess_a_zone() -> None:
    word = state.SessionState(session="s", phase="CONVERGING")
    with pytest.raises(state.StateError) as refused:
        word.render(at="2026-12-14 13:20:00")
    assert "UTC instant" in str(refused.value)
    word.render(at="2026-12-14T13:20:00+00:00")  # the Python-naive-UTC shape is accepted


def test_a_missing_at_renders_the_current_utc_instant() -> None:
    rendered = state.SessionState(session="s", phase="CONVERGING", next="n").render()
    assert state.parse(rendered).at is not None
    assert rendered.split()[2].startswith("at=20")


def test_last_state_line_ignores_a_quoted_earlier_tag() -> None:
    transcript = "\n".join(
        (
            "it printed `STATE session=a at=2026-12-14T01:00:00Z phase=CONVERGING next=\"x\"`",
            "STATE session=a at=2026-12-14T02:00:00Z phase=AT-BOUNDARY next=\"\"",
            "done",
        )
    )
    claimed = state.read_transcript(transcript)
    assert claimed is not None and claimed.phase == "AT-BOUNDARY"


def test_a_prefix_in_the_middle_of_a_line_is_not_a_state_line() -> None:
    assert state.last_state_line("note: STATE session=x phase=AT-BOUNDARY") is None


def test_no_state_line_reads_as_none_never_as_a_default_phase() -> None:
    assert state.read_transcript("no tags here at all") is None


def test_parse_refuses_a_line_without_the_prefix_instead_of_inventing_empty_state() -> None:
    with pytest.raises(state.StateError) as refused:
        state.parse('session=s at=2026-12-14T13:20:00Z phase=CONVERGING next=""')
    assert "not a state line" in str(refused.value)


def test_parse_refuses_a_line_missing_its_required_fields() -> None:
    with pytest.raises(state.StateError) as refused:
        state.parse('STATE at=2026-12-14T13:20:00Z phase=CONVERGING next=""')
    assert "session" in str(refused.value)
    with pytest.raises(state.StateError) as refused:
        state.parse('STATE session=s at=2026-12-14T13:20:00Z next=""')
    assert "phase" in str(refused.value)


def test_a_line_without_next_parses_with_an_empty_next() -> None:
    # An older writer may emit no `next=` at all. That is an absent field, not a missing
    # requirement: the line still says which session is in which phase.
    parsed = state.parse("STATE session=s at=2026-12-14T13:20:00Z phase=CONVERGING")
    assert parsed.next == ""
    assert parsed.phase == "CONVERGING"


def test_phase_hint_names_every_phase_exactly_once() -> None:
    hint = state.phase_hint()
    for phase in state.PHASES:
        assert hint.count(phase) == 1


def test_the_session_field_never_matches_inside_next_prose() -> None:
    # A `next="session=x"` must not be read as the session field: the match is word-anchored.
    parsed = state.parse(
        'STATE session=real at=2026-12-14T13:20:00Z phase=CONVERGING next="session=fake"'
    )
    assert parsed.session == "real"
    assert parsed.next == "session=fake"


def test_the_two_reader_questions_come_from_the_closed_set() -> None:
    assert state.SessionState("s", "READY-FOR-COMPACT").compacts_cheaply is True
    assert state.SessionState("s", "AT-BOUNDARY").compacts_cheaply is False  # no handover claimed
    assert state.SessionState("s", "AWAITING-DECISION").awaits_human is True
    assert state.SessionState("s", "BLOCKED").awaits_human is True
    assert state.SessionState("s", "IMPLEMENTING").awaits_human is False


def test_a_newline_inside_next_is_refused_because_the_claim_is_one_line():
    # The claim IS the last line: a newline would split it and a whole-line reader
    # would keep only the half that starts with the prefix.
    with pytest.raises(state.StateError, match="one line"):
        state.SessionState(session="s", phase="CONVERGING", next="first\nsecond")


def test_a_whitespace_session_id_is_refused_by_the_shape_check():
    # The renderer's own guard fires first: whitespace would split the session= field.
    with pytest.raises(state.StateError, match="free of whitespace and quotes"):
        state.SessionState(session="has space", phase="CONVERGING")


def test_last_claim_skips_a_truncated_tail_and_finds_the_last_complete_one():
    text = (
        'STATE session=s at=2026-12-14T00:00:00Z phase=CONVERGING next="one"\n'
        'STATE session=s at=2026-12-14T00:01:00Z phase=AT-BOUNDARY next="two"\n'
        'STATE session=s at=2026-12-14T0'
    )
    claim = state.last_claim(text)
    assert claim is not None and claim.phase == "AT-BOUNDARY"


def test_last_claim_is_none_when_no_line_parses():
    assert state.last_claim("nonsense\nSTATE session=s\n") is None
