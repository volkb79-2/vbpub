"""Packaged prompt blocks and composition: provenance, byte fidelity and the refusal matrix."""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl.config import ConfigError
from agctl.controller import templates

REPO = Path(__file__).resolve().parents[2]
SCRIPT_SOURCES = {
    "brief-template": "BRIEF-TEMPLATE.md",
    "rules": "rules.md",
    "implementer-prompt-rules": "implementer-prompt-rules.md",
    "review-prompt-rules": "review-prompt-rules.md",
    "series-review-prompt-rules": "series-review-prompt-rules.md",
    "implementer-yield-block": "implementer-yield-block.md",
    "implementer-successor-block": "implementer-successor-block.md",
    "implementer-run-and-selfcheck-block": "implementer-run-and-selfcheck-block.md",
    "continue-empty-completion": "continue-empty-completion.md",
    "sonnet-continuation-preamble": "sonnet-continuation-preamble.md",
    "backlog-burn-generic": "backlog-burn-generic.md",
    "finisher-generic": "finisher-generic.md",
    "finisher-audit": "finisher-audit.md",
}

YIELD_VALUES = {
    "E021_RUN": "run-1",
    "E021_PRIME": "/runs/run-1.prime.md",
    "E021_SOFT": "220000",
    "E021_HARD": "252000",
}


def test_every_block_body_matches_its_packaged_source_byte_for_byte():
    for name, source in SCRIPT_SOURCES.items():
        loaded = templates.block(name)
        original = (REPO / "scripts" / "controller" / source).read_text(encoding="utf-8")
        assert loaded.body == original, f"block {name} body drifted from {source}"
        assert loaded.source == f"scripts/controller/{source}"
        assert loaded.version == "1"


def test_block_provenance_names_block_version_and_source():
    loaded = templates.block("rules")
    assert loaded.provenance() == {
        "block": "rules",
        "version": "1",
        "source": "scripts/controller/rules.md",
    }


def test_a_block_without_provenance_header_lines_refuses():
    with pytest.raises(ConfigError, match="provenance header"):
        templates._parse("demo", "# no header\nbody\n")
    with pytest.raises(ConfigError, match="provenance header"):
        templates._parse("demo", "<!-- block: demo -->\nonly one line\n")
    with pytest.raises(ConfigError, match="declares itself"):
        templates._parse(
            "demo",
            "<!-- block: other -->\n<!-- source: x -->\n<!-- block-version: 1 -->\nbody\n",
        )
    with pytest.raises(ConfigError, match="empty provenance"):
        templates._parse(
            "demo",
            "<!-- block: demo -->\n<!-- source:  -->\n<!-- block-version: 1 -->\nbody\n",
        )


@pytest.mark.parametrize("name", ["", "../etc/passwd", "a/b", ".hidden"])
def test_an_invalid_block_name_refuses(name):
    with pytest.raises(ConfigError, match="invalid block name"):
        templates.block(name)


def test_a_missing_block_refuses_naming_it():
    with pytest.raises(ConfigError, match="cannot read packaged prompt block 'absent'"):
        templates.block("absent")


def test_compose_table_covers_each_role_and_workflow_with_byte_identical_rules():
    cases = {
        "implement": ("implementer", "implementer-prompt-rules.md"),
        "review": ("reviewer", "review-prompt-rules.md"),
        "series-review": ("series-reviewer", "series-review-prompt-rules.md"),
    }
    for workflow, (role, source) in cases.items():
        composition = templates.compose(role, workflow)
        expected = (REPO / "scripts" / "controller" / source).read_text(encoding="utf-8")
        assert composition.text() == expected
        assert composition.role == role
        assert composition.workflow == workflow
    brief_composition = templates.compose("controller", "controller-brief")
    assert [item.name for item in brief_composition.blocks] == ["rules", "brief-template"]
    assert brief_composition.text() == "\n".join(
        (REPO / "scripts" / "controller" / name).read_text(encoding="utf-8")
        for name in ("rules.md", "BRIEF-TEMPLATE.md")
    )


def test_self_review_is_reported_for_the_implementer_and_absent_for_reviewers():
    assert templates.compose("implementer", "implement", include_yield=True,
                             values=YIELD_VALUES).self_review is True
    assert templates.compose("reviewer", "review").self_review is False
    assert templates.compose("series-reviewer", "series-review").self_review is False


