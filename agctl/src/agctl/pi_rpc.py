"""Live per-model effort support, from pi's own RPC introspection (AGC-6, DESIGN §5.4).

**Why this module exists, and why it took until now.** AGC-6's blocker was stated as
"`get_available_thinking_levels` has no entry point anywhere in this tree". It does:
`pi --mode rpc` (measured on pi 1.10.0, 2026-12-15) accepts

    {"type": "set_model", "provider": "openai-codex", "modelId": "gpt-6-luna", "id": "..."}
    {"type": "get_available_thinking_levels", "id": "..."}

on stdin and answers each with one `{"id": ..., "type": "response", "command": ..., ...}`
line, correlated by `id` (responses are ASYNCHRONOUS, so arrival order proves nothing).
That is the entry point, and this module is the adapter it was waiting for.

**The RPC answer is authoritative over any configured `thinkingLevelMap`** (DESIGN §5.4
source 2, with a measured disagreement on record: an OpenDesign model's map hides
`minimal`/`xhigh` and marks `medium` null, while the RPC reports `medium`). So nothing in
this module ever reads a `thinkingLevelMap` to decide legality -- doing so is a defect
against §5.1/§5.4, not an optimisation.

**Where the answer cannot be had, the answer is `unknown` with the REASON** (§5.3's
milestone-1 contract). Four distinct ways to be unknown, each kept separate because they
mean different things to an operator: the model was refused, the introspection was refused,
the provider was unreachable, or pi's answer could not be read. A `set_model` success is
not evidence that a model is SERVED -- the subscription can accept the switch and then
refuse generation -- so this module reports what it measured and never upgrades a probe
into a usability claim.

**No generation, no tokens.** `set_model` and `get_available_thinking_levels` resolve and
report; they spend nothing. The child is shut down the documented way, by closing stdin
(the same rule `pi-rpc-driver.py` keeps), and never by a signal.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

from .capability import ALL_EFFORTS

# The closed set of ways an introspection can fail. The reason text travels with the state
# rather than being flattened, because "the model was refused" and "pi could not be run"
# send an operator to different places.
KNOWN = "known"
MODEL_REFUSED = "model-refused"
INTROSPECTION_REFUSED = "introspection-refused"
UNREACHABLE = "unreachable"
UNREADABLE = "unreadable"

RESULT_STATES = frozenset({KNOWN, MODEL_REFUSED, INTROSPECTION_REFUSED, UNREACHABLE, UNREADABLE})

# Bounded because this is a read-only probe, not a run: an introspection that has not
# answered in this many seconds is `unreachable`, not something to wait longer for.
PROBE_TIMEOUT_S = 120
# The two commands this module sends. Kept as functions so a test asserts the exact bytes
# and the request ids it will correlate against.
SET_MODEL = "set_model"
THINKING_LEVELS = "get_available_thinking_levels"


@dataclass(frozen=True)
class EffortIntrospection:
    """One `(provider, model)` effort-support answer, with the evidence that produced it.

    `levels` is the harness's own answer and is `None` for every state except `known`.
    `detail` carries what pi said, so an operator reads `Unknown command` or a refusal
    text rather than a paraphrase this module invented.
    """

    provider: str
    model: str
    state: str
    levels: tuple[str, ...] | None
    detail: str | None
    agent_dir: str | None


def request_set_model(provider: str, model: str, request_id: str) -> dict[str, object]:
    """The exact `set_model` record. `modelId` is pi's field name, not ours."""

    return {"type": SET_MODEL, "provider": provider, "modelId": model, "id": request_id}


def request_thinking_levels(request_id: str) -> dict[str, object]:
    """The exact introspection record."""

    return {"type": THINKING_LEVELS, "id": request_id}


def probe_argv() -> list[str]:
    """The child's argv, as a FUNCTION so a test pins every element.

    `--no-mcp` and `--no-skills` keep the probe from loading machinery it does not use: an
    extension can change what models are offered, so a probe that loaded them would answer a
    question about a configuration this module did not choose.
    """

    return ["pi", "--mode", "rpc", "--no-mcp", "--no-skills"]


