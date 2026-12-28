#!/usr/bin/env python3
"""``ctl-relaunch-run.py`` — the DETACHED helper that carries a relaunch request out (AGC-26 want 2).

`ctl relaunch` (want 1) writes one marker and exits. This is the other half: it waits for
the pane named in that marker to reach an IDLE boundary, asks the harness to exit with
**that harness's own verb**, waits for the pane to go DEAD, and respawns it with the route
the marker names.

THE ORDER IS THE WHOLE PROBLEM, and it is the same three steps `route-relaunch.sh` performs
for a self-restart. The difference is only WHO asks: there the request came from the
controller's own limit decision, here it comes from the session's marker. That is why the
relaunch itself is DELEGATED to `route-relaunch.sh` rather than reimplemented — a second
implementation of "ask, wait, relaunch" is a second place for the order to be wrong.

WHAT THIS HELPER NEVER DOES, and every line of it is deliberate:
  * it never SENDS A SIGNAL. The exit is `/exit` (claude) or `/quit` (pi), typed at an
    idle prompt — never a `kill`, because the PID may be someone else's (the devcontainer's
    PID-1 lesson, paid for once already);
  * it never types into a pane that is not IDLE. A draft, a dialog, a busy marker, or a
    pane it cannot read is a REFUSAL (exit 3): a wrong idle read kills a mid-work session;
  * it never relaunches onto the DEFAULT. The route comes from the marker, and a marker
    that names no provider/model/effort is a refusal rather than an env-file fallback --
    which is the AGC-31 defect one layer up.

THE MARKER IS THE RECEIPT, and this helper keeps it honest:
    PENDING  nobody had claimed it
    TAKEN    THIS helper holds it; its pid and kernel start ticks are recorded, so a
             reader can tell a live helper from a recycled pid (lib.sh's discipline)
    DONE     terminal: the harness exited and the pane was respawned
    REFUSED  terminal: nothing was touched, and the reason is a field
Because DONE/REFUSED exist, a successful relaunch no longer reads `orphaned` the moment
this process exits — which is the same word a CRASHED helper leaves.

Usage:
    ctl-relaunch-run.py <marker> [--log FILE] [--defaults PATH] [--rehearse]

THE WAITS ARE CONFIGURATION, not literals here: they are read from `.env.controller`
through ctl-compact.py's one parser (`CTL_RELAUNCH_IDLE_TRIES`, `_POLL_SECONDS`,
`_DEAD_TRIES`, `_EXIT_TRIES`), and a missing one REFUSES rather than guessing.
`ctl-pane.sh` shipped its two cadences inline and the suite lane caught it (AGC-19).

Exit codes:
    0  the session exited and the pane was respawned (marker DONE)
    2  bad arguments, an unreadable marker, or a marker that names no route/pane/harness
    3  the pane never reached an idle boundary (marker REFUSED; nothing typed)
    4  the marker was already TAKEN/DONE/REFUSED (nothing done) — or the executor refused
    5  the pane never went dead after the exit verb was typed (marker REFUSED; the session
       is left running and a human must look)
    6  the relaunch itself failed (marker REFUSED; the pane is DEAD and running nothing)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
# The exit verbs are the HARNESS's own and are NOT guessed from the pane's current command:
# after a harness exits, the pane holds a shell or a corpse, so `#{pane_current_command}` is
# no longer evidence of which program it was (the reason route-relaunch.sh takes `--quit`).
EXIT_VERBS = {"claude": "/exit", "pi": "/quit"}


def _load(name: str, filename: str) -> Any:
    """Load a sibling by PATH: the verbs are hyphenated, not importable module names.

    Loaded rather than copied because each file is the ONE authority on its own facts —
    ctl-relaunch.py on the marker vocabulary, ctl-compact.py on what "idle" means. A second
    copy here would drift from the file whose comment already warns that two tools disagreeing
    about "idle" is how text lands in a running turn.
    """

    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise SystemExit(f"ctl-relaunch-run: cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    # REGISTERED BEFORE EXECUTION, as the import machinery itself does: the loaded file may look
    # itself up in sys.modules while it imports (ctl-compact.py does, under SHARED_MODULE_NAME),
    # and an empty registry turns that into a KeyError that kills the verb before main().
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # A failed load is not a module; drop it so the next caller cannot get a partial one.
        sys.modules.pop(name, None)
        raise
    return module


ctl_relaunch = _load("ctl_relaunch_request_source", "ctl-relaunch.py")
ctl_compact_markers = _load("ctl_compact_markers_source", "ctl-compact.py")
Refusal = ctl_compact_markers.Refusal


def log_line(path: Path | None, text: str, now: str) -> None:
    """One timestamped line, to stderr always and to the log file when a caller gave one."""

    line = f"{now} {text}"
    print(f"ctl-relaunch-run: {text}", file=sys.stderr)
    if path is not None:
        try:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            # The log is a convenience. A log that cannot be written must not abort a helper
            # mid-relaunch: the MARKER is the receipt and it is written through its own
            # atomic path next to every state change below.
            pass


def stamp() -> str:
    import datetime as dt

    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_marker(path: Path, fields: dict[str, str], state: str, extra: dict[str, str] | None = None) -> None:
    """Rewrite the marker in its one format: state word first, then KEY=value lines."""

    body = [f"STATE={state}"]
    body.extend(f"{key}={value}" for key, value in fields.items())
    if extra:
        body.extend(f"{key}={value}" for key, value in extra.items())
    ctl_relaunch.write_atomic(path, "\n".join(body) + "\n")


def marker_route(fields: dict[str, str]) -> tuple[str, str, str]:
    return (
        fields.get("ROUTE_PROVIDER", ""),
        fields.get("ROUTE_MODEL", ""),
        fields.get("ROUTE_THINKING", ""),
    )


def check_pane_id(pane: str) -> str:
    if not re.match(r"^%[0-9]+$", pane):
        raise Refusal(f"the marker names pane {pane!r}, which is not a tmux pane id (%N)")
    return pane


def tmux(*argv: str) -> str:
    """DELEGATE to ctl-compact.py's one tmux wrapper, which owns the SOCKET discipline.

    Not a copy: that wrapper puts an EXPLICIT `-S $CONTROLLER_TMUX_SOCKET` on the command
    when the caller names one, and it documents why `TMUX_TMPDIR` is not a boundary
    (measured 2026-12-14: a "isolated" test still reached the operator's live server). A
    second wrapper here would be a second place for that lesson to be forgotten.
    """

    return ctl_compact_markers.tmux(*argv)


def pane_command(pane: str) -> str:
    """Whether the pane EXISTS, and what runs in it. A missing pane is a refusal, not a guess."""

    try:
        return ctl_compact_markers.pane_command(pane).strip()
    except Refusal as error:
        raise Refusal(f"can't find pane {pane}: {error}") from error


def pane_dead(pane: str) -> bool:
    try:
        if tmux("display-message", "-p", "-t", pane, "#{pane_dead}").strip() == "1":
            return True
        # CTL-239: the pane-died hook respawns a live shell within one tmux tick, so the
        # transient pane_dead=1 can be missed; @vbpub_harness_exited=1 is the durable exit
        # evidence and is cleared again by the launcher that respawns the harness.
        return tmux("display-message", "-p", "-t", pane, "#{@vbpub_harness_exited}").strip() == "1"
    except Refusal as error:
        raise Refusal(f"can't read pane {pane}: {error}") from error


def ask_exit(pane: str, verb: str, tries: int, poll: float, log: Path | None, say: Any) -> None:
    """Type the harness's own exit verb, retrying only while the pane does not accept input."""

    if not re.match(r"^/[a-z][a-z0-9-]{0,15}$", verb):
        raise Refusal(f"the exit verb must be a slash command like /exit, not {verb!r}")
    say(f"asking the session in {pane} to exit with {verb}")
    for _ in range(tries):
        try:
            tmux("send-keys", "-t", pane, verb, "Enter")
            return
        except Refusal:
            import time

            time.sleep(poll)
    raise Refusal(f"could not type {verb} into {pane} (the pane may not exist)")


def wait_dead(pane: str, tries: int, poll: float, say: Any) -> bool:
    import time

    for _ in range(tries):
        if pane_dead(pane):
            return True
        time.sleep(poll)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl-relaunch-run",
        description="Carry out a relaunch request: wait for an idle boundary, ask the harness "
                    "to exit with its own verb, wait for the pane to go dead, respawn it.",
    )
    parser.add_argument("marker", metavar="MARKER", help="the request marker to carry out")
    parser.add_argument("--log", default="", metavar="FILE", help="append progress here")
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="the controller defaults the CADENCES come from (default: this kit's)")
    parser.add_argument("--rehearse", action="store_true",
                        help="take the marker, log every step, and stop before typing or relaunching "
                             "(the only way to prove the order without a live session)")
    args = parser.parse_args(argv)

    marker = Path(args.marker).expanduser()
    defaults = Path(args.defaults).expanduser()
    log = Path(args.log).expanduser() if args.log else None
    now = stamp()
    say = lambda text: log_line(log, text, now)  # noqa: E731 — one-line, used everywhere

    if not marker.exists():
        raise Refusal(f"no relaunch request at {marker}; nothing to carry out")
    state, fields = ctl_relaunch.marker_state(marker)
    if state in ("taken", "done", "refused"):
        # A marker another helper holds, or one already finished, is NOT carried out again:
        # a second relaunch would respawn a session that is already running.
        raise Refusal(f"the request at {marker} is already {state}; nothing done", exit_code=4)
    if state == "orphaned":
        # A dead helper's marker is a human's to read: it may have died between steps.
        raise Refusal(f"the request at {marker} names a helper that is gone; inspect it, then "
                      "rewrite with `ctl relaunch --force` if the request still applies", exit_code=4)
    if state not in ("pending", "unreadable"):
        raise Refusal(f"the request at {marker} reads {state}; nothing done", exit_code=2)

    # EVERY refusal after this point — including a request that was never STARTABLE — leaves
    # REFUSED with its reason, because that is what the state means: a helper declined, and a
    # human must read WHY. A marker left PENDING would read as work still waiting to be done,
    # which is a different fact and one nobody could act on.
    try:
        pane = check_pane_id(fields.get("PANE", ""))
        harness = fields.get("HARNESS", "")
        verb = EXIT_VERBS.get(harness)
        if verb is None:
            raise Refusal(f"the marker names harness {harness!r}; the exit verb is known only for "
                          f"{sorted(EXIT_VERBS)}, and guessing it would type a string at the wrong program")
        provider, model, thinking = marker_route(fields)
        if not (provider and model and thinking):
            raise Refusal(f"the marker names no complete route (provider={provider!r} model={model!r} "
                          f"effort={thinking!r}); relaunching would land on the env DEFAULT, which can be "
                          "the account this request exists to leave")

        # THE CLAIM, after every READ and before every ACT. TAKEN records this helper's
        # identity, so a reader can tell a live claim from a recycled pid.
        write_marker(marker, fields, "TAKEN", {
            "OWNER_PID": str(os.getpid()),
            "OWNER_START_TICKS": start_ticks(),
            "TAKEN_AT": now,
        })
        say(f"took {marker} (pid {os.getpid()})")

        # THE CADENCES ARE CONFIGURATION, not literals in this file. `ctl-pane.sh` shipped its
        # two as inline fallbacks and the suite lane caught it (AGC-19, config-centralized);
        # this helper's four are the same class of estate policy — how long a controller waits
        # before concluding a pane will never settle — so they come from `.env.controller`
        # through ctl-compact.py's ONE parser, and a missing key REFUSES rather than guessing.
        # A refusal here is after the CLAIM, so it leaves REFUSED with its reason: a helper that
        # could not read its own knobs acted on nothing.
        caps = ctl_compact_markers.read_caps(defaults)
        ticks = caps["relaunch_idle_tries"]
        poll = float(caps["relaunch_poll_seconds"])
        dead_tries = caps["relaunch_dead_tries"]
        exit_tries = caps["relaunch_exit_tries"]

        # Is the pane RUNNING the harness the marker NAMES? This is a pre-flight CHECK, not the
        # source of the verb: the marker's harness decides the verb, and this decides whether the
        # pane agrees. Measured 2026-12-15: the check used to accept `claude`/`node`/`pi`
        # INDISCRIMINATELY, so a pi marker found in a claude pane (and the reverse) passed and the
        # helper would have typed the wrong program's exit verb — the very mistake
        # route-relaunch.sh's `--quit` exists to prevent. `node` is a claude pane: Claude Code runs
        # under node, and that is why ctl-compact.py's own preflight accepts both spellings.
        running = pane_command(pane)
        allowed = {"claude": ("claude", "node"), "pi": ("pi",)}.get(harness, ())
        if running not in allowed:
            raise Refusal(
                f"pane {pane} runs {running!r}, and the marker names {harness!r} "
                f"(a {harness} pane runs {allowed}); typing {verb} into the wrong program would "
                "leave a literal string in a session that is still running. Nothing typed"
            )

        # WAIT FOR AN IDLE BOUNDARY. The same classifier `ctl compact` and `ctl relaunch` use:
        # a busy pane, a draft, a dialog or an unreadable pane is NOT ready, and this waits
        # rather than types.
        import time

        # A RELAUNCH has a STRICTER bar than `ctl compact`, and `ctl-relaunch.py` already states
        # the reason: `ready` accepts `own_turn` (harness generating, empty prompt) because a
        # session compacting ITSELF is that state — but a relaunch EXITS the session, so an own
        # turn means ending a session mid-work. Measured 2026-12-15: a pane showing
        # `esc to interrupt` above an empty prompt returned ready=True, and this helper would
        # have typed /exit into a running turn. So the same three-term bar the request half uses.
        idle = False
        for _ in range(ticks):
            state_facts = ctl_compact_markers.pane_state(pane)
            if state_facts["idle"] and not state_facts["draft"] and not state_facts["dialog"]:
                idle = True
                break
            time.sleep(poll)
        if not idle:
            raise Refusal(f"pane {pane} never reached an idle boundary in {ticks} checks; nothing was typed "
                          "and the session is left running", exit_code=3)
        say(f"pane {pane} is idle; it runs {running}")

        if args.rehearse:
            say("--rehearse: stopping before the exit verb and the relaunch")
            write_marker(marker, fields, "PENDING", {})
            return 0

        ask_exit(pane, verb, exit_tries, poll, log, say)
        if not wait_dead(pane, dead_tries, poll, say):
            raise Refusal(f"pane {pane} was still alive after {dead_tries} checks following {verb}; "
                          "NOTHING was relaunched and the session is left running", exit_code=5)
        say(f"pane {pane} is dead; relaunching onto {provider}/{model} @ {thinking}")

        # The ACT of relaunching is route-relaunch.sh's, not a second copy here: it owns the
        # same ask/wait/relaunch order for the controller's limit-driven path, and the pane
        # is already dead, so its own ask+wait steps pass immediately.
        relaunch = Path(os.environ.get("CTL_RELAUNCH_RUN_EXECUTOR", str(SCRIPT_DIR / "route-relaunch.sh")))
        import subprocess

        completed = subprocess.run(
            [str(relaunch), pane,
             "--provider", provider, "--model", model, "--thinking", thinking,
             "--quit", verb, fields.get("SESSION", "")],
            capture_output=True, text=True, check=False,
        )
        if completed.returncode != 0:
            raise Refusal(
                f"the relaunch of {pane} failed (exit {completed.returncode}): "
                f"{completed.stderr.strip()}; the pane is DEAD and running nothing", exit_code=6)
        write_marker(marker, fields, "DONE", {"DONE_AT": stamp()})
        say(f"relaunched {pane}; marker is DONE")
        return 0
    except Refusal as refusal:
        # Every refusal leaves a TERMINAL state and its reason in the file. A helper that
        # simply exited would leave TAKEN, which reads `orphaned` seconds later — the same
        # word a crashed helper leaves, and a human could not tell the two apart.
        code = getattr(refusal, "exit_code", 2)
        write_marker(marker, fields, "REFUSED", {"REFUSED_AT": stamp(), "REFUSED_REASON": str(refusal)})
        say(f"REFUSED: {refusal}")
        return code


def start_ticks() -> str:
    """This helper's kernel start ticks, so a recycled pid is never mistaken for its owner."""

    try:
        stat = Path(f"/proc/{os.getpid()}/stat").read_text(encoding="utf-8")
    except OSError:
        return "-"
    rest = stat.rsplit(")", 1)[-1].split()
    return rest[19] if len(rest) > 19 else "-"


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as refusal:
        print(f"ctl-relaunch-run: {refusal}", file=sys.stderr)
        raise SystemExit(getattr(refusal, "exit_code", 2))