def test_yield_block_renders_its_placeholders_appended_last():
    composition = templates.compose(
        "implementer", "implement", include_yield=True, values=YIELD_VALUES
    )
    assert [item.name for item in composition.blocks] == [
        "implementer-prompt-rules",
        "implementer-yield-block",
    ]
    assert "run-1" in composition.blocks[-1].body
    assert "/runs/run-1.prime.md" in composition.blocks[-1].body
    assert "@E021_" not in composition.blocks[-1].body


def test_yield_block_refusals():
    with pytest.raises(ConfigError, match="implement workflow only"):
        templates.compose("reviewer", "review", include_yield=True, values=YIELD_VALUES)
    with pytest.raises(ConfigError, match="run-specific placeholders"):
        templates.compose("implementer", "implement", include_yield=True)


def test_unknown_role_workflow_and_mismatched_pair_refuse():
    with pytest.raises(ConfigError, match="not an operational role"):
        templates.compose("boss", "implement")
    with pytest.raises(ConfigError, match="not declared"):
        templates.compose("implementer", "dance")
    with pytest.raises(ConfigError, match="delivered to role"):
        templates.compose("reviewer", "implement")


def test_render_block_refuses_a_missing_placeholder():
    with pytest.raises(ConfigError, match="unrendered placeholders"):
        templates.render_block("implementer-yield-block", {"E021_RUN": "x"})


def test_compose_prompt_puts_the_brief_first_then_the_rules():
    brief = "do the task"
    delivered = templates.compose_prompt("reviewer", "review", brief)
    expected_rules = (REPO / "scripts" / "controller" / "review-prompt-rules.md").read_text(
        encoding="utf-8"
    )
    assert delivered.delivered() == brief + "\n" + expected_rules
    assert delivered.brief == brief
    assert delivered.text() == expected_rules
    assert delivered.provenance()[0]["block"] == "review-prompt-rules"
    with pytest.raises(ConfigError, match="non-empty brief"):
        templates.compose_prompt("reviewer", "review", "   ")


def test_a_composition_without_a_prompt_returns_its_text_as_delivered():
    composition = templates.compose("reviewer", "review")
    assert composition.delivered() == composition.text()


def test_next_action_requires_text():
    assert templates.next_action(" open the file ") == "NEXT ACTION: open the file"
    with pytest.raises(ConfigError, match="non-empty action"):
        templates.next_action("  ")


def test_growth_note_thresholds_and_states():
    assert "hard cap reached" in templates.growth_note(300000, soft_tokens=220000, hard_tokens=252000)
    assert "soft threshold" in templates.growth_note(230000, soft_tokens=220000, hard_tokens=252000)
    assert "below the soft threshold" in templates.growth_note(1000, soft_tokens=220000, hard_tokens=252000)
    for bad in (0, -1, True, "x", 1.5):
        with pytest.raises(ConfigError, match="positive integer"):
            templates.growth_note(bad, soft_tokens=10, hard_tokens=20)
    with pytest.raises(ConfigError, match="must not exceed"):
        templates.growth_note(5, soft_tokens=30, hard_tokens=20)


def test_bounded_orientation_fits_and_truncates_on_a_line_boundary():
    full = templates.bounded_orientation("implementer", "read X", ["a.md — A", "b.md — B"],
                                         limit_bytes=10000)
    assert full.startswith("ROLE: implementer\nNEXT ACTION: read X\nREAD FIRST: a.md — A\n")
    assert full.endswith("READ FIRST: b.md — B\n")

    small = templates.bounded_orientation("implementer", "read X", ["a.md — A", "b.md — B"],
                                          limit_bytes=40)
    assert "b.md" not in small
    assert small.endswith("[orientation truncated at 40 bytes]\n")
    assert "\n".join(small.splitlines()[:-1]) + "\n" in full

    tiny = templates.bounded_orientation("implementer", "read X", ["a.md — A"], limit_bytes=1)
    assert tiny == "[orientation truncated at 1 bytes]\n"
    for bad in (0, -3, True, "10"):
        with pytest.raises(ConfigError, match="positive integer"):
            templates.bounded_orientation("implementer", "x", [], limit_bytes=bad)
