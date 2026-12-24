#!/usr/bin/env python3
"""``ctl hop-off`` — tell the cache-warmth watcher to STOP warming when the operator hops back in.

WHY THIS EXISTS (CTL-179, the operator's sequence correction 2026-12-23). Keepalive and
idle-compaction are NOT alternatives, they are a SEQUENCE: warm a bounded window while the operator
may still continue at full context, then idle-compact, then STOP WARMING. Step three had no
mechanism at all: after a session compacted, ``ctl-keepalive.sh`` kept pinging it every route window,
which spends a request to keep warm a context that was just made CHEAP. The operator said it
plainly: *"after compacting, STOP arming keepalives: the context is now small, so a lapsed cache
costs little, and further keepalive requests would regrow what was just trimmed."*

The watcher already has an abort marker — ``~/controller/keepalive/<sessionId>.abort``, holding the
anchor it was marked for — but it is written by the WATCHER on a foreign-text/busy event. Nothing
could write it from a controller, and it is anchor-scoped, so a marker left at one anchor stops one
ping, not the warming. This verb writes the same marker with the CURRENT anchor, which is how the
watcher skips the session until a NEW assistant record moves the anchor. That is the correct
lifetime: warming resumes automatically when the compacted session receives its next turn (the
resume prompt), and is suppressed while the session sits idle at a small context.

WHAT IT REFUSES. An unknown session id; a transcript that cannot be read (so the anchor it names is
a guess — and a WRONG anchor silently does nothing, which is the defect class this estate keeps
re-shipping); a session the watcher is not configured to warm. With ``--stop`` the marker is
REMOVED, so warming resumes at once.

Exit codes: 0 the marker is in place (and the watcher's next poll will skip this session) ·
2 a precondition that could not be established (bad arguments, unreadable transcript, unknown route).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
TAIL_BYTES = 400_000
SESSION_RE = re.compile(r"^[A-Za-z0-9-]+$")
# An installed skill's SKILL prefix, which is what the watcher's NAME carries -- a role with a
# `vbpub-main-controller` name is SESSION ID 9dc103db-…. One QUESTION, so it is asked once.
# A run record (`pi-ctl/<role>/<role>.session`) holds an IMPLEMENTER id. The MEASURED shape on this
# estate is `<role-prefix>-<role>-<ISO timestamp>-<pid>` (e.g. `vbpub-hostobs-20261128T213401Z-3581770`),
# so the shape is what is tested -- a prefix list of the two launchers would not have caught it.
RUN_ID_RE = re.compile(r"^[a-z0-9-]+-[0-9]{8}T[0-9]{6}Z-[0-9]+$")


class Refusal(Exception):
    """A precondition this verb could not establish."""


def controller_home() -> Path:
    return Path(os.environ.get("CONTROLLER_HOME") or Path.home() / "controller").expanduser()


def sessions_dir() -> Path:
    return Path(os.environ.get("KEEPALIVE_SESSIONS_DIR")
                or Path.home() / ".claude" / "sessions").expanduser()


def projects_dir() -> Path:
    return Path(os.environ.get("KEEPALIVE_PROJECTS_DIR")
                or Path.home() / ".claude" / "projects").expanduser()


def transcript_for(session_id: str, cwd: str | None = None) -> Path:
    """The session's transcript: Claude Code names it after the SESSION ID under a project dir.

    A project directory is the cwd with every `/` replaced by `-` (measured: the watcher and the
    hooks both derive it that way). With no `--cwd` every project directory is searched, and an
    ambiguous hit is a REFUSAL rather than "take the first" -- two sessions with one id under two
    projects would make the anchor a coin flip.
    """
    name = f"{session_id}.jsonl"
    if cwd:
        candidates = [projects_dir() / cwd.replace("/", "-") / name]
    else:
        candidates = sorted(projects_dir().glob(f"*/{name}"))
    existing = [path for path in candidates if path.is_file()]
    if not existing:
        raise Refusal(
            f"no transcript named {name} under {projects_dir()}"
            + (f" (project {cwd.replace('/', '-')})" if cwd else "")
            + "; the session id may be wrong, or the transcript was pruned")
    if len(existing) > 1:
        raise Refusal(
            f"session id {session_id} has {len(existing)} transcripts "
            f"({', '.join(str(path) for path in existing)}); name the project with --cwd so the "
            "anchor is not a guess")
    return existing[0]


def _epoch(stamp: str) -> int:
    """The watcher's own conversion: ``int(datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).
    timestamp())``. Reproduced, not re-invented, because a different rounding or a different parse
    yields a different anchor and therefore an INERT marker."""
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise Refusal(f"the transcript's newest request timestamp {stamp!r} is not ISO-8601: {error}")
    return int(parsed.timestamp())


def current_anchor(transcript: Path, ping_prefix: str = "[keepalive") -> int:
    """The newest API request's anchor, EXACTLY as ``ctl-keepalive.sh`` records it: an EPOCH INTEGER.

    THE UNIT IS THE WHOLE BUG (measured, and this verb shipped with it for one commit). The watcher's
    ``analyze`` converts the record's ISO timestamp with ``epoch()`` and compares the marker's text
    against THAT -- so a marker holding the ISO timestamp is inert: the operator is told warming
    stopped while it continues, which is the single worst outcome a receipt can produce. Only the
    watcher's own source can settle the unit, so this file's shell witness does: it computes the
    anchor in bash and compares it with what this verb wrote.

    One implementation of "what the anchor is" is not shared with the shell watcher (it is a Python
    one-liner inside it), so this reproduces its rule precisely: the newest assistant record carrying
    non-zero usage, skipping Claude Code's own error records and ``<synthetic>`` ones.
    """
    try:
        size = transcript.stat().st_size
        with open(transcript, "rb") as handle:
            handle.seek(max(0, size - TAIL_BYTES))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except OSError as error:
        raise Refusal(f"cannot read {transcript}: {error}") from error
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("type") != "assistant":
            continue
        message = record.get("message") or {}
        usage = message.get("usage") or {}
        if not isinstance(usage, dict):
            continue
        tokens = sum(int(usage.get(key) or 0) for key in
                     ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if record.get("isApiErrorMessage") or message.get("model") == "<synthetic>" or tokens == 0:
            continue
        stamp = record.get("timestamp")
        if not isinstance(stamp, str) or not stamp:
            continue
        return _epoch(stamp)
    raise Refusal(
        f"{transcript} carries no assistant record with usage in its last {TAIL_BYTES} B; there is "
        "no anchor to mark, and a session that never made a request is not being warmed")


def marker_path(session_id: str) -> Path:
    return controller_home() / "keepalive" / f"{session_id}.abort"


def session_record(session_id: str, *, sessions: Path | None = None) -> dict | None:
    """The LIVE session record for this id, as the watcher itself reads them.

    ONE AUTHORITY, ASKED NOT RESTATED: ``ctl-keepalive.sh``'s ``live_sessions()`` reads every
    ``<sessions dir>/<pid>.json`` and takes ``sessionId``, ``name``, ``cwd`` and ``tmux``. The
    watcher's COVERAGE is decided by ``name`` (``[[ " $KEEPALIVE_NAMES " == *" $name "* ]]``)
    while the marker is keyed by ``sessionId`` -- and measured on this estate they are DIFFERENT
    KINDS of value: ``2bd3b531-…`` is the id of the session NAMED ``vbpub-main-controller``,
    whose role is in the name and not in the id. So the id cannot answer "is this warmed"; the
    record has to. A record whose pid is GONE is not one of them (a stale file for a dead pane is
    the everyday case here: two files claimed id ``2bd3b531-…`` and only one pid was alive, so the
    pair was NOT ambiguous and refusing on it would have blocked the call that works).

    PID-REUSE IS CHECKED, as the watcher checks it: ``procStart`` must match the running process,
    or a reused pid would make a dead session look live and its name decide coverage.
    """
    directory = sessions if sessions is not None else sessions_dir()
    hits: list[dict] = []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or record.get("sessionId") != session_id:
            continue
        if not process_is_this_record(record):
            continue
        hits.append({**record, "record": str(path)})
    if len(hits) > 1:
        raise Refusal(
            f"{len(hits)} live session records claim id {session_id} "
            f"({', '.join(hit['record'] for hit in hits)}); the coverage question is ambiguous")
    return hits[0] if hits else None


def process_is_this_record(record: dict, proc: Path | None = None) -> bool:
    """Whether the session record's pid is a LIVE process with the same start time (the watcher's
    own liveness test, copied deliberately: a stale record must not decide coverage).

    ``/proc/<pid>/stat``'s start time is field 22 overall; after the command name, which may itself
    contain spaces and parentheses, the fields renumber, and the watcher reads ``f[19]`` of the
    remainder. Same arithmetic here, one place.
    """
    base = proc if proc is not None else Path(os.environ.get("KEEPALIVE_PROC") or "/proc")
    pid = record.get("pid")
    expected = str(record.get("procStart") or "")
    if not isinstance(pid, int) or pid <= 0 or not expected:
        return False
    stat = base / str(pid) / "stat"
    try:
        text = stat.read_text(encoding="utf-8")
    except OSError:
        return False
    rest = text.split(")", 1)[1] if ")" in text else ""
    fields = rest.split()
    return bool(fields) and len(fields) > 19 and fields[19] == expected


def is_warmed(session_id: str) -> bool:
    """Whether the watcher's own name list covers this session.

    THE WATCHER'S RULE, ASKED AND NOT RESTATED. It compares the session's NAME against
    ``KEEPALIVE_NAMES``, so this asks the live session record for that name and compares it the same
    way -- measured necessity: ``2bd3b531-…`` is the id of the session NAMED
    ``vbpub-main-controller``, and comparing the ID against the list (my first version) refused a
    session the watcher warms every hour. A session with NO live record is warmed by nothing either
    (the watcher cannot see it), so both cases refuse with the list, because a marker that changes
    nothing is a receipt for an action that did not happen.
    """
    names = coverage_names()
    if not names:
        return True            # cannot read the watcher: do not invent a refusal
    record = session_record(session_id)
    if record is None:
        return False
    name = str(record.get("name") or "")
    return name in names


def coverage_names() -> list[str]:
    source = Path(__file__).resolve().parent / "ctl-keepalive.sh"
    try:
        text = source.read_text(encoding="utf-8")
    except OSError:
        return []
    match = re.search(r'^KEEPALIVE_NAMES="([^"]+)"', text, re.MULTILINE)
    return match.group(1).split() if match else []


def hop_off(session_id: str, *, cwd: str | None, stop: bool, dry_run: bool) -> dict:
    if not SESSION_RE.fullmatch(session_id):
        raise Refusal(f"session id {session_id!r} is not a Claude Code session id")
    if RUN_ID_RE.fullmatch(session_id):
        # A run record (`pi-ctl/<role>/<role>.session`) is an IMPLEMENTER shell, not a controller
        # session: it holds no anchor the watcher could compare, and its name is not a warm target.
        raise Refusal(
            f"{session_id} is a RUN record (an implementer session), not a Claude Code session id; "
            "the watcher warms interactive controller panes, so there is nothing to stop")
    path = marker_path(session_id)
    if stop:
        # `removed` NAMES AN ACT THIS CALL PERFORMED, never an intention (CTL-183). Before this
        # fix, `--stop --dry-run` returned "removed": true over a marker still on disk: the receipt
        # reported the outcome of a run it did not perform -- CTL-180a's lie class, one field over.
        # `would_remove` carries the intention, so a dry run can say what a real run WOULD do
        # without claiming it happened. `changed` keeps the meaning it has in the write arm above
        # ("the on-disk marker differs from what a real run leaves"), which is why it is asserted
        # on dry runs there too.
        present = path.exists()
        removed = False
        if present and not dry_run:
            path.unlink()
            removed = True
        return {"session_id": session_id, "action": "resume-warming", "marker": str(path),
                "removed": removed, "would_remove": present, "changed": present}
    if not is_warmed(session_id):
        names = coverage_names()
        record = session_record(session_id)
        why = ("no live session record claims this id" if record is None else
               f"its session name is {str(record.get('name') or '<empty>')!r} -- coverage is decided "
               "by the session NAME, so renaming the session is what changes this")
        raise Refusal(
            f"{session_id} is not covered by the keepalive watcher ({why}; "
            f"KEEPALIVE_NAMES: {', '.join(names) if names else '<unreadable>'}), so nothing is "
            "warming it and a marker would record an action that changes nothing; check the session "
            "id, or add this role to the watcher's coverage if it should be warmed")
    anchor = str(current_anchor(transcript_for(session_id, cwd)))
    previous = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    changed = previous != anchor
    if changed and not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(anchor + "\n", encoding="utf-8")
    return {"session_id": session_id, "action": "stop-warming", "marker": str(path),
            "anchor": anchor, "previous_anchor": previous or None, "changed": changed,
            # The lifetime, stated in the receipt rather than left to be inferred: the watcher skips
            # this session only while its transcript still shows this anchor, so the NEXT assistant
            # record (the resume prompt's own turn) resumes warming automatically.
            "resumes_when": "the session's next assistant record moves the anchor"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl hop-off",
        description=("Stop the cache-warmth watcher warming THIS session: write the anchor-scoped "
                     "abort marker ctl-keepalive.sh already honours. Used after a compaction, when a "
                     "small context makes warming a cost with nothing left to buy. Warming resumes by "
                     "itself on the session's next turn."),
    )
    parser.add_argument("--session-id", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                        metavar="UUID",
                        help="the session to stop warming (default: CLAUDE_CODE_SESSION_ID)")
    parser.add_argument("--cwd", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(),
                        metavar="PATH",
                        help="the project directory the transcript lives under (default: the cwd); "
                             "omit with '--cwd \"\"' to search every project directory")
    parser.add_argument("--stop", action="store_true",
                        help="REMOVE the marker, so warming resumes at once")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the anchor and the marker path; write nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.session_id:
        print("ctl hop-off: no session id: pass --session-id or run inside a Claude Code session "
              "(CLAUDE_CODE_SESSION_ID is unset)", file=sys.stderr)
        return 2
    try:
        result = hop_off(args.session_id, cwd=args.cwd or None, stop=args.stop,
                         dry_run=args.dry_run)
    except Refusal as error:
        print(f"ctl hop-off: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"schema": "agctl-hop-off/1", "dry_run": args.dry_run, **result},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
