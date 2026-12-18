"""The capability table and the closed effort vocabulary (DESIGN §5.2, §5.4).

The table is code-owned and closed: a `(harness, api_dialect)` pair not enabled for that
harness is refused at load, and a refusal always names the pairs that ARE enabled, so a reader
is never left with "not allowed" and no way forward. Pi and Claude Code have explicit rows;
the effort vocabulary is the one Pi accepts (`pi --help`, pi 1.8.0), and it is owned by this
module alone.
"""

from __future__ import annotations

import pytest

from agctl import capability as ag_capability
from agctl import config as ag_config


def test_the_two_pi_pairs_of_the_milestone_are_enabled():
    # DESIGN §5.2: both Pi pairs remain enabled alongside Claude's separate row.
    assert ag_capability.check("pi", "openai-codex") is None
    assert ag_capability.check("pi", "openai-compatible") is None
    assert ag_capability.HARNESS_DIALECTS["pi"] == frozenset(
        {"openai-codex", "openai-compatible"}
    )


@pytest.mark.parametrize(
    ("harness", "dialect"),
    [
        # `claude-code` is not the supported spelling, and Codex has no enabled adapter row.
        ("codex", "openai-codex"),
        ("codex", "openai-compatible"),
        ("claude-code", "openai-codex"),
        ("claude-code", "anthropic-messages"),
        # A dialect nobody declares, against a harness that is otherwise enabled.
        ("pi", "anthropic-messages"),
        ("claude", "openai-codex"),
        # A harness nobody declares, against a dialect that is otherwise enabled.
        ("some-harness", "openai-codex"),
    ],
)
def test_every_unenabled_pair_is_refused(harness, dialect):
    refusal = ag_capability.check(harness, dialect)

    assert refusal is not None
    assert (refusal.harness, refusal.dialect) == (harness, dialect)
    # A refusal that lists nothing is a dead end: the valid pairs are always named, and they
    # are the ones the table actually enables.
    assert refusal.valid == (
        "claude/anthropic",
        "claude/openai-compatible",
        "pi/openai-codex",
        "pi/openai-compatible",
    )


@pytest.mark.parametrize(
    ("harness", "dialect", "named"),
    [
        ("codex", "openai-codex", "codex/openai-codex"),
        ("claude-code", "openai-codex", "claude-code/openai-codex"),
        ("pi", "anthropic-messages", "pi/anthropic-messages"),
    ],
)
def test_require_refuses_with_the_pair_and_the_enabled_pairs(harness, dialect, named):
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_capability.require(harness, dialect)

    message = str(raised.value)
    assert named in message
    assert "claude/anthropic" in message
    assert "claude/openai-compatible" in message
    assert "pi/openai-codex" in message
    assert "pi/openai-compatible" in message
    # The refusal is a configuration refusal (exit 2), never a runtime failure.
    assert raised.value.exit_code == 2


def test_require_passes_an_enabled_pair():
    # `None` means enabled, and require() must not raise for it.
    assert ag_capability.require("pi", "openai-codex") is None
    assert ag_capability.require("pi", "openai-compatible") is None
    assert ag_capability.require("claude", "anthropic") is None
    assert ag_capability.require("claude", "openai-compatible") is None


def test_claude_anthropic_pair_is_enabled():
    assert ag_capability.check("claude", "anthropic") is None
    assert ag_capability.require("claude", "anthropic") is None
    assert ag_capability.check("claude", "openai-compatible") is None


def test_require_refuses_pi_anthropic_with_the_full_enabled_pair_list():
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_capability.require("pi", "anthropic")

    assert (
        "the enabled pairs are: claude/anthropic, claude/openai-compatible, "
        "pi/openai-codex, pi/openai-compatible"
        in str(raised.value)
    )


def test_the_dialect_names_are_the_literal_projection_of_enabled_pairs():
    expected = frozenset({"openai-codex", "openai-compatible", "anthropic"})
    pair_dialects = frozenset(
        dialect
        for dialects in ag_capability.HARNESS_DIALECTS.values()
        for dialect in dialects
    )

    assert pair_dialects == expected
    assert ag_capability.DIALECT_NAMES == expected


def test_the_effort_vocabulary_is_the_seven_values_pi_accepts():
    assert ag_capability.ALL_EFFORTS == (
        "off",
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    )
    for value in ag_capability.ALL_EFFORTS:
        assert ag_capability.check_effort(value) is None


@pytest.mark.parametrize("value", ["", "lo", "MINIMAL", "maximum", "xhigh ", "none"])
def test_an_effort_outside_the_vocabulary_refuses_naming_the_value_and_the_set(value):
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_capability.check_effort(value)

    message = str(raised.value)
    assert repr(value) in message
    for valid in ag_capability.ALL_EFFORTS:
        assert valid in message
    assert raised.value.exit_code == 2


def test_check_effort_never_clamps_or_narrows_a_valid_value():
    # A value the vocabulary accepts is returned unchanged: this function refuses, it does not
    # translate `xhigh` down to `high` for a dialect that reports fewer levels.
    assert ag_capability.check_effort("xhigh") is None


def test_effort_rank_orders_the_vocabulary_low_to_high():
    # A selector's "quality floor" is only a comparison if the seven names have an ORDER. The
    # order is the vocabulary's own, so `off` is the floor and `max` the ceiling.
    ranks = [ag_capability.effort_rank(value) for value in ag_capability.ALL_EFFORTS]
    assert ranks == list(range(len(ag_capability.ALL_EFFORTS)))
    assert ag_capability.effort_rank("off") < ag_capability.effort_rank("high")
    assert ag_capability.effort_rank("high") < ag_capability.effort_rank("xhigh")


def test_effort_rank_refuses_an_unknown_value_rather_than_inventing_a_position():
    # The witness that ranking does not silently place an unknown effort somewhere: it refuses
    # with the same message and exit code `check_effort` uses.
    with pytest.raises(ag_config.ConfigError) as raised:
        ag_capability.effort_rank("maximum")

    assert "maximum" in str(raised.value)
    assert raised.value.exit_code == 2
