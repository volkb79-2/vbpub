"""CIU-219: the SHIPPED skill text is checked against the REGISTERED grammar.

`ciu skills install|check` only binds the installed copy to the packaged one, so
before this module nothing compared the text an agent reads against
`ciu.cli_registry.build_cli()`. A released verb, or a renamed flag, could be
absent from (or wrong in) the packaged skills and no test could go red.

Two arms, each witnessed in both directions:

1. **grammar** — every ``ciu ...`` command documented in a fenced code block or
   an inline code span of the two packaged SKILL.md files must resolve to a
   registered verb path and may use only that path's registered options.
   Mutating a documented flag turns it red; documenting a verb that is not
   registered turns it red.
2. **coverage** — every registered LEAF verb must appear in ``ciu-cli``, or be
   declared in ``EXEMPTIONS`` with the packaged skill that covers it, and that
   skill must really document it. Deleting a documented verb turns it red; a
   registered verb that neither skill documents and that isn't exempted turns it
   red.

The extractor reads CODE SPANS ONLY, never prose: in ``ciu is THE orchestration
interface`` the word ``ciu`` starts a sentence, not a command, and treating
prose as argv would make this module red for the wrong reason.

Non-vacuity is asserted FIRST
(``test_both_skills_are_read_and_non_vacuous``): the file identity, a per-skill
command COUNT and one NAMED verb each, before any coverage is judged — a test
that globbed an empty set, or read another checkout's copy, cannot pass.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

#: The checkout's own source, ahead of any installed ``ciu`` wheel: this cockpit
#: image ships one, and it would otherwise supply the GRAMMAR from one tree while
#: the SKILL text came from another (measured: site-packages shadowed ``src``).
SOURCE_ROOT = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SOURCE_ROOT))

from ciu import cli_registry  # noqa: E402  (after the path pin, on purpose)

#: The SHIPPED text this test judges: THIS checkout's packaged skills. It is pinned
#: to ``SOURCE_ROOT`` rather than to ``cli_registry.__file__`` on purpose — a run
#: that imported an installed wheel must not compare that wheel's grammar with that
#: wheel's text and pass as a self-consistent WRONG tree. The non-vacuity test
#: asserts the grammar module really came from ``SOURCE_ROOT``.
SKILLS_ROOT = SOURCE_ROOT / "ciu" / "skills"

#: The two skills ciu ships (``ciu skills install`` writes both).
SKILL_NAMES = ("ciu-cli", "ciu-stack")

#: The skill whose job is the CORE verbs; a verb missing from it must be
#: exempted with a NAMED covering skill (see ``EXEMPTIONS``).
CORE_SKILL = "ciu-cli"

#: ``ciu help [verb]`` is the library's own help form, not a registered verb:
#: the installed CLI prints it in its usage banner ("ciu help [verb]").
LIBRARY_FORMS = frozenset({"help"})

#: Verbs ciu registers but documents in the OTHER packaged skill. Every entry
#: names the skill covering it, and the test asserts that skill really
#: documents that verb: an entry is a DECLARATION, not a place to hide drift.
#: ``ciu-stack`` owns the worktree lifecycle (the Mode-B bring-up skill).
EXEMPTIONS: dict[tuple[str, ...], str] = {
    ("worktree", "adopt"): "ciu-stack",
    ("worktree", "branches"): "ciu-stack",
    ("worktree", "create"): "ciu-stack",
    ("worktree", "ensure"): "ciu-stack",
    ("worktree", "exec"): "ciu-stack",
    ("worktree", "inspect"): "ciu-stack",
    ("worktree", "lease"): "ciu-stack",
    ("worktree", "list"): "ciu-stack",
    ("worktree", "reap"): "ciu-stack",
    ("worktree", "refork"): "ciu-stack",
    ("worktree", "rm"): "ciu-stack",
    ("worktree", "up"): "ciu-stack",
}


# ---- the two seams an out-of-repo plugin patches for the negative witnesses ---
#
# ``documented_commands`` is the reader (returning [] would make every assertion
# vacuous) and ``flag_is_accepted`` is the per-flag grammar decision (a plugin
# that answers True for everything must turn the flag arm green). Both are
# module-level names so the witness needs no edit to this file.


def flag_is_accepted(accepted: frozenset[str], spelling: str) -> bool:
    """Does this verb path accept ``spelling``?"""
    return spelling in accepted


# ---- markdown: which text is a command, and which is prose -------------------

_FENCE = re.compile(r"```(?:[A-Za-z0-9_+-]*)?\n(.*?)```", re.DOTALL)
_INLINE_SPAN = re.compile(r"`([^`\n]+)`")
_CIU = re.compile(r"\bciu\s+")
#: The start of a shell comment in a fenced example line.
_COMMENT = re.compile(r"(?:^|\s)#")

#: A shell token that ends the command: after it comes another command, a
#: redirection, a comment, or shell control flow.
_SHELL_STOP = frozenset({"|", "||", "&&", ";", "\\", ">", ">>", "2>", "2>&1", "<", "&"})

#: Placeholder tokens (``<name>``, ``$VAR``, ``...``, ``{a,b}``) document a
#: SHAPE, not a command path. Dropping them keeps the flags AFTER them checkable
#: (``ciu worktree create <name> --base main`` still checks ``--base``).
_PLACEHOLDER = re.compile(r"[<>${}]|\.\.\.")


@dataclass(frozen=True)
class Documented:
    """One ``ciu ...`` mention found in a code span."""

    skill: str
    line: int
    text: str
    tokens: tuple[str, ...]


def _code_spans(text: str):
    """Yield ``(line, body)`` for every code span: fenced blocks, then backticks.

    A fenced line's own shell comment is cut off first: the text after ``#`` is
    prose ("what this ciu ships"), not argv, and a trailing ``#`` column is how
    the shipped skills annotate every example.
    """
    for match in _FENCE.finditer(text):
        for index, raw in enumerate(match.group(1).splitlines()):
            line = _COMMENT.split(raw)[0]
            if _CIU.search(line):
                yield text.count("\n", 0, match.start(1)) + index + 1, line
    for match in _INLINE_SPAN.finditer(text):
        yield text.count("\n", 0, match.start(1)) + 1, match.group(1)


def _tokens(body: str) -> tuple[str, ...]:
    """The argv a reader would type, from one code span (flags kept checkable)."""
    out: list[str] = []
    for raw in body.split():
        token = raw.strip("`\"'()*")
        token = token.lstrip("[")
        while token and token[-1] in "],.:;\u2019":
            token = token[:-1]
        if not token:
            continue
        if token in _SHELL_STOP or token.startswith("#") or token == "--":
            break
        if _PLACEHOLDER.search(token):
            continue
        out.append(token)
    return tuple(out)


def documented_commands(text: str, skill: str) -> list[Documented]:
    """Every ``ciu ...`` command a reader of ``text`` could type."""
    found: list[Documented] = []
    for line, body in _code_spans(text):
        for match in _CIU.finditer(body):
            if match.start() > 0 and body[match.start() - 1].isalnum():
                continue
            tokens = _tokens(body[match.end() :])
            if tokens:
                found.append(
                    Documented(skill=skill, line=line, text=body.strip(), tokens=tokens)
                )
    return found


# ---- the registered grammar --------------------------------------------------


def _subparsers(parser) -> dict:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    return {}


def _option_strings(parser) -> frozenset[str]:
    return frozenset(
        option for action in parser._actions for option in action.option_strings
    )


def _paths(grammar: "Grammar", tokens: tuple[str, ...]) -> list[tuple[str, ...]]:
    """The canonical verb path(s) a mention names; ``ciu up/down`` names two.

    A second bare word is a sub-verb ONLY under a delegate: everywhere else it
    is a positional argument (``ciu bake all``, ``ciu run reap``), which the
    registry validates as a value, not as a verb.
    """
    head = tokens[0]
    if head.startswith("--") or head in LIBRARY_FORMS:
        return []  # a global-flag form or the library help form: no verb path
    parts = [part for part in head.split("/") if part]
    if len(parts) > 1:
        return [(part,) for part in parts]
    if head in grammar.delegates and len(tokens) > 1 and not tokens[1].startswith("--"):
        return [(head, tokens[1])]
    return [(head,)]


@dataclass(frozen=True)
class Grammar:
    """The registered surface, read once from ``build_cli()``."""

    leaves: dict[tuple[str, ...], object]
    delegates: dict[str, dict]
    root_global_options: frozenset[str]

    @classmethod
    def read(cls) -> "Grammar":
        cli = cli_registry.build_cli()
        root = _subparsers(cli.parser)
        delegates = {name: _subparsers(group.parser) for name, group in cli.delegates.items()}
        leaves: dict[tuple[str, ...], object] = {}
        for verb in cli.registered_verbs:
            if verb.name in delegates:
                for sub, parser in delegates[verb.name].items():
                    leaves[(verb.name, sub)] = parser
            else:
                assert verb.name in root, verb.name
                leaves[(verb.name,)] = root[verb.name]
        return cls(leaves=leaves, delegates=delegates,
                   root_global_options=_option_strings(cli.parser))

    def resolve(self, path: tuple[str, ...]):
        """``(parser_or_"GROUP", canonical_path)``, or ``None`` when unregistered."""
        if not path:
            return None
        if path[0] in self.delegates:
            subs = self.delegates[path[0]]
            if len(path) > 1:
                return (subs[path[1]], path) if path[1] in subs else None
            # a bare delegate name is a GROUP reference: registered, and
            # argparse prints that group's verbs (it is not a leaf command)
            return "GROUP", path
        return (self.leaves[path], path) if len(path) == 1 and path in self.leaves else None


# ---- fixtures ----------------------------------------------------------------


@pytest.fixture(scope="module")
def skills() -> dict[str, str]:
    texts = {}
    for name in SKILL_NAMES:
        path = SKILLS_ROOT / name / "SKILL.md"
        assert path.is_file(), f"the packaged skill {name} is missing at {path}"
        texts[name] = path.read_text(encoding="utf-8")
    return texts


@pytest.fixture(scope="module")
def commands(skills) -> dict[str, list[Documented]]:
    return {name: documented_commands(text, name) for name, text in skills.items()}


def _documented_paths(grammar: "Grammar", found: list[Documented]) -> set[tuple[str, ...]]:
    return {path for item in found for path in _paths(grammar, item.tokens)}


# ---- arm 0: the file was READ, and it is the SHIPPED one ---------------------


def test_both_skills_are_read_and_non_vacuous(skills, commands):
    """Count, identity and a named verb FIRST: an empty glob or a wrong file cannot pass."""
    assert set(skills) == set(SKILL_NAMES)
    # The grammar and the text came from the SAME tree: this checkout, not a wheel.
    assert Path(cli_registry.__file__).resolve().is_relative_to(SOURCE_ROOT), (
        f"the grammar was imported from {cli_registry.__file__}, not {SOURCE_ROOT}; "
        "run with PYTHONPATH=src (the lane's own env) so the checkout is judged"
    )
    assert SKILLS_ROOT == SOURCE_ROOT / "ciu" / "skills"
    assert SKILLS_ROOT.is_dir(), SKILLS_ROOT
    for name, text in skills.items():
        assert f"name: {name}" in text, name
    # COUNTS, not a bare `>= 1`: deleting a document cannot pass silently.
    assert len(commands["ciu-cli"]) >= 60, len(commands["ciu-cli"])
    assert len(commands["ciu-stack"]) >= 20, len(commands["ciu-stack"])
    # a NAMED verb in each skill, the one a consumer reaches for first
    assert "up" in {item.tokens[0] for item in commands["ciu-cli"]}
    assert any(item.tokens[:2] == ("worktree", "create") for item in commands["ciu-stack"])


# ---- arm 1: the documented grammar ------------------------------------------


def test_every_documented_command_resolves_to_a_registered_verb_path(commands):
    """A documented verb must be registered: a retired or renamed one is drift."""
    grammar = Grammar.read()
    failures = []
    for name, found in commands.items():
        for item in found:
            paths = _paths(grammar, item.tokens)
            if not paths:
                continue  # `ciu help ...`, `ciu --version`, a `ciu <verb>` template
            if not any(grammar.resolve(path) is not None for path in paths):
                failures.append(f"{name}:{item.line}: `{item.text}` -> {paths}")
    assert not failures, "documented commands are not in the registered grammar:\n" + "\n".join(
        failures
    )


def test_every_documented_option_exists_on_its_verb(commands):
    """Rename or remove a documented flag and this goes red."""
    grammar = Grammar.read()
    checked = 0
    failures = []
    for name, found in commands.items():
        for item in found:
            for path in _paths(grammar, item.tokens):
                result = grammar.resolve(path)
                if result is None:
                    continue  # arm 1 already reports it
                parser, canonical = result
                accepted = (
                    grammar.root_global_options if parser == "GROUP" else _option_strings(parser)
                )
                for token in item.tokens:
                    if not token.startswith("--"):
                        continue
                    checked += 1
                    if not flag_is_accepted(accepted, token):
                        failures.append(
                            f"{name}:{item.line}: `ciu {' '.join(canonical)}` "
                            f"does not accept {token} (`{item.text}`)"
                        )
    assert checked >= 70, f"only {checked} documented options were checked"
    assert not failures, "documented options are not registered:\n" + "\n".join(failures)


def test_a_bare_delegate_name_is_a_group_reference(commands):
    """`ciu env` with no sub-verb prints that group's verbs; it is not a leaf."""
    grammar = Grammar.read()
    groups = [
        (name, item, path)
        for name, found in commands.items()
        for item in found
        for path in _paths(grammar, item.tokens)
        if grammar.resolve(path) == ("GROUP", path)
    ]
    assert groups, "no group reference was found: the extraction read no delegate names"
    for _name, item, path in groups:
        assert path == (item.tokens[0],), (path, item.tokens)
        assert path[0] in grammar.delegates