def environment(agent_dir: str, base: Mapping[str, str]) -> dict[str, str]:
    """`PI_CODING_AGENT_DIR` SET and `HOME` never rewritten -- AGC-8's measured method.

    A probe written with `HOME=<agent dir>` answers `not_ready` for a healthy account: pi
    selects its credential file from `PI_CODING_AGENT_DIR`. The same wrong-method hazard
    applies here, so this function is the ONE place the environment is built.
    """

    env = {key: value for key, value in base.items() if key != "PI_CODING_AGENT_DIR"}
    env["PI_CODING_AGENT_DIR"] = agent_dir
    return env


def _encode(request: Mapping[str, object]) -> str:
    return json.dumps(request, sort_keys=True, separators=(",", ":")) + "\n"


def responses(answer: str) -> dict[str, dict[str, object]]:
    """Every `response` line from pi, keyed by the `id` this module sent.

    Correlated by id and never by order (responses are asynchronous), and every non-response
    line -- `thinking_level_changed`, an agent event, junk -- is ignored rather than
    mistaken for an answer. Unparseable lines are ignored here; "pi said nothing usable" is
    decided once, by the caller, from the dictionary being empty.
    """

    found: dict[str, dict[str, object]] = {}
    for line in answer.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            document = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(document, dict) or document.get("type") != "response":
            continue
        request_id = document.get("id")
        if isinstance(request_id, str):
            found[request_id] = document
    return found


def interpret(
    answer: str, *, provider: str, model: str, agent_dir: str | None
) -> EffortIntrospection:
    """Turn pi's whole answer into ONE closed state, keeping the reason for every failure.

    The order matters and is deliberate: a REFUSED `set_model` is `model-refused` even
    though the introspection (asked unconditionally, so one child answers both) may have
    succeeded -- the model is what the caller asked about, so a model it cannot select is
    the answer, not a detail. An introspection failure then names its own state.
    """

    found = responses(answer)
    model_answer = found.get(SET_MODEL_REQUEST_ID)
    levels_answer = found.get(THINKING_LEVELS_REQUEST_ID)
    if model_answer is None and levels_answer is None:
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREADABLE,
            levels=None,
            detail="pi answered no correlated response; the probe is not evidence",
            agent_dir=agent_dir,
        )
    if model_answer is not None and not model_answer.get("success"):
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=MODEL_REFUSED,
            levels=None,
            detail=_error_text(model_answer, "set_model was refused"),
            agent_dir=agent_dir,
        )
    if levels_answer is None:
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=INTROSPECTION_REFUSED,
            levels=None,
            detail="pi answered set_model but no thinking-level response",
            agent_dir=agent_dir,
        )
    if not levels_answer.get("success"):
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=INTROSPECTION_REFUSED,
            levels=None,
            detail=_error_text(levels_answer, "thinking-level introspection was refused"),
            agent_dir=agent_dir,
        )
    data = levels_answer.get("data")
    raw = data.get("levels") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not all(isinstance(level, str) for level in raw):
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREADABLE,
            levels=None,
            detail="thinking-level response carried no usable `levels` list",
            agent_dir=agent_dir,
        )
    unknown = [level for level in raw if level not in ALL_EFFORTS]
    if unknown:
        # A level outside the closed vocabulary means pi and this module disagree about what
        # the vocabulary IS. Reporting it as a supported level would let a route name it and
        # a launch refuse it later; the honest answer is that this answer is not understood.
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREADABLE,
            levels=None,
            detail=(
                "pi reported level(s) outside the closed vocabulary: "
                f"{', '.join(unknown)}"
            ),
            agent_dir=agent_dir,
        )
    return EffortIntrospection(
        provider=provider,
        model=model,
        state=KNOWN,
        levels=tuple(raw),
        detail=None,
        agent_dir=agent_dir,
    )


def _error_text(answer: Mapping[str, object], fallback: str) -> str:
    """pi's own `error` when it gave one, so the caller reads the harness's words."""

    error = answer.get("error")
    return fallback if error is None else str(error)


