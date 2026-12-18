"""AGC-68's defect class in the PROSE its example-parsing witness cannot see.

``test_help_examples_parse.py`` proves every ``verb.examples`` string PARSES. It cannot see
a backticked command inside a docstring, a comment or a description — and those are read
just as literally: a controller probing account readiness follows the docstring it is
reading, not the ``--help`` page.

MEASURED on ``origin/main`` ``d311bd827``, three live sites named a subcommand their verb
does not have, so a reader who copied any of them got exit 2 from a verb that exists:

* ``reseed.py:3`` and ``reseed.py`` index — ``agctl auth reseed --from-account …``;
  ``cli.py``'s ``auth_reseed_view`` docstring said the same. ``auth`` IS a real verb and
  ``--from-account``/``--to-account`` are its options; ``reseed`` is not a subcommand.
* ``pi.py`` — ``agctl pi check`` and ``pi auth check``. ``pi`` is a top-level verb with
  NO subcommands, so both spellings exit 2.

The scan is deliberately narrow, because a broad one manufactures findings:

* only a ``agctl <verb> <word>`` form inside BACKTICKS;
* ``<word>`` must not start with ``-`` (an option) or ``<`` (a placeholder);
* ``<word>`` must not contain ``|`` — ``agctl skills install|check|list|uninstall`` is an
  ALTERNATION of real subcommands and is correct as written. Without this exemption the
  scan reported it, which is the "a probe's own grid manufactures false negatives" trap
  in its positive form;
* the verb must be REGISTERED at the top level, and ``<word>`` must not be one of its
  delegate's real sub-verbs.

A correction note must not itself spell a runnable wrong command, or the note becomes the
next instance. That is why each fixed site above says "appended a ``check`` subcommand"
rather than reproducing the broken form.
"""

from __future__ import annotations

import re
from pathlib import Path

from agctl.cli import build_cli

APP = build_cli()

# A backticked `agctl <verb> <word>`: the two identifiers are all this needs.
_PATTERN = re.compile(r"`agctl ([a-z][\w-]*) ([^\s`]+)", re.IGNORECASE)

_SOURCE_ROOT = Path(__file__).resolve().parent.parent / "src" / "agctl"


def _registered() -> dict:
    return {verb.name: verb for verb in APP.registered_verbs}


def _subcommands(verb) -> set[str]:
    delegate = getattr(verb, "delegate", None)
    if delegate is None:
        return set()
    return {inner.name for inner in delegate.registered_verbs}


def _unexplained(text: str) -> list[tuple[str, str]]:
    """Return every ``(verb, word)`` a single line names without justification."""

    verbs = _registered()
    found: list[tuple[str, str]] = []
    for match in _PATTERN.finditer(text):
        verb, word = match.group(1), match.group(2)
        if word.startswith("-") or word.startswith("<"):
            continue  # an option, or a placeholder like <codex-label>
        if "|" in word or word in ("…", "..."):
            continue  # an ALTERNATION of real subcommands, or an elision
        entry = verbs.get(verb)
        if entry is None:
            continue  # not a verb this tool registers (a path, a word in prose)
        if word in _subcommands(entry):
            continue
        found.append((verb, word))
    return found


def test_the_scan_finds_nothing_on_the_shipped_source() -> None:
    """The live tree must name no subcommand its verb lacks."""

    broken: list[str] = []
    for path in sorted(_SOURCE_ROOT.rglob("*.py")):
        for number, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
        ):
            for verb, word in _unexplained(line):
                broken.append(
                    f"{path.relative_to(_SOURCE_ROOT.parent.parent)}:{number}: "
                    f"`agctl {verb} {word}` — {verb!r} has no subcommand {word!r} "
                    f"(real: {sorted(_subcommands(_registered()[verb])) or 'NONE'})"
                )
    assert not broken, (
        "prose that names a command a reader cannot run (AGC-68's defect class, in the "
        "text its example-parsing witness cannot see):\n" + "\n".join(broken)
    )


def test_the_scan_reports_the_shapes_it_was_written_for() -> None:
    """A green scan must be a MEASURED green: feed it the shapes it exists to catch.

    Without this the first test passes vacuously if `_PATTERN` stops matching (a regex
    that matches nothing reports every tree clean), which is exactly how the original
    defect survived a suite that ran the tool.
    """

    verbs = _registered()
    assert "auth" in verbs, "the registry lost `auth`, so its cases below assert nothing"
    assert "pi" in verbs, "the registry lost `pi`, so its cases below assert nothing"
    assert _subcommands(verbs["auth"]) == set(), "`auth` gained subcommands: update AGC-68"
    assert _subcommands(verbs["pi"]) == set(), "`pi` gained subcommands: update AGC-68"

    # A missing subcommand on a subcommand-less verb: THE defect.
    assert _unexplained("`agctl auth reseed --from-account a`") == [("auth", "reseed")]
    assert _unexplained('"""so `agctl pi check` reports the Pi fleet.') == [("pi", "check")]

    # Everything the exemptions exist for must stay CLEAN, or the scan would refuse
    # correct prose and the fix would become "delete the check".
    assert _unexplained("`agctl auth --from-account a --to-account b`") == []
    assert _unexplained("`agctl skills install|check|list|uninstall`") == []
    assert _unexplained("`agctl auth …`") == []
    assert _unexplained("`agctl resume --id <session>`") == []
    assert _unexplained("run `gbzutil` and `agctl-other thing`") == []
