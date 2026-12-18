"""AGC-68: every help example in the built registry is a claim that it PARSES.

``VerbSpec.examples`` is rendered verbatim by the shared library (the help text joins
the strings and prints them; nothing ever executes one), so an example that names a
subcommand the verb does not have survives every gate that runs the tool. MEASURED on
the base ``702318f5d``: SEVEN examples across THREE verbs did not parse — ``pi`` 3,
``auth`` 2, ``resume`` 2 — while AGC-68's heading claimed three, all of them ``pi``.

This test walks the WHOLE public surface rather than the verb that happened to be
reported, because the defect class is "an example was never executed": a per-verb
assertion would let the next verb drift exactly the same way.

TWO APPS ARE WALKED, and this is the part a top-level-only walk gets wrong. Five verbs
(``context``, ``job``, ``status``, ``state``, ``skills``) are DELEGATES: their
``VerbSpec.delegate`` is an already-BUILT ``RegisteredCli`` (it exposes
``registered_verbs``, never a registry's ``verbs``), and the top-level parser does not
dispatch to it. So a delegated example must be parsed by ITS OWN app — ``context analyze
--scenario …`` against the ``context`` delegate, with ``argv[2:]`` after
``agctl context`` — because handing it to the top level reports a FALSE
"unrecognized arguments". 27 of the 65 examples measured on the base live behind
delegates; they all parse, and the floor below is what keeps that true.

``parse_args`` parses WITHOUT dispatching, so no handler runs. That matters here —
one of the corrected ``auth`` examples ends in ``--apply``, which writes.

``build_cli()`` runs at import time, so the identity stand-in the distribution metadata
provides must already be installed: pytest imports ``conftest`` first, and it publishes
that ``.dist-info``.
"""

from __future__ import annotations

import shlex

from agctl.cli import build_cli
from cli_extended.parser import UsageError

# Measured on the base ``702318f5d``: 65 examples in total — 38 on the 14 verb specs
# the tool registers at the top level (``run`` and ``review`` are two of them), and 27
# reached only through the five delegated verbs (context 10, job 8, status 3, state 6,
# skills 0). The two numbers below are FLOORS, not equalities, so adding an example
# needs no edit here — while emptying the registry, or dropping a delegate's whole
# example set, must fail: that is the blind shape these guards exist to catch.
MIN_EXAMPLES = 65
MIN_DELEGATED_EXAMPLES = 27

APP = build_cli()

# (what the example is called in a failure, the app that can parse it, the example,
#  how much of argv to hand that app): the top level takes argv[1:] (skip the program
# name), a delegate takes argv[2:] (skip the program name and its verb name too).
CASES = []
for verb in APP.registered_verbs:
    for example in verb.examples:
        CASES.append((verb.name, APP, example, 1))
    if verb.delegate is not None:
        for inner in verb.delegate.registered_verbs:
            for example in inner.examples:
                CASES.append((f"{verb.name} {inner.name}", verb.delegate, example, 2))


def test_the_registry_carries_examples() -> None:
    """Guard against the vacuous pass: the total, the delegated share, and the walk."""

    total = sum(len(verb.examples) for verb in APP.registered_verbs) + sum(
        len(inner.examples)
        for verb in APP.registered_verbs
        if verb.delegate is not None
        for inner in verb.delegate.registered_verbs
    )
    delegated = sum(
        len(inner.examples)
        for verb in APP.registered_verbs
        if verb.delegate is not None
        for inner in verb.delegate.registered_verbs
    )
    assert total >= MIN_EXAMPLES, (
        f"the registry carries {total} help examples, fewer than the {MIN_EXAMPLES} "
        "measured on the base: an empty or shrunken `examples` tuple silently turns "
        "the parse assertions below into no-ops"
    )
    assert delegated >= MIN_DELEGATED_EXAMPLES, (
        f"only {delegated} examples are reached through the delegated verbs, fewer than "
        f"the {MIN_DELEGATED_EXAMPLES} measured on the base: a top-level-only walk cannot "
        "notice a delegate that stopped contributing its examples"
    )
    for verb in APP.registered_verbs:
        if verb.delegate is None:
            continue
        assert verb.delegate.registered_verbs, (
            f"delegate verb {verb.name!r} registers no sub-verbs, so the delegated half "
            "of this walk would contribute nothing"
        )
    # The walk and the registry must account for the SAME population. Without this,
    # a walk that quietly stopped reaching delegates (or reached a shrunken registry)
    # would leave the layers above green while its per-example tests asserted nothing.
    assert len(CASES) == total, (
        f"the walk collected {len(CASES)} examples while the registry carries {total}: "
        "an example the registry declares is not being parsed by any test"
    )


def test_every_example_parses() -> None:
    """Each example must be a runnable invocation: the program name, then parseable argv."""

    broken: list[str] = []
    for name, app, example, skip in CASES:
        argv = shlex.split(example)  # not str.split: examples carry quoting and `~` paths
        if not argv or argv[0] != "agctl":
            broken.append(f"{name}: does not name the program: {example!r}")
            continue
        try:
            app.parse_args(argv[skip:])
        except UsageError as error:
            broken.append(f"{name}: does not parse: {example!r} ({error})")
        except SystemExit as error:
            broken.append(
                f"{name}: exits instead of parsing: {example!r} (SystemExit {error.code})"
            )
    assert not broken, "help examples that are not runnable invocations:\n" + "\n".join(broken)


def test_pi_examples_are_the_bare_form() -> None:
    """AGC-68 itself: ``pi`` takes NO positional subcommand, so its examples name flags only."""

    pi = next(verb for verb in APP.registered_verbs if verb.name == "pi")
    assert pi.examples == (
        "agctl pi",
        "agctl pi --json",
        "agctl pi --account pi:openai-codex-github2",
    ), "`agctl pi check ...` names a subcommand the verb does not have; use the bare verb"
