"""`ctl resume-prose <topic>` — bounded prose of a topic's LAST session, for a resume.

Why this exists (operator, 2026-12-24): a controller resuming from persisted state alone
re-derives what the previous session already concluded. The persisted files carry the
decisions; they do not carry the last session's PROSE -- the summaries the harness wrote
at each compaction and the operator's own turns and interview answers. Those are already
on disk in a transcript, so the resume should get them in ONE call, not by the controller
knowing how to reach them.

WHAT IT SERVES, in the operator's words: "just include the summaries and operator input
and interview (with questions) since last compaction", and no gap markers.

HOW, measured rather than assumed (2026-12-24, nyxloom-harness 0.13.1.dev7954):
  * `--preset readback --budget-tokens N` does NOT bound the output: 3000 produced 66 KB,
    because operator-interview records render whole (each interview render is a long
    option list). Do not use it for a bounded resume read.
  * `--prose-only --max-words N` DOES bound, and emits exactly this material: operator
    turns, interview renders, and assistant prose (which includes the compaction
    summaries). MEASURED: 900 words -> 2,515 B, 1200 -> 5,010 B, 300 -> 1,977 B.
    `--max-checkpoints` had no measured effect.
  * `extract` accepts a BARE session id, so the recorded id is all that is needed.
  * A pi id in `sessions/index.tsv` is namespaced (`vbpub-assay-...`); extract wants the
    uuid alone, which is the tail of the pi store's filename. The two harnesses therefore
    need different id handling, and this verb resolves that rather than making a controller
    guess.

REFUSALS matter more than successes here: a role with no recorded session, an unreadable
transcript, or an extract that prints nothing must say WHICH, because a silent empty
prose block would read as "the last session had nothing to say".
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_transcripts():
    """`agctl.controller.transcripts` loaded by PATH (AGC-84): the ONE transcript-store resolver.

    Registered before exec like `ctl-compact.py:_load_persistence`: the `agctl` and
    `agctl.controller` package objects are empty shells carrying `__path__`, so the load pulls
    NO package `__init__` (and no cli-extended); `transcripts.py`'s `from .. import accounts,
    config` then resolves the real sibling modules from `agctl/src/agctl/`.
    """
    source = SCRIPT_DIR.parents[1] / "agctl/src"
    path = source / "agctl/controller/transcripts.py"
    if "agctl" not in sys.modules:
        package = types.ModuleType("agctl")
        package.__path__ = [str(source / "agctl")]
        sys.modules["agctl"] = package
    controller = sys.modules.setdefault("agctl.controller", types.ModuleType("agctl.controller"))
    controller.__path__ = [str(path.parent)]
    name = "agctl.controller.transcripts"
    if name in sys.modules:
        return sys.modules[name]
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"ctl resume-prose: cannot load {path} (the shared transcripts module)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


_transcripts = _load_transcripts()

STATE_ROOT = Path(os.environ.get("CTL_STATE_ROOT") or (Path.cwd() / ".controller-state"))
INDEX = STATE_ROOT / "sessions" / "index.tsv"
PI_STORE = Path(os.environ.get("PI_CTL_SESSION_DIR") or (Path.home() / ".pi/agent/sessions"))
CLAUDE_STORE = Path.home() / ".claude/projects"
CODEX_STORE = Path.home() / ".codex/sessions"
# The extract executable is CONFIGURATION, not a literal here: its default lives in
# `.env.controller` (`CTL_EXTRACT_BIN=nyxloom-harness`), because a literal in this file is a
# SECOND home for a config value and `tests/test-config-centralized.sh` fails on it (the operator
# directive, 2026-12-05: "ALL config needs to be externalized and centralized ... NO script
# invents a default of its own"). `ctl` runs this backend through `exec python3` and does NOT
# load `.env.controller` into the environment for it, so the key is read from the committed
# defaults directly -- the same rule ctl-compact's `read_caps` and ctl-decisions'
# `read_decision_cap` use. A real environment variable still WINS (that is how a host overrides
# a key), so an explicit caller setting is always honoured.
DEFAULTS = Path(__file__).resolve().parent / ".env.controller"
EXTRACT_KEY = "CTL_EXTRACT_BIN"

# A bounded default: the operator asked for "a few kb", and 1000 words measured ~3.5 KB
# region on this harness. Overridable, because the right size depends on how much the
# persisted state already carries.
DEFAULT_WORDS = 1000
# Operator: "a few kb" -- and MEASURED 2026-12-24 that a word bound alone cannot hold one.
DEFAULT_BYTES = 3500
MIN_WORDS = 50


class Refusal(Exception):
    """A refusal that names what is missing, so a caller can act on it."""


def _fail(message: str, remedy: str) -> int:
    print(f"ctl resume-prose: {message}", file=sys.stderr)
    print(f"  remedy: {remedy}", file=sys.stderr)
    return 2


def resolve_extract() -> str:
    """The extract executable: a real env var, else the typed controller snapshot, never a literal.

    Precedence mirrors `controller_load_config` in lib.sh (a real environment variable wins over
    the committed file), which this verb cannot reach directly because the `ctl` dispatcher execs
    this backend WITHOUT loading the config into its environment. The committed `.env.controller`
    and a controller.toml host path are read through agctl's `controller_config.snapshot`
    (`launch.extract_bin`); a differently-named text file is a legacy-shaped fixture still parsed
    as `^KEY=value$` lines. A key neither carries is a REFUSAL naming the file, not a silent guess,
    because a literal default is exactly what `test-config-centralized.sh` forbids.
    """
    explicit = os.environ.get(EXTRACT_KEY)
    if explicit:
        return explicit
    committed = (Path(__file__).resolve().parent / ".env.controller").resolve()
    try:
        is_committed = DEFAULTS.resolve() == committed
    except OSError:
        is_committed = False
    if DEFAULTS.suffix == ".toml" or is_committed:
        source = Path(__file__).resolve().parents[2] / "agctl/src"
        if (source / "agctl/controller_config.py").is_file() and str(source) not in sys.path:
            sys.path.insert(0, str(source))
        try:
            from agctl import controller_config
            snap = controller_config.snapshot(
                host_path=DEFAULTS if DEFAULTS.suffix == ".toml" else None,
                warn=lambda _message: None,
            )
            value = snap.value("launch.extract_bin")
        except Exception as error:  # noqa: BLE001 - ConfigError / import failure are the refusal
            raise Refusal(f"cannot read the controller configuration: {error}") from None
        if isinstance(value, str) and value.strip():
            return value.strip()
        raise Refusal(f"{DEFAULTS} does not define {EXTRACT_KEY}; it is not guessed here "
                      "(no controller script invents a config default)")
    try:
        lines = DEFAULTS.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise Refusal(f"cannot read the controller defaults {DEFAULTS}: {error}") from error
    for line in lines:
        stripped = line.strip()
        key, sep, value = stripped.partition("=")
        if sep and key == EXTRACT_KEY and value.strip():
            return value.strip()
    raise Refusal(f"{DEFAULTS} does not define {EXTRACT_KEY}; it is not guessed here "
                  "(no controller script invents a config default)")


def recorded_id(role: str) -> str:
    """The session id `sessions/index.tsv` records for this role."""
    if not INDEX.is_file():
        raise Refusal(f"no session index at {INDEX}")
    for line in INDEX.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0] == role and fields[1].strip():
            return fields[1].strip()
    raise Refusal(f"no session id recorded for role {role!r} in {INDEX}")


def role_dir(role: str) -> Path:
    """The state directory the READER uses: a registered session dir, else the role dir."""
    candidate = STATE_ROOT / role
    if (candidate / "STATE.md").is_file():
        return candidate
    for line in (INDEX.read_text(encoding="utf-8").splitlines() if INDEX.is_file() else []):
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0] == role:
            session_dir = STATE_ROOT / "sessions" / fields[1].strip()
            if (session_dir / "STATE.md").is_file():
                return session_dir
    return candidate


def _stores() -> tuple:
    """The stores `resolve_id` searches: the module's own seam attributes, plus the account
    registry's alternate credential homes when those attributes are the unmodified HOME defaults.

    The seams (`CLAUDE_STORE`, `PI_STORE`, `CODEX_STORE`, `PI_CTL_SESSION_DIR`) are how a test
    points the resolver at a fixture store; when any is set the registry scan is skipped so a
    fixture run never reads a real home (its alternate homes would only add noise or a refusal).
    """
    stores = [
        _transcripts.Store(_transcripts.CLAUDE_KIND, CLAUDE_STORE),
        _transcripts.Store(_transcripts.PI_KIND, PI_STORE),
        _transcripts.Store(_transcripts.CODEX_KIND, CODEX_STORE),
    ]
    home = Path.home()
    defaults = (
        CLAUDE_STORE == home / ".claude/projects"
        and PI_STORE == home / ".pi/agent/sessions"
        and CODEX_STORE == home / ".codex/sessions"
        and not (os.environ.get("PI_CTL_SESSION_DIR") or "").strip()
    )
    if defaults:
        stores.extend(_transcripts.alternate_stores(home=home, env=os.environ))
    return tuple(stores)


def binding_harness(session_id: str) -> str:
    """The harness `sessions/<id>/binding.json` names, or "" (absent/unreadable/unbound).

    A binding is the per-session statement of WHICH harness owns the conversation; it is the
    only thing allowed to settle two stores that both hold a transcript for one id.
    """
    path = STATE_ROOT / "sessions" / session_id / "binding.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if isinstance(record, dict) and isinstance(record.get("harness"), str):
        return record["harness"]
    return ""


def resolve_id(session_id: str) -> tuple[str, Path]:
    """Resolve an EXPLICIT session id across the harness transcript stores."""
    try:
        return _transcripts.find(session_id, _stores(), harness=binding_harness(session_id))
    except _transcripts.Refusal as error:
        raise Refusal(str(error)) from None


def resolve(role: str) -> tuple[str, Path]:
    session_id = recorded_id(role)
    try:
        return resolve_id(session_id)
    except Refusal as error:
        raise Refusal(
            f"session {session_id!r} from {INDEX} has no transcript: {error}"
        ) from error


def serve(role: str, words: int, fmt: str | None, transcript: Path | None,
          budget: int | None = DEFAULT_BYTES, session_id: str | None = None) -> int:
    if transcript is None:
        if session_id:
            resolved_fmt, path = resolve_id(session_id)
            if fmt and fmt != resolved_fmt:
                return _fail(
                    f"session {session_id!r} resolves to {resolved_fmt}, not {fmt}",
                    "drop --format, or name the session id of that harness's transcript",
                )
        else:
            resolved_fmt, path = resolve(role)
            if fmt and fmt != resolved_fmt:
                return _fail(
                    f"topic {role!r} resolves to {resolved_fmt}, not {fmt}",
                    "drop --format, or pass the topic whose session is that harness's",
                )
    else:
        resolved_fmt, path = fmt or "claude-code", transcript
    try:
        extract = resolve_extract()
    except Refusal as refusal:
        return _fail(str(refusal), f"add {EXTRACT_KEY} to {DEFAULTS}, or export it")
    if shutil.which(extract) is None:
        return _fail(
            f"{extract} is not on PATH",
            f"install {extract}, or set {EXTRACT_KEY} to its path in {DEFAULTS}",
        )
    def run(limit: int) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [extract, "extract", str(path), "--format", resolved_fmt,
             "--prose-only", "--max-words", str(limit)],
            capture_output=True, text=True, timeout=120,
        )

    result = run(words)
    # REFIT on MEASURED bytes, searching for the LARGEST set that fits. Two measured reasons this
    # is a search and not a halving loop: the size curve is STEPWISE (one big record added 2,495 B
    # between neighbouring bounds), and blind halving UNDER-SERVES -- it stopped at 1,628 B when a
    # ~3.1 KB render fitted the same budget. Records are emitted WHOLE, so no step of this search
    # can serve prose cut in the middle of a sentence.
    used = words
    # ALWAYS BOUND: this is reported in the header below, so it must exist on EVERY path -- when the
    # already-fitted render never enters the refit block it is None, and leaving it undefined made the
    # header itself raise UnboundLocalError (measured: --words 400 --budget 9000 on a small session,
    # which is exactly a successor's COMMON case: a generous budget over a short transcript).
    overshoot = None
    if budget is not None and result.returncode == 0 and len(result.stdout.encode()) > budget:
        low, high, best = MIN_WORDS, words, None
        smallest = run(low)
        if len(smallest.stdout.encode()) > budget:
            # OPERATOR, 2026-12-24: "it may become more words than the 3000 given. thats fine".
            # So an overshoot is NOT a refusal and NEVER a truncation: serve the smallest whole
            # set, which is the least that can be said, and SAY that it went over so the caller
            # is not misled about the size it received.
            result, used = smallest, low
            overshoot = len(smallest.stdout.encode())
        else:
            overshoot = None
        while overshoot is None and low <= high:
            mid = (low + high) // 2
            candidate = run(mid)
            if candidate.returncode == 0 and len(candidate.stdout.encode()) <= budget:
                best, used = candidate, mid
                low = mid + 1
            else:
                high = mid - 1
        if overshoot is None:
            result = best if best is not None else smallest
            used = used if best is not None else MIN_WORDS
    body = result.stdout
    if result.returncode != 0:
        return _fail(
            f"{extract} extract exited {result.returncode} for {path}",
            (result.stderr.strip().splitlines() or ["no stderr"])[0],
        )
    if not body.strip():
        return _fail(
            f"the extract of {path} is EMPTY",
            "the transcript may be a session that never produced prose; read STATE.md instead",
        )
    overshoot_note = (
        f", OVER the {budget} B guideline as allowed (a whole record does not fit)"
        if overshoot is not None else ""
    )
    print(
        f"== {role} resume prose [{resolved_fmt}] source {path} "
        f"(~{used} words, {len(body.encode())} B{overshoot_note}) ==",
        file=sys.stderr,
    )
    sys.stdout.write(body if body.endswith("\n") else body + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl resume-prose",
        description="Bounded prose of a topic's LAST session (or an explicit session id): operator "
                    "turns, interview answers and the harness's own compaction summaries. Servable "
                    "in ONE call.",
    )
    parser.add_argument("topic", nargs="?", default="",
                        help="the topic whose last-session prose to serve (resolved from "
                             "sessions/index.tsv); optional when --session-id or --transcript is given")
    parser.add_argument("--session-id", "--prose-from-id", dest="session_id", default="",
                        help="serve this explicit session id resolved across the harness transcript "
                             "stores (claude, pi, codex) -- no index row needed")
    parser.add_argument(
        "--words", type=int, default=DEFAULT_WORDS,
        help=f"the prose bound (~4 chars/word; {DEFAULT_WORDS} measured ~3.5 KB). A NEGATIVE "
             "value refits from the largest bound that stays under --budget, like extract does",
    )
    parser.add_argument("--budget", type=int, default=DEFAULT_BYTES,
                    help=f"served-BYTE ceiling ({DEFAULT_BYTES} default). MEASURED reason this exists: "
                         "the --max-words bound adds records WHOLE, so its size curve is STEPWISE "
                         "(1100 words -> +201 B, then 1200 -> +2,495 B on one big record) and cannot "
                         "target a byte count by itself. This refits --words DOWNWARD until the "
                         "MEASURED output fits, so the prose stays whole AND the size is bounded")
    parser.add_argument("--format", choices=("claude-code", "pi", "codex"), default=None,
                    help="override the harness; refused when it disagrees with the resolved session")
    parser.add_argument("--transcript", type=Path, default=None,
                    help="serve this transcript instead of the topic's recorded session")
    parser.add_argument("--plan-only", action="store_true",
                    help="report what WOULD be served and its refit, resolving nothing else")
    args = parser.parse_args(argv)
    label = args.topic or (args.session_id or "transcript")
    if not args.topic and not args.session_id and args.transcript is None:
        return _fail("no topic or --session-id or --transcript was given",
                     "pass a topic, --session-id ID, or --transcript PATH")

    try:
        if args.transcript is not None:
            transcript = args.transcript
            if not transcript.is_file():
                return _fail(f"transcript {transcript} is not a regular file", "pass a real transcript path")
            if args.plan_only:
                print(f"{label}: would serve {transcript} (~{args.words} words)")
                return 0
            return serve(label, args.words, args.format, transcript, args.budget)

        if args.session_id:
            if args.plan_only:
                fmt, path = resolve_id(args.session_id)
                print(f"{args.session_id}: {fmt} session, transcript {path}, ~{args.words} words")
                return 0
            return serve(label, args.words, args.format, None, args.budget,
                         session_id=args.session_id)

        if args.plan_only:
            fmt, path = resolve(args.topic)
            print(f"{args.topic}: {fmt} session, transcript {path}, ~{args.words} words")
            return 0
        return serve(args.topic, args.words, args.format, None, args.budget)
    except Refusal as refusal:
        return _fail(str(refusal), "record the topic's session id, pass --session-id ID, or serve --transcript PATH")


if __name__ == "__main__":
    sys.exit(main())
