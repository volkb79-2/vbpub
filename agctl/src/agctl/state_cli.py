"""``agctl state`` — write and read a session's own state word (AGC-25's EMITTER).

The vocabulary in :mod:`agctl.state` answers two questions for a mechanical reader
("is compaction cheap here" and "is this waiting on a human") but only if a
session actually SAYS it. Until now nothing did: ``ctlstat``'s Progress column and
NL-97 both guessed from files and git.

Why a VERB and not the ``Stop`` hook: a hook fires every turn and knows only that
a turn ended. It cannot tell an idle boundary from a waited-on human, so writing
from it would manufacture exactly the claim :mod:`agctl.state`'s docstring refuses
to invent — a phase nobody chose. The session supplies its own phase, and the
verb's job is to make that supply cheap, validating and durable:

* ``PREFIX``-shaped, rendered by the one renderer in :mod:`agctl.state` (so a
  hand-typed line and an emitted one cannot drift);
* refused, not coerced, when the phase is outside the closed set or ``next``
  breaks its two rules — a refusal that names the alternatives is the whole
  point of a closed vocabulary;
* appended to one file per session, so the LAST line is that session's claim and
  a reader never has to scan a transcript.

One file per session, not one per estate: two controllers writing one file would
interleave, and the last-line rule would then answer about whichever wrote last.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cli_extended import CliFailure, CliIdentity, CliRegistry, CliRuntime, OptionSpec, VerbSpec, VerbGroup

from . import config as ag_config
from . import state

PROG = "agctl"


def _state_dir() -> Path:
    """Where the per-session state files live.

    Derived from the same resolved controller home every other verb uses, so a
    caller that has set ``CONTROLLER_HOME`` (or ``AGCTL_TOML``'s home) writes and
    reads the SAME directory rather than a second estate's.
    """

    return Path(str(ag_config.load().home)) / "state"


def state_path(session: str) -> Path:
    """The file holding this session's claims. The id is validated first.

    ``state.SessionState`` refuses whitespace and quotes in a session id; the
    same token is a FILENAME here, so this additionally refuses ``/`` and ``\\``
    the way the job registry does — a session id may not be a path.
    """

    # The shape rules (non-empty, no whitespace, no quote) belong to the vocabulary's
    # own constructor, which every caller must go through anyway; repeating them here
    # would be a second copy that no test can reach. Only the FILENAME rule is new.
    if any(character in session for character in "/\\") or session.startswith("."):
        raise state.StateError(f"session {session!r} must be a plain name, not a path")
    return _state_dir() / f"{session}.state"


def read(path: Path) -> state.SessionState | None:
    """The last claim in this session's file, or ``None`` when it has never spoken.

    ``None`` is a real answer ("this session never said") and every caller must
    render it as ``unknown`` — never as the default phase, which would claim work
    is happening. A file that does not exist yet is the same answer, not an error.
    """

    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return state.last_claim(text)


def append(path: Path, claim: state.SessionState, *, at: str | None = None) -> str:
    """Append the rendered line and return it. Creates the directory, never the claim.

    The write is a single append: two sessions have separate files, and a reader
    that arrives mid-write sees an incomplete line and skips it, which is why
    :func:`state.last_state_line` matches whole lines only.
    """

    rendered = claim.render(at=at)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as target:
        target.write(rendered + "\n")
    return rendered


STATE_SUFFIX = ".state"


def sessions() -> tuple[list[state.SessionState], str]:
    """Every session's LAST claim, newest first, plus the reason none could be listed.

    AGC-25's console half needs this and NOTHING had it: `emit` writes one file per session and
    `show` reads exactly the session it is asked for, so no reader could answer the operator's
    actual question -- *where is ANY session* -- without being handed a session id first. A
    consumer that must already know every name cannot discover one it was not told about, which
    is the same "the session existed and was invisible" failure AGC-23 measured in the pi stores.

    The directory is a SOURCE, so an unreadable one is reported as the reason and an empty list,
    never as "no sessions" -- `agctl sessions` already sets that precedent for its two stores.

    A file that does not parse is skipped rather than fatal: a half-written claim is not a claim
    (the rule `read` already applies per file), and one broken session must not hide the others.
    """

    directory = _state_dir()
    # An ABSENT directory is a real answer -- a controller that never emitted has none -- so it
    # returns no rows and NO reason. A PRESENT one that cannot be read is the opposite fact, and
    # the two must not collapse into one another.
    if not directory.exists():
        return [], ""
    # `iterdir`, NOT `glob`: `Path.glob` SWALLOWS OSError and yields nothing, so an unreadable
    # directory would render as "no session has spoken" -- the absence-for-emptiness answer this
    # module exists to refuse. Measured: `Path('/tmp/x/non-dir').glob('*.state')` returns `[]`
    # without raising, and a `chmod 000` directory does the same.
    try:
        entries = sorted(
            entry for entry in directory.iterdir() if entry.name.endswith(STATE_SUFFIX)
        )
    except OSError as error:
        return [], f"cannot read {directory}: {error}"
    claims: list[state.SessionState] = []
    for entry in entries:
        claim = read(entry)
        if claim is None:
            continue
        claims.append(claim)
    # Newest first, and a claim with no `at` sorts LAST rather than first: an older writer's
    # claim is not evidence of being the most recent one.
    claims.sort(key=lambda claim: (claim.at or "", claim.session), reverse=True)
    return claims, ""


def list_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    claims, detail = sessions()
    payload = {
        "schema": "agctl-state-list/1",
        # The reason an unreadable directory could not be listed, so a consumer can tell
        # "no session has spoken" from "I could not look" -- the absence-for-emptiness rule.
        "detail": detail,
        "sessions": [
            {
                "session": claim.session,
                "at": claim.at,
                "phase": claim.phase,
                "next": claim.next,
                # The two questions the vocabulary answers, per session, still marked as CLAIMS:
                # every console consumer scores file and git evidence beside them.
                "compacts_cheaply": claim.compacts_cheaply,
                "awaits_human": claim.awaits_human,
            }
            for claim in claims
        ],
    }
    if runtime.json_mode:
        runtime.output.primary(payload)
        return 0
    if detail:
        runtime.output.primary(f"UNKNOWN {detail}")
        return 0
    if not claims:
        runtime.output.primary("no session has claimed a state")
        return 0
    runtime.output.primary(
        "\n".join(
            f"{claim.phase:20} {claim.session}"
            + (f" at={claim.at}" if claim.at else " at=unknown")
            + (f' next="{claim.next}"' if claim.next else "")
            for claim in claims
        )
    )
    return 0


def emit_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    session = args.session or os.environ.get("CTL_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        raise CliFailure(
            "no session id: pass --session <id> or set CTL_SESSION_ID",
            exit_code=2,
        )
    try:
        claim = state.SessionState(session=session, phase=args.phase, next=args.next or "")
        # The stamp is validated here, BEFORE anything is written, so a bad --at is a
        # named refusal (exit 2) instead of a traceback after the file is touched.
        rendered = claim.render(at=args.at)
        path = state_path(session)
    except state.StateError as error:
        raise CliFailure(str(error), exit_code=2) from error
    rendered = append(path, claim, at=args.at)
    payload = {"schema": "agctl-state-claim/1", "path": str(path), "line": rendered}
    runtime.output.primary(payload if runtime.json_mode else rendered)
    return 0


def show_view(args: argparse.Namespace, runtime: CliRuntime) -> int:
    session = args.session or os.environ.get("CTL_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        raise CliFailure("no session id: pass --session <id> or set CTL_SESSION_ID", exit_code=2)
    try:
        path = state_path(session)
    except state.StateError as error:
        raise CliFailure(str(error), exit_code=2) from error
    claim = read(path)
    if claim is None:
        payload: object = {
            "schema": "agctl-state-claim/1",
            "session": session,
            "path": str(path),
            "claim": None,
            "phase": "unknown",
        }
        runtime.output.primary(
            payload if runtime.json_mode else f"session {session} has claimed no state (unknown)"
        )
        return 0
    payload = {
        "schema": "agctl-state-claim/1",
        "session": claim.session,
        "path": str(path),
        "claim": claim.render(at=claim.at),
        "phase": claim.phase,
        "next": claim.next,
        # The two questions the vocabulary exists to answer, answered from the claim
        # and marked as CLAIMS: every consumer still scores file and git evidence.
        "compacts_cheaply": claim.compacts_cheaply,
        "awaits_human": claim.awaits_human,
    }
    runtime.output.primary(
        payload
        if runtime.json_mode
        else (
            f"{claim.render(at=claim.at)}\n"
            f"  compacts_cheaply={str(claim.compacts_cheaply).lower()} "
            f"awaits_human={str(claim.awaits_human).lower()}"
        )
    )
    return 0


def build_state_cli(parent_identity: CliIdentity):
    """Build the delegated child registry used by ``agctl state``."""

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: session state word",
        PROG,
    )
    registry = CliRegistry(
        identity,
        prog=f"{PROG} state",
        description=(
            "Record or read a session's own state word. `emit` is the one writing verb in "
            "agctl; `show` is read-only and answers with phase=unknown when a session has "
            "never spoken."
        ),
        logging_logger=PROG,
        unexpected_exceptions="report",
        expected_exceptions=(state.StateError,),
    )
    registry.register(
        VerbSpec(
            "emit",
            description="append this session's state as its LAST line; phase is a CLOSED set and next is at "
            f"most {state.NEXT_LIMIT} characters with no double quote",
            group=VerbGroup.MODIFICATION.value,
            examples=(
                'agctl state emit --phase AT-BOUNDARY --next "AGC-13 landed; next is the emitter verb"',
                'agctl state emit --session S --phase AWAITING-DECISION --next "operator ruling on the storage shape"',
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--phase",),
                    "one of: " + ", ".join(state.PHASES),
                    group="INPUT",
                    metavar="PHASE",
                    parser_kwargs={"required": True},
                ),
                OptionSpec(
                    ("--next",),
                    "the next step, at most %d characters (a step, not a paragraph)" % state.NEXT_LIMIT,
                    group="INPUT",
                    metavar="TEXT",
                ),
                OptionSpec(
                    ("--session",),
                    "this session's id (default: $CTL_SESSION_ID, then $CLAUDE_CODE_SESSION_ID)",
                    group="INPUT",
                    metavar="ID",
                ),
                OptionSpec(
                    ("--at",),
                    "the UTC instant to stamp (default: now); a claimed time is not evidence of arrival",
                    group="INPUT",
                    metavar="UTC",
                ),
            ),
            handler=emit_view,
        )
    )
    registry.register(
        VerbSpec(
            "show",
            description="print this session's last claim, phase=unknown when it has never spoken (read-only)",
            group=VerbGroup.EXPLORATION.value,
            examples=("agctl state show", "agctl state show --session S --json"),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--session",),
                    "this session's id (default: $CTL_SESSION_ID, then $CLAUDE_CODE_SESSION_ID)",
                    group="INPUT",
                    metavar="ID",
                ),
            ),
            handler=show_view,
        )
    )
    registry.register(
        VerbSpec(
            "list",
            description="print every session's last claim, newest first, with the two questions answered "
            "per session; UNKNOWN when the state directory cannot be read (read-only)",
            group=VerbGroup.EXPLORATION.value,
            examples=("agctl state list", "agctl state list --json"),
            include_progress=False,
            handler=list_view,
        )
    )
    return registry.build()
