"""Packaged prompt blocks and their composition by operational role and workflow (review step 5).

The blocks live under `agctl/templates/blocks/` as versioned Markdown. Each carries three
provenance header lines naming the block, the script file it was packaged from and its block
version; the DELIVERED text is the block body with those lines removed, so a composition is byte-
identical to what the runtime wrappers read from `scripts/controller/<source>` this round.

Composition is a pure lookup: a role and a workflow select an ordered set of blocks; nothing is
interpolated except the explicit `@NAME@` placeholders a caller renders with `render_block`
(the E-021 yield block's run/prime/threshold values). The next-action line, the growth note and
the bounded orientation builder are the small pieces step 6 will call instead of assembling prose
on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources
from typing import Mapping, Sequence

from ..config import ConfigError

BLOCKS_DIR = "templates/blocks"
ROLES = ("controller", "implementer", "reviewer", "series-reviewer")
WORKFLOWS = ("implement", "review", "series-review", "controller-brief")

# The workflow -> (role, ordered blocks) table. A combination outside it refuses rather than
# guessing a paragraph: the wrapper selects the rule file by ROLE, never by alias or mode alone.
WORKFLOW_BLOCKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "implement": ("implementer", ("implementer-prompt-rules",)),
    "review": ("reviewer", ("review-prompt-rules",)),
    "series-review": ("series-reviewer", ("series-review-prompt-rules",)),
    "controller-brief": ("controller", ("rules", "brief-template")),
}

# The block an implementer prompt appends after the rule paragraph when the caller renders it
# (the E-021 voluntary yield block; review mode never carries it).
YIELD_BLOCK = "implementer-yield-block"

# The self-review paragraph ships INSIDE implementer-prompt-rules.md; the composer reports its
# presence as carried provenance rather than duplicating the text.
SELF_REVIEW_MARKER = "Before you report DONE, review your own change as a reviewer would."

_HEADER_PREFIXES = ("<!-- block: ", "<!-- source: ", "<!-- block-version: ")
_PLACEHOLDER_RE = re.compile(r"@([A-Z][A-Z0-9_]*)@")


@dataclass(frozen=True)
class Block:
    """One versioned prompt block with its provenance and the delivered body."""

    name: str
    version: str
    source: str
    body: str

    def provenance(self) -> dict[str, str]:
        return {"block": self.name, "version": self.version, "source": self.source}


@dataclass(frozen=True)
class Composition:
    """The ordered blocks a role/workflow delivers, with provenance and the composed text."""

    role: str
    workflow: str
    blocks: tuple[Block, ...]
    self_review: bool
    prompt: str = ""
    brief: str = ""

    def provenance(self) -> tuple[dict[str, str], ...]:
        return tuple(block.provenance() for block in self.blocks)

    def text(self) -> str:
        """The delivered rules text: the blocks in order, each verbatim, one newline between."""

        return "\n".join(block.body for block in self.blocks)

    def delivered(self) -> str:
        """The full prompt: the brief, one newline, then the composed rules text."""

        return self.prompt if self.prompt else self.text()


def _raw(name: str) -> str:
    """The block file's text from the installed package, or a refusal naming the block."""

    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ConfigError(f"invalid block name {name!r}: a plain file stem, not a path")
    try:
        return (
            resources.files("agctl")
            .joinpath(BLOCKS_DIR, f"{name}.md")
            .read_text(encoding="utf-8")
        )
    except (ModuleNotFoundError, FileNotFoundError, OSError, UnicodeError) as error:
        raise ConfigError(f"cannot read packaged prompt block {name!r}: {error}") from None


def _parse(name: str, text: str) -> Block:
    head, separator, body = text.partition("\n")
    second, _, rest = body.partition("\n")
    third, _, remainder = rest.partition("\n")
    lines = (head, second, third)
    if not separator or not all(line.startswith(prefix) for line, prefix in zip(lines, _HEADER_PREFIXES)):
        raise ConfigError(
            f"prompt block {name!r} lacks the provenance header lines "
            f"(block/source/block-version) as its first three lines"
        )
    declared = head[len(_HEADER_PREFIXES[0]):].removesuffix(" -->")
    if declared != name:
        raise ConfigError(
            f"prompt block {name!r} declares itself as {declared!r} in its provenance header"
        )
    source = second[len(_HEADER_PREFIXES[1]):].removesuffix(" -->")
    version = third[len(_HEADER_PREFIXES[2]):].removesuffix(" -->")
    if not source or not version:
        raise ConfigError(
            f"prompt block {name!r} has an empty provenance source or block-version"
        )
    return Block(name=name, version=version, source=source, body=remainder)


def block(name: str) -> Block:
    """Load one block by name (with its provenance validated)."""

    return _parse(name, _raw(name))


def render_block(name: str, values: Mapping[str, str]) -> str:
    """The block body with every `@NAME@` placeholder supplied; an unsupplied one refuses."""

    loaded = block(name)
    missing = sorted(
        {match for match in _PLACEHOLDER_RE.findall(loaded.body) if match not in values}
    )
    if missing:
        raise ConfigError(
            f"block {name!r} has unrendered placeholders: {', '.join('@' + item + '@' for item in missing)}"
        )
    rendered = _PLACEHOLDER_RE.sub(lambda match: str(values[match.group(1)]), loaded.body)
    return rendered


