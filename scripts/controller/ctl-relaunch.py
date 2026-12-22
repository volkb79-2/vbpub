#!/usr/bin/env python3
"""``ctl relaunch`` — ask THIS session to be replaced on a new route (AGC-26).

A session cannot relaunch itself onto newly installed infra. When a rollout changes
what a harness would load — a skill installed by ``agctl skills install``, a
wrapper's config block, a ``.env.controller`` value — the RUNNING process never
sees it: **Claude Code reads its settings at process start and `/compact` does not
reload them** (measured, ``settings-read-at-process-start.md``). The only remedies
were "finish this session and relaunch by hand" or "start a new window".

Why a VERB and not a hook. A ``Stop`` hook fires every turn and cannot tell an idle
boundary from a waited-on human — the DEC-007 reasoning, which is why the state
vocabulary also refused a hook as its writer. A session that decides it wants a new
route SAYS SO, and this verb records that request; a distinct, detached helper
carries it out.

This file is the REQUEST half. It writes one marker file and exits::

    $CONTROLLER_HOME/relaunch/<session>.request

The file, never a process name, is the receipt. It carries the route the session
wants (the AGC-20 dimensions), the session id to resume, the pane, and the OWNER's
kernel start ticks so a reader can tell a live owner from a recycled pid — the same
ownership discipline ``lib.sh``'s run and review receipts use. ``--status`` reads
that file and reports ``pending`` / ``taken`` / ``refused`` / ``none`` from it.

**The request is REFUSED unless the pane passes the same preflight `ctl compact`
takes.** A wrong idle read kills a mid-work session, which is a data-loss class
defect; so a busy pane, a draft in the input line, or a pane the tool cannot read
is a refusal (exit 3), and nothing is written. Treating "could not read the pane" as
idle is the failure this refuses to have.

WHAT THIS VERB DOES NOT DO, said here so no caller assumes it: it does not exit the
harness, and it does not launch anything. ``/exit`` is typed at an idle prompt by
the helper, never a signal to a PID that may be someone else's (the devcontainer's
PID-1 lesson).

Exit codes:
    0  the request was written (or ``--status`` succeeded and the marker says so)
    2  bad arguments, an unwritable state directory, a session name this tool will
       not put in a path, or a missing/unknown ``--harness``
    3  the pane is not IDLE (busy, a draft, a dialog, or unreadable) — NOTHING written
    4  the marker already exists (pending/refused/done) and --force was not given;
       with ``--status``, the marker records ``refused``
    5  ``--status``: the marker records a TAKEN owner that is gone (``orphaned``)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# The pane markers are IMPORTED from ctl-compact.py rather than restated. Two tools
# disagreeing about "idle" is how text gets typed into a running turn (the comment
# above IDLE_MARKERS there says exactly this), and this verb refuses on the same
# states the compaction helper waits for.
SCRIPT_DIR = Path(__file__).resolve().parent


def _load_compact_markers() -> Any:
    """The pane classifier, loaded from ctl-compact.py BY PATH.

    It is imported rather than copied because IDLE_MARKERS/BUSY_MARKERS/preflight are
    the ONE authority on what "ready" means, and a second copy here would drift from
    the file whose comment already warns that two tools disagreeing about "idle" is
    how text lands in a running turn. Loaded by path because the file is a hyphenated
    verb, not an importable module name.
    """

    import importlib.util
    name = "ctl_compact_markers_source"
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / "ctl-compact.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl relaunch: cannot load ctl-compact.py (the pane-marker authority)")
    module = importlib.util.module_from_spec(spec)
    # REGISTERED BEFORE EXECUTION, as the import machinery itself does. ctl-compact.py publishes
    # itself under SHARED_MODULE_NAME while it imports, so a by-path load that leaves the registry
    # empty kills it at that lookup (KeyError) before this verb's main() ever runs.
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # Never leave a half-initialised module registered: the next caller would get an object
        # missing every name defined after the failure.
        sys.modules.pop(name, None)
        raise
    return module


ctl_compact_markers = _load_compact_markers()

SESSION_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ROUTE_FIELDS = ("provider", "model", "thinking")
# The harness is what decides the EXIT VERB the helper types (`/exit` for claude, `/quit`
# for pi) and which launcher respawns the pane. A request that does not name one would make
# the helper guess the program it is about to end, which is exactly the mistake AGC-26's
# exit-verb prerequisite was filed for.
HARNESSES = {"pi", "claude"}


# Refusal IS ctl-compact.py's class, not a second one: its preflight raises that type, and
# catching a different class left every pane refusal as an uncaught traceback (measured
# 2026-12-15: `can't find pane: %9` escaped `main`'s except clause and printed a stack).
# Using the loaded class makes one exception vocabulary for both tools.
Refusal = ctl_compact_markers.Refusal


def state_dir(value: str | None) -> Path:
    """The directory holding the request markers.

    ``CONTROLLER_HOME/relaunch`` by default — the same home every other verb uses,
    so a caller that set ``CONTROLLER_HOME`` writes and reads ONE estate.
    """

    if value:
        home = Path(value).expanduser()
    else:
        home = Path(os.environ.get("CONTROLLER_HOME") or Path.home() / "controller").expanduser()
    return home / "relaunch"


def marker_path(directory: Path, session: str) -> Path:
    # The session name reaches a PATH. An absolute name or a `..` component would
    # land outside the directory (`Path(d) / "/etc/x"` IS `/etc/x`), so the name is
    # a CLOSED TOKEN, validated before the join — the ctl-compact.py containment
    # lesson, applied here because this name is caller-supplied.
    if not SESSION_TOKEN_RE.match(session):
        raise Refusal(
            f"the session name {session!r} is not a plain token (letters, digits, dot, "
            "underscore, dash; 64 max): it becomes part of a file name"
        )
    return directory / f"{session}.request"


def read_fields(path: Path) -> dict[str, str]:
    """The marker's ``KEY=value`` body, read by key. The FIRST line is the state word."""

    fields: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return fields
    for line in text.splitlines()[1:]:
        if "=" in line:
            key, _, value = line.partition("=")
            fields[key] = value
    return fields