# Request ids are module constants so `interpret` can correlate without the caller repeating
# them, and so a test can assert the exact id it is keyed on.
SET_MODEL_REQUEST_ID = "agctl-set-model"
THINKING_LEVELS_REQUEST_ID = "agctl-thinking-levels"


def _run_probe(argv: list[str], env: Mapping[str, str], stdin_text: str) -> tuple[int, str]:
    """Run the child once, write the two requests, close stdin, read the whole answer.

    `subprocess.run` closes stdin at EOF, which is the documented shutdown for `pi --mode
    rpc`; no signal is sent and no process is killed. A timeout is `unreachable` rather than
    a hung probe: the child is killed BY THE STANDARD LIBRARY on timeout, which this module
    then reports as a fact about the probe -- not as a fact about the model.
    """

    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_S,
            env=dict(env),
            input=stdin_text,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return -1, f"pi could not be run ({error})"
    return completed.returncode, completed.stdout


def introspect(
    provider: str,
    model: str,
    *,
    agent_dir: str,
    env: Mapping[str, str],
    run: Callable[[list[str], Mapping[str, str], str], tuple[int, str]] | None = None,
) -> EffortIntrospection:
    """One `(provider, model)` answer. A missing agent dir is an `unreachable`, not a probe.

    The directory is checked first for the same reason `pi.check` checks it: pi would answer
    `not_configured` for a path it never reached, and "that directory does not exist" is the
    sharper fact.
    """

    from pathlib import Path

    if not Path(agent_dir).is_dir():
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREACHABLE,
            levels=None,
            detail=f"the agent directory {agent_dir} does not exist",
            agent_dir=agent_dir,
        )
    stdin_text = _encode(request_set_model(provider, model, SET_MODEL_REQUEST_ID)) + _encode(
        request_thinking_levels(THINKING_LEVELS_REQUEST_ID)
    )
    runner = _run_probe if run is None else run
    try:
        exit_code, answer = runner(probe_argv(), environment(agent_dir, env), stdin_text)
    except OSError as error:
        # A runner that cannot start the child is `unreachable`, exactly like `_run_probe`
        # reporting one. Catching it HERE as well means the injected seam and the real one
        # share one contract: neither can raise out of `introspect` on a probe failure.
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREACHABLE,
            levels=None,
            detail=f"pi could not be run ({error})",
            agent_dir=agent_dir,
        )
    if exit_code != 0 and not answer.strip():
        # A non-zero exit with an answer is NOT unreachable: pi can refuse one command and
        # still answer, and the refusal is the more specific fact. This branch is only the
        # child that produced nothing at all.
        return EffortIntrospection(
            provider=provider,
            model=model,
            state=UNREACHABLE,
            levels=None,
            detail=f"pi exited {exit_code} without answering",
            agent_dir=agent_dir,
        )
    return interpret(answer, provider=provider, model=model, agent_dir=agent_dir)


def payload(results: Iterable[EffortIntrospection]) -> dict[str, object]:
    """The JSON form: the closed state, the harness's own levels, and the reason."""

    rows = list(results)
    return {
        "schema": "agctl-pi-effort/1",
        "models": [
            {
                "provider": row.provider,
                "model": row.model,
                "state": row.state,
                "levels": None if row.levels is None else list(row.levels),
                "detail": row.detail,
                "agent_dir": row.agent_dir,
            }
            for row in rows
        ],
    }


def render(results: Iterable[EffortIntrospection]) -> str:
    """Human rows, one per model: the state first, then only the evidence that exists."""

    rows = list(results)
    if not rows:
        return "no model was asked about"
    lines: list[str] = []
    for row in rows:
        label = f"{row.provider}/{row.model}"
        if row.state == KNOWN:
            lines.append(f"{label}  {', '.join(row.levels or ())}")
            continue
        # The reason is the whole value of an unknown answer, so it is never omitted.
        lines.append(f"{label}  unknown ({row.state}): {row.detail}")
    return "\n".join(lines)