def _workflow(workflow: str) -> tuple[str, tuple[str, ...]]:
    if workflow not in WORKFLOW_BLOCKS:
        raise ConfigError(
            f"workflow {workflow!r} is not declared; the workflows are: "
            f"{', '.join(WORKFLOWS)}"
        )
    return WORKFLOW_BLOCKS[workflow]


def compose(
    role: str,
    workflow: str,
    *,
    include_yield: bool = False,
    values: Mapping[str, str] | None = None,
) -> Composition:
    """Compose the blocks for `role` and `workflow`.

    A role/workflow pair outside the declared table refuses naming the expected role. The yield
    block is only appended for the implementer workflow, and it REFUSES when requested without
    the placeholder values it renders (`values`); an implementer prompt that omitted those would
    state no thresholds.
    """

    if role not in ROLES:
        raise ConfigError(
            f"role {role!r} is not an operational role; the roles are: {', '.join(ROLES)}"
        )
    expected, names = _workflow(workflow)
    if role != expected:
        raise ConfigError(
            f"workflow {workflow!r} is delivered to role {expected!r}, not {role!r}"
        )
    blocks = [block(name) for name in names]
    if include_yield:
        if workflow != "implement":
            raise ConfigError(
                f"the yield block belongs to the implement workflow only; workflow {workflow!r} "
                "never carries it"
            )
        if not values:
            raise ConfigError(
                "the yield block renders run-specific placeholders; render it with the run's values"
            )
        yield_block = block(YIELD_BLOCK)
        blocks.append(
            Block(
                name=yield_block.name,
                version=yield_block.version,
                source=yield_block.source,
                body=render_block(YIELD_BLOCK, values),
            )
        )
    self_review = any(SELF_REVIEW_MARKER in item.body for item in blocks)
    return Composition(role=role, workflow=workflow, blocks=tuple(blocks), self_review=self_review)


def compose_prompt(
    role: str,
    workflow: str,
    brief: str,
    *,
    include_yield: bool = False,
    values: Mapping[str, str] | None = None,
) -> Composition:
    """The delivered prompt: the caller's brief, then the composed rule text.

    This mirrors the wrappers' construction exactly (`printf -v prompt '%s\n%s' brief rules`):
    the brief is never rewritten, and every block is appended after it in composition order,
    separated by one newline.
    """

    if not brief.strip():
        raise ConfigError("a composed prompt needs a non-empty brief")
    composition = compose(role, workflow, include_yield=include_yield, values=values)
    delivered = brief + "\n" + composition.text()
    return Composition(
        role=composition.role,
        workflow=composition.workflow,
        blocks=composition.blocks,
        self_review=composition.self_review,
        prompt=delivered,
        brief=brief,
    )


# --- next action, growth note and bounded orientation builders (used by step 6) -------------


def next_action(action: str) -> str:
    """One imperative NEXT ACTION line; an empty action refuses (nothing to orient to)."""

    text = action.strip()
    if not text:
        raise ConfigError("a next action line needs a non-empty action")
    return f"NEXT ACTION: {text}"


def growth_note(current_tokens: int, *, soft_tokens: int, hard_tokens: int) -> str:
    """The context growth note text for a given fill and thresholds (validated like the wrappers).

    A non-integer or non-positive threshold refuses, and soft above hard refuses: the same
    invariants the pi/codex wrappers enforce before rendering the yield block.
    """

    for name, value in (
        ("current_tokens", current_tokens),
        ("soft_tokens", soft_tokens),
        ("hard_tokens", hard_tokens),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ConfigError(f"{name} must be a positive integer (got {value!r})")
    if soft_tokens > hard_tokens:
        raise ConfigError(
            f"soft_tokens ({soft_tokens}) must not exceed hard_tokens ({hard_tokens})"
        )
    if current_tokens >= hard_tokens:
        state = "hard cap reached: yield at the next safe point"
    elif current_tokens >= soft_tokens:
        state = "at or past the soft threshold: yield at the next subtask boundary"
    else:
        state = "below the soft threshold: continue"
    return (
        f"[context] {current_tokens} tokens (soft {soft_tokens}, hard {hard_tokens}); "
        f"{state}"
    )


def bounded_orientation(
    role: str,
    first_action: str,
    read_first: Sequence[str],
    *,
    limit_bytes: int,
) -> str:
    """A byte-bounded orientation block: the role, the NEXT ACTION and the READ FIRST lines.

    Truncated only at a line boundary, with a marker naming the limit, so a successor never
    receives a half line; `limit_bytes` must be positive.
    """

    if isinstance(limit_bytes, bool) or not isinstance(limit_bytes, int) or limit_bytes <= 0:
        raise ConfigError(f"limit_bytes must be a positive integer (got {limit_bytes!r})")
    lines = [f"ROLE: {role}", next_action(first_action)]
    lines.extend(f"READ FIRST: {item}" for item in read_first)
    kept: list[str] = []
    used = 0
    truncated = False
    for line in lines:
        cost = len(line.encode("utf-8")) + 1
        if used + cost > limit_bytes:
            truncated = True
            break
        kept.append(line)
        used += cost
    if not truncated:
        return "\n".join(kept) + "\n"
    marker = f"[orientation truncated at {limit_bytes} bytes]\n"
    return "\n".join(kept) + ("\n" if kept else "") + marker