# ---- arm 2: coverage of every registered leaf verb ---------------------------


def test_every_registered_leaf_verb_is_documented_or_declared(commands):
    """A registered verb nobody documents and nobody exempts IS the CIU-219 defect."""
    grammar = Grammar.read()
    assert len(grammar.leaves) >= 40, len(grammar.leaves)
    core = _documented_paths(grammar, commands[CORE_SKILL])
    missing = []
    for path in sorted(grammar.leaves):
        if path in core:
            continue
        covering = EXEMPTIONS.get(path)
        if covering is None:
            missing.append(f"ciu {' '.join(path)}: in no skill, not exempted")
        elif path not in _documented_paths(grammar, commands[covering]):
            missing.append(f"ciu {' '.join(path)}: exempted to {covering}, which omits it")
    assert not missing, "the shipped skills do not cover the registered surface:\n" + "\n".join(
        missing
    )


def test_exemptions_are_declarations_not_a_hiding_place(commands):
    """Every entry names a PACKAGED skill that documents the verb, and not the core one."""
    grammar = Grammar.read()
    assert EXEMPTIONS, "an empty declaration would demand ciu-cli cover the whole surface"
    for path, covering in EXEMPTIONS.items():
        assert path in grammar.leaves, f"{' '.join(path)} is not a registered leaf verb"
        assert covering in SKILL_NAMES, (path, covering)
        assert covering != CORE_SKILL, (
            f"ciu {' '.join(path)} is missing from {CORE_SKILL} but exempted to it"
        )
        assert path in _documented_paths(grammar, commands[covering]), (path, covering)
    # The declaration must carry real weight: at least one entry covers a verb
    # the core skill really omits (otherwise the list is decoration).
    core = _documented_paths(grammar, commands[CORE_SKILL])
    assert [path for path in EXEMPTIONS if path not in core]