def owner_liveness(pid_text: str, ticks_text: str) -> str:
    """``live`` / ``gone`` for a recorded owner, decided by /proc and kernel start ticks.

    A recorded tick set that no longer matches the kernel's is a RECYCLED pid: the
    owner is gone even though the number answers for a stranger. ``-`` is what
    ``controller_pid_start_ticks`` prints when /proc cannot answer, so ``-`` means
    "not there", never "a tick set that happens to differ".
    """

    if not pid_text.isdigit():
        return "gone"
    try:
        stat = Path(f"/proc/{pid_text}/stat").read_text(encoding="utf-8")
    except OSError:
        return "gone"
    rest = stat.rsplit(")", 1)[-1].split()
    # field 22 of /proc/<pid>/stat is starttime; `rest` begins at field 3 (state),
    # so field 22 is index 19 of the remainder.
    kernel_ticks = rest[19] if len(rest) > 19 else ""
    if ticks_text.isdigit() and kernel_ticks and kernel_ticks != ticks_text:
        return "gone"
    return "live"


def marker_state(path: Path) -> tuple[str, dict[str, str]]:
    """One word, always — so a reader never has to guess what "no output" meant.

    ``PENDING`` carries NO owner, deliberately. The verb that WRITES the marker is a
    one-shot CLI that exits within milliseconds, so recording ITS pid would make every
    fresh request read ``orphaned`` moments later (measured 2026-12-15: a marker written
    by a live process read orphaned on the next call). Ownership belongs to whoever
    TAKES the request, and ``TAKEN`` is that claim — a helper writes ``TAKEN`` with its
    own pid and start ticks. So the states are:

        none      no marker: nothing was ever requested (or it was cleared)
        pending   a request exists and NOBODY has taken it yet
        taken     a helper claimed it; whether the claim is still live is a second question
        orphaned  a helper CLAIMED it and its owner has since gone without finishing —
                  the helper died, and a human must look
        done      the helper finished: the harness exited and the pane was respawned
        refused   the helper declined to act (its reason is a field); the session was
                  NOT touched
        unreadable the first line is not a state this tool writes
    """

    if not path.exists():
        return "none", {}
    fields = read_fields(path)
    try:
        word = path.read_text(encoding="utf-8").splitlines()[0].strip()
    except OSError:
        return "unreadable", fields
    if word.startswith("STATE="):
        word = word[len("STATE="):]
    if word == "PENDING":
        return "pending", fields
    if word == "REFUSED":
        return "refused", fields
    if word == "TAKEN":
        liveness = owner_liveness(fields.get("OWNER_PID", ""), fields.get("OWNER_START_TICKS", ""))
        return ("taken" if liveness == "live" else "orphaned"), fields
    # DONE is TERMINAL and only a helper writes it: the session exited and the pane was
    # respawned. Without it a successful relaunch left a marker reading `orphaned` the
    # moment the helper exited — the same word a FAILED helper leaves, so "it worked"
    # and "it died" were indistinguishable from the file. Now they are not.
    if word == "DONE":
        return "done", fields
    return "unreadable", fields


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def pi_pane_facts(pane: str) -> dict[str, Any]:
    """The PI pane's readiness, from pi-resume-lib.sh — the one authority on a pi box.

    `ctl-compact.py`'s `preflight` is not this predicate: it refuses anything that is not a
    Claude Code pane because every one of ITS callers types `/compact`. A pi relaunch needs pi's
    own answer, and pi-resume-lib.sh already states it ("Anything the helper cannot positively
    read as an idle pi box is BUSY: the caller is about to type into this pane"). This wrapper
    runs that library in bash and reads its verdict, rather than keeping a second opinion about
    what a pi prompt looks like — which is how a relaunch would end a session mid-turn.

    The three-term bar is the SAME one the Claude branch holds (idle AND not draft AND not
    dialog): pi's `2` (editor has text) is a DRAFT, and anything it cannot read is BUSY.
    """

    script = (
        'set -uo pipefail; RESUME_PREFIX=RLA; pane="$1"; log=/dev/null; '
        '. "$2/pi-resume-lib.sh"; '
        'if pane_state; then printf "ready\\n"; '
        'elif (($? == 2)); then printf "draft\\n"; '
        'else printf "busy\\n"; fi'
    )
    try:
        completed = subprocess.run(
            ["bash", "-c", script, "pi-pane-facts", pane, str(SCRIPT_DIR)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Refusal(f"pane {pane} could not be read for a pi relaunch: {error}", exit_code=3) from error
    verdict = completed.stdout.strip().splitlines()[-1:] or [""]
    verdict = verdict[0]
    if verdict == "ready":
        return {"pane": pane, "idle": True, "own_turn": False, "draft": False,
                "dialog": False, "ready": True, "busy_marker": None, "frame_tail": []}
    if verdict == "draft":
        return {"pane": pane, "idle": False, "own_turn": False, "draft": True,
                "dialog": False, "ready": False, "busy_marker": None, "frame_tail": []}
    return {"pane": pane, "idle": False, "own_turn": False, "draft": False,
            "dialog": False, "ready": False, "busy_marker": "pi pane not readably idle",
            "frame_tail": []}


def request(args: argparse.Namespace) -> dict[str, Any]:
    directory = state_dir(args.controller_home)
    path = marker_path(directory, args.session)
    # A marker that already exists is NOT overwritten blindly: it names a request
    # somebody is holding, and replacing it would silently retarget their relaunch.
    state, _ = marker_state(path)
    # ANY existing marker needs --force, not just a live one: a TAKEN marker names a helper
    # holding this request, a PENDING one is work someone has yet to do, and a REFUSED one is
    # a decision a human must read before it is replaced. Overwriting any of them silently
    # would retarget a relaunch that is already in motion.
    if state not in ("none", "unreadable") and not args.force:
        raise Refusal(
            f"a relaunch request for {args.session!r} is already {state} at {path}; "
            "pass --force only if you know that request is stale",
            exit_code=4,
        )
    pane = args.pane
    if not pane:
        raise Refusal("--pane %N is required to write a relaunch request (it is the pane to replace)")
    if not args.harness:
        raise Refusal("--harness is required to write a relaunch request: it decides the exit verb the "
                      "helper types (pi's /quit, claude's /exit) and which launcher respawns the pane")
    if args.harness not in HARNESSES:
        raise Refusal(
            f"--harness must name the program the helper will EXIT ({sorted(HARNESSES)}), not "
            f"{args.harness!r}: the exit verb and the launcher both depend on it"
        )
    # THE PANE PREDICATE IS THE HARNESS'S, and ctl-compact.py's `preflight` refuses any pane that
    # is not a Claude Code one because ITS callers type `/compact`. Measured 2026-12-15: with that
    # predicate, `--harness pi` could NEVER be written — the verb exists for a pi relaunch, and
    # every pi request died on "not a Claude Code session" before the harness was even consulted.
    # So the CLAUDE branch keeps the full preflight (pane exists, is claude, is ready) and the PI
    # branch uses pi-resume-lib.sh's own pane_state, which is the ONE authority on a pi box. Both
    # still refuse on busy/draft/dialog/unreadable; neither takes a second opinion about "idle".
    if args.harness == "claude":
        facts = ctl_compact_markers.preflight(pane)
    else:
        facts = pi_pane_facts(pane)
    # A RELAUNCH has a STRICTER bar than a compaction, and the difference is deliberate:
    # ctl-compact.py accepts `own_turn` (harness generating, EMPTY prompt) because a session
    # compacting ITSELF is exactly that state. A relaunch EXITS the session, so an own turn
    # means ending a session mid-work, and a DRAFT means someone is typing there -- both are
    # the data-loss class this verb refuses. Everything ctl-compact.py's `ready` permits
    # MINUS the two states a relaunch must never act on.
    if not (facts["idle"] and not facts["draft"] and not facts["dialog"]):
        if facts["draft"]:
            reason = "a draft is typed in the input line"
        elif facts["dialog"]:
            reason = "a dialog is open"
        elif facts.get("busy_marker"):
            reason = f"busy ({facts['busy_marker']})"
        else:
            reason = "no idle prompt box"
        raise Refusal(
            f"pane {pane} is not IDLE for a relaunch: {reason}; a relaunch exits the session, so it "
            f"is only requested from an idle prompt (footer tail: {facts.get('frame_tail')})",
            exit_code=3,
        )
    route = {field: getattr(args, field) or "" for field in ROUTE_FIELDS}
    # NO OWNER FIELDS: the writer exits immediately, so its pid would describe nothing.
    # `TAKEN` is where an owner is recorded (see marker_state's docstring).
    body = [
        "STATE=PENDING",
        f"SESSION={args.session}",
        f"PANE={pane}",
        f"HARNESS={args.harness}",
        f"RESUME_SESSION_ID={args.resume_session_id or ''}",
        f"REQUESTED_AT={args.now}",
    ]
    body.extend(f"ROUTE_{field.upper()}={route[field]}" for field in ROUTE_FIELDS)
    write_atomic(path, "\n".join(body) + "\n")
    out: dict[str, Any] = {
        "schema": "agctl-relaunch/1",
        "outcome": "requested",
        "marker": str(path),
        "session": args.session,
        "pane": facts,
        "route": route,
        "resume_session_id": args.resume_session_id or None,
    }
    if args.arm:
        out["helper"] = arm_helper(path, args.defaults, args.now)
        out["next"] = ("the detached helper is armed: it waits for this pane to be idle, types the "
                       "harness's own exit verb, waits for the pane to die, then relaunches with the "
                       "named route")
    else:
        out["next"] = ("the request is written and NOT armed: nothing will carry it out until "
                       "`setsid nohup ctl relaunch-run <marker> &` runs; this verb launched nothing")
    return out


def arm_helper(marker: Path, defaults: str, now: str) -> dict[str, Any]:
    """Launch `ctl-relaunch-run` DETACHED — the consumer want 3 was missing.

    THIS IS A LAUNCH, NOT A POLL. The reason AGC-26 refused a naive consumer is the reason a
    hook cannot do this job either (DEC-007): a `Stop` hook fires every turn and cannot tell
    an idle boundary from a waited-on human, so a poller over markers is just that hook in a
    `while true` loop — it would consume a marker the moment a turn ENDED, which is
    indistinguishable from the moment a turn STARTED. The helper already waits for the
    boundary ITSELF, so the consumer only has to START it and get out of the way.

    The launch must be DETACHED (`setsid`) and must never be a child of this caller: the session
    the marker is about is usually the session calling this verb (`ctl relaunch` from ITS OWN
    pane), and a child helper would be killed by the very `/exit` it carries out. Every other
    detached helper in this kit is launched exactly this way (compact-resume.sh, ctl-keepalive.sh).
    `start_new_session` is the portable spelling of `setsid` and needs no shell.

    A helper that cannot be launched is NOT silent: the marker stays PENDING (nothing will
    consume it), so this reports `armed: false` with the reason rather than claiming success.
    """

    helper = (SCRIPT_DIR / "ctl-relaunch-run.py")
    argv = [sys.executable or "python3", str(helper), str(marker)]
    if defaults:
        argv += ["--defaults", defaults]
    log_dir = marker.parent
    log = log_dir / (marker.stem + ".helper.log")
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"{now} ctl relaunch --arm: launching {helper.name} for {marker.name}\n")
            process = subprocess.Popen(
                argv, stdout=handle, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True,
            )
    except (OSError, subprocess.SubprocessError) as error:
        return {"armed": False, "reason": f"could not launch {helper.name}: {error}",
                "log": str(log)}
    return {"armed": True, "pid": process.pid, "log": str(log),
            "argv": argv,
            "note": "detached: this verb's exit does not stop it, and it waits for the pane itself"}


def status(args: argparse.Namespace) -> dict[str, Any]:
    directory = state_dir(args.controller_home)
    path = marker_path(directory, args.session)
    state, fields = marker_state(path)
    out = {"schema": "agctl-relaunch-status/1", "marker": str(path), "state": state, **fields}
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl relaunch",
        description="Record a request for THIS session to be replaced on a new route (AGC-26). "
                    "Writes one marker and exits; it exits nothing and launches nothing.",
    )
    parser.add_argument("--session", required=True, metavar="NAME",
                        help="the session this request is for (a plain token; it names the marker file)")
    # NOT required here: `--status` reads a marker and needs no pane. The WRITE path
    # refuses a missing pane by name in `request()`, so the requirement is stated
    # where it applies instead of making `--status` demand an irrelevant argument.
    parser.add_argument("--pane", default="", metavar="%N",
                        help="the tmux pane this session runs in (TMUX_PANE); required to write a request")
    parser.add_argument("--harness", default="", metavar="NAME",
                        help="the program the helper will exit (pi or claude): it decides the exit verb "
                             "and the launcher; required to write a request")
    parser.add_argument("--status", action="store_true",
                        help="report the marker's state instead of writing one")
    parser.add_argument("--force", action="store_true",
                        help="replace a PENDING/TAKEN/DONE/REFUSED marker (only for one you know is stale)")
    parser.add_argument("--arm", action="store_true",
                        help="launch the detached helper (ctl relaunch-run) that CARRIES the request "
                             "out; without it the marker is written and nothing is armed")
    parser.add_argument("--provider", metavar="P", help="the route provider this session wants (AGC-20)")
    parser.add_argument("--model", metavar="M", help="the route model this session wants (AGC-20)")
    parser.add_argument("--thinking", metavar="T", help="the route effort this session wants (AGC-20)")
    parser.add_argument("--resume-session-id", metavar="ID", dest="resume_session_id",
                        help="the harness session id the relaunch should --resume")
    parser.add_argument("--controller-home", metavar="DIR",
                        help="controller home holding relaunch/ (default CONTROLLER_HOME)")
    parser.add_argument("--defaults", default=str(SCRIPT_DIR / ".env.controller"), metavar="PATH",
                        help="the controller defaults the armed helper reads its cadences from")
    parser.add_argument("--now", default="", metavar="UTC",
                        help="the request's UTC timestamp (tests pin it; default: read from the clock)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.now:
        import datetime as dt
        args.now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        if args.status:
            print(json.dumps(status(args), sort_keys=True))
            state = status(args)["state"]
            if state == "refused":
                return 4
            if state == "orphaned":
                return 5
            return 0
        print(json.dumps(request(args), sort_keys=True))
        return 0
    except Refusal as refusal:
        print(f"ctl relaunch: {refusal}", file=sys.stderr)
        return refusal.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
