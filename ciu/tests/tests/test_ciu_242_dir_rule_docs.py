"""CIU-242 / CIU-246 — the ONE `--dir` rule is documented where a consumer meets it.

The entry's own complaint is that a consumer READ THE HELP, BELIEVED IT and was
stopped by it. So the rule is pinned in the three places an audience looks:
SPEC (the contract), CONSUMERS (how to adopt it) and the packaged skill (what an
agent reads). Each document must carry both claims of R1 — the explicit
`--dir` is a one-stack selection on every verb, and the profile governs only
invocations that name no path — and the skill's verb table must show all three
`--dir` spellings, because a consumer who reads one and not the others is
exactly who filed this.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

RULE_DOCUMENTS = ("docs/SPEC.md", "docs/CONSUMERS.md", "src/ciu/skills/ciu-cli/SKILL.md")

#: R1's two claims. Normalizing whitespace only: a document may wrap them anywhere,
#: it may not drop either one, and it may not state the retired rule instead.
CLAIMS = (
    "explicit `--dir`",
    "the profile governs only invocations that name no path",
)


def _flat(relative: str) -> str:
    return " ".join((ROOT / relative).read_text(encoding="utf-8").split()).lower()


@pytest.mark.parametrize("relative", RULE_DOCUMENTS)
def test_the_document_states_both_claims_of_the_one_dir_rule(relative):
    text = _flat(relative)
    missing = [claim for claim in CLAIMS if claim not in text]
    assert not missing, f"{relative} no longer states: {missing}"


@pytest.mark.parametrize("relative", RULE_DOCUMENTS)
def test_the_document_does_not_restate_the_retired_rule(relative):
    """The retired rule is the `[S18]` refusal text: `--dir` read as a selector over
    the deploy selection. Quoting it verbatim here would teach the defect back."""
    text = _flat(relative)
    assert "not in the current deploy selection" not in text


def test_the_skill_verb_table_spells_all_three_dir_forms():
    """The table a consumer copies: up, down and status (clean's is in the clean line)."""
    text = _flat("src/ciu/skills/ciu-cli/SKILL.md")
    for verb in ("up --dir", "down --dir", "clean --dir", "status --dir"):
        assert verb in text, f"the packaged skill's verb table omits `ciu {verb}`"
