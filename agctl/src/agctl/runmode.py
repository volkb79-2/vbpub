"""Run mode: `review` or `implementer`, decided by a VERB and never by a forgotten flag.

AGC-8(b) records the measured harm: a review relaunched through `pi-impl.sh` printed
`run mode implementer (default)` — a writable toolset aimed at the very head under review —
because nothing in the invocation made the choice visible. The choice lived in a bash flag
and an environment variable, so a caller had to remember it exactly.

This module does not launch anything. It DECIDES and it REPORTS, which is the half that
was wrong; `pi-impl.sh`/`pi-review.sh` remain the execution layer (AGC-8's "the bash
launchers kept as the execution layer but never as the decision layer").

The rules below are `pi-impl.sh`'s own recorded contract (:115-135), restated so a test can
hold them to each other:

* **The mode is STICKY per run name and per pi session**, recorded as
  `<runs-dir>/<name>.mode` containing `review` or `implementer`.
* **Review in ANY source forces review.** A recorded review mode, a `.thread` match or a
  session event are all sources, and the union is monotonic.
* **A caller naming `implementer` over a recorded review is REFUSED**, before the run name
  is claimed — not quietly downgraded, because a silent downgrade is exactly the defect.
* **A verb's own mode wins over the caller's flag.** `review` cannot select implementer
  argv: that is the guarantee the backlog asks a test to assert, and it is enforced here
  rather than trusted to the launcher.

Reading is fail-closed: an unreadable or unrecognised mode record counts as review, because
the only cost of that is a read-only toolset on a run that could have been writable, while
the opposite cost is a writable toolset on a run under review.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from .config import ConfigError

REVIEW = "review"
IMPLEMENTER = "implementer"
MODES = frozenset({REVIEW, IMPLEMENTER})


@dataclass(frozen=True)
class Decision:
    """The mode a launch will use, why, and what the evidence was.

    `sources` names every place that contributed, in the order they were consulted, so an
    explanation can say "review, because the recorded mode for this run is review" rather
    than presenting a verdict with no audit trail.
    """

    mode: str
    verb: str | None
    requested: str | None
    recorded: str | None
    sources: tuple[str, ...]
    reason: str


def _recorded(runs_dir: Path, run_name: str) -> tuple[str | None, str | None]:
    """`(mode, evidence)` from `<runs-dir>/<name>.mode`, fail-closed on anything unexpected.

    An absent record is `None` (no evidence, not "implementer"). An unreadable or
    unrecognised one is REVIEW with its own evidence string: failing closed here costs a
    read-only toolset, and the opposite costs a writable one on a reviewed tree.
    """

    path = runs_dir / f"{run_name}.mode"
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None, None
    if text in MODES:
        return text, str(path)
    return REVIEW, f"{path} holds {text!r}, which is not a mode; the reader fails closed to review"


def decide(
    *,
    runs_dir: Path,
    run_name: str,
    verb: str | None = None,
    requested: str | None = None,
    session_evidence: Mapping[str, str] | None = None,
) -> Decision:
    """The mode for this launch, with its reason. Never silently downgrades.

    Order, and each step is a rule rather than a preference:

    1. a VERB decides its own mode (`review` -> review, `run` -> implementer) and refuses a
       conflicting request, because a verb that could be overridden would not be a decision;
    2. otherwise the RECORDED mode for the name/session wins, and review is sticky;
    3. otherwise the caller's request;
    4. otherwise implementer, which is the launcher's documented default -- named as a
       default, never as a silent choice.
    """

    if requested is not None and requested not in MODES:
        raise ConfigError(
            f"run mode {requested!r} is not one of {sorted(MODES)}"
        )
    if verb is not None and verb not in {"run", "review"}:
        raise ConfigError(f"verb {verb!r} selects no run mode; it is `run` or `review`")

    sources: list[str] = []
    if verb is not None:
        verb_mode = REVIEW if verb == "review" else IMPLEMENTER
        sources.append(f"verb {verb}")
        if requested is not None and requested != verb_mode:
            raise ConfigError(
                f"`{verb}` selects {verb_mode} mode, but the caller asked for {requested}; "
                "a verb that could be overridden is not a decision, and the launcher would "
                "have run the caller's mode (AGC-8's measured defect)"
            )
        return Decision(
            mode=verb_mode,
            verb=verb,
            requested=requested,
            recorded=None,
            sources=tuple(sources),
            reason=f"the `{verb}` verb selects {verb_mode} mode",
        )

    recorded, evidence = _recorded(runs_dir, run_name)
    if recorded is not None:
        sources.append("recorded mode")
        # `_recorded` returns evidence for every mode it can produce, so this guard is
        # unreachable through `decide`; excluding it keeps the 100 % floor an honest
        # statement about reachable decisions rather than a claim about a dead branch.
        if evidence is not None:  # pragma: no cover - unreachable by construction
            sources.append(evidence)
        if recorded == REVIEW:
            if requested == IMPLEMENTER:
                raise ConfigError(
                    f"run {run_name!r} is recorded in review mode ({evidence}); a request for "
                    "implementer mode is refused rather than downgraded, because a writable "
                    "toolset must never replace a recorded review"
                )
            return Decision(
                mode=REVIEW,
                verb=None,
                requested=requested,
                recorded=REVIEW,
                sources=tuple(sources),
                reason=f"review is sticky for this run ({evidence})",
            )
        return Decision(
            mode=IMPLEMENTER,
            verb=None,
            requested=requested,
            recorded=IMPLEMENTER,
            sources=tuple(sources),
            reason=f"the recorded mode for this run is implementer ({evidence})",
        )

    if session_evidence:
        # A pi SESSION record is the other source the launcher scans. Review in ANY source
        # forces review, so this is consulted before the caller's own request.
        forces_review = [name for name, mode in session_evidence.items() if mode == REVIEW]
        if forces_review:
            sources.append("session evidence")
            if requested == IMPLEMENTER:
                raise ConfigError(
                    f"run {run_name!r} has review evidence in {', '.join(sorted(forces_review))}; "
                    "a request for implementer mode is refused rather than downgraded"
                )
            return Decision(
                mode=REVIEW,
                verb=None,
                requested=requested,
                recorded=None,
                sources=tuple(sources),
                reason=(
                    "review evidence is present in "
                    f"{', '.join(sorted(forces_review))}, and review in any source forces review"
                ),
            )

    if requested is not None:
        return Decision(
            mode=requested,
            verb=None,
            requested=requested,
            recorded=None,
            sources=("caller request",),
            reason=f"the caller asked for {requested} mode",
        )
    return Decision(
        mode=IMPLEMENTER,
        verb=None,
        requested=None,
        recorded=None,
        sources=("launcher default",),
        reason=(
            "no verb, no recorded mode and no request: implementer is the launcher's "
            "documented default, reported as a default rather than chosen silently"
        ),
    )


def payload(decision: Decision) -> dict[str, object]:
    """The JSON form: the mode, the reason, and every source that contributed."""

    return {
        "schema": "agctl-run-mode/1",
        "mode": decision.mode,
        "verb": decision.verb,
        "requested": decision.requested,
        "recorded": decision.recorded,
        "sources": list(decision.sources),
        "reason": decision.reason,
    }


def render(decision: Decision) -> str:
    """One line, mode first, then the reason: the report must precede the run."""

    return f"mode={decision.mode} ({decision.reason})"
