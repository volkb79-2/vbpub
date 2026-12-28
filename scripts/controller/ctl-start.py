#!/usr/bin/env python3
"""Prepare a controller TOPIC for `ctl start` / `ctl resume` and build the seed prose.

This is the old `ctl new` creation code, owned here because `ctl start` now
auto-creates a topic's persistence instead of a separate operator verb. It:

  * publishes `<state>/<topic>/STATE.md` from the packaged skeleton when the topic
    does not exist (never overwriting an existing topic's files);
  * renders `<state>/<topic>/PRIME.md` from the generic template through
    `ctl-prime.py` when it is absent (never replacing an existing prime);
  * creates `<state>/sessions/<session-id>` and writes the session marker `topic`.
    It does NOT register the session in `sessions/index.tsv`: a refused launch
    must never replace the topic's active registration. The launchers call the
    `commit` subcommand AFTER the harness launch is confirmed; `commit` calls
    the ONE writer `ctl-compact.py:register_session`;
  * with --prose-from, renders the bounded prose through the SAME extractor
    `ctl resume-prose` uses (`ctl-resume-prose.py`), wraps it in a fenced block
    with the operator's wording, and saves it under the new session dir as
    `seed-prose.md`.

It launches NOTHING. The launchers paste the saved artifact into the composer
(unsent: paste-buffer, never Enter).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SESSION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
STATE_ROOT_NAME = ".controller-state"
SEED_PROSE_NAME = "seed-prose.md"


class Refusal(ValueError):
    """A refused preparation (a refusal leaves the tree as it found it where possible)."""


def repo_root(raw: str | None) -> Path:
    if raw is not None:
        path = Path(raw).expanduser()
        if not path.is_dir():
            raise Refusal(f"--repo-root is not a directory: {path}")
        return path.resolve()
    current = Path.cwd().resolve()
    for candidate in (current, *current.parents):
        if (candidate / "scripts/controller/ctl").is_file():
            return candidate
    own = Path(__file__).resolve().parents[2]
    if (own / "scripts/controller/ctl").is_file():
        return own
    raise Refusal("cannot find the repository root; run inside a checkout or pass --repo-root")


def state_root(raw: str | None, repository: Path) -> Path:
    if raw is not None:
        if not raw.strip():
            raise Refusal("--state-dir names no directory (the value is empty)")
        return Path(raw).expanduser().absolute()
    env = os.environ.get("CTL_STATE_ROOT")
    if env and env.strip():
        return Path(env).expanduser().absolute()
    ctx = os.environ.get("CTX_STATE_DIR")
    if ctx and ctx.strip():
        return Path(ctx).expanduser().absolute()
    # NEVER discover `.controller-state` by walking up from the caller's cwd: a test or a
    # tool invoked from the shared checkout would write into the LIVE state root. The
    # repository of the script (or the explicit --repo-root) decides, as it did in ctl-new.
    return repository / STATE_ROOT_NAME


def controller_template(topic: str) -> str:
    try:
        resources.files("agctl")
    except ModuleNotFoundError:
        source_package = Path(__file__).resolve().parents[2] / "agctl/src"
        if (source_package / "agctl/__init__.py").is_file():
            sys.path.insert(0, str(source_package))
    try:
        template = (
            resources.files("agctl")
            .joinpath("templates/controller-state.md")
            .read_text(encoding="utf-8")
        )
    except (ModuleNotFoundError, OSError, UnicodeError) as error:
        raise Refusal(f"cannot read packaged controller STATE template: {error}") from None
    if "{{PROJECT}}" not in template:
        raise Refusal("packaged controller STATE template has no {{PROJECT}} marker")
    rendered = template.replace("{{PROJECT}}", topic)
    if "{{PROJECT}}" in rendered:
        raise Refusal("packaged controller STATE template contains an unresolved project marker")
    header = rendered.splitlines()[0] if rendered.splitlines() else ""
    if not header.startswith("# ── STATE front-matter"):
        raise Refusal("packaged controller STATE template does not start with the STATE front-matter block")
    if "# state-order: ascending" not in rendered or "# state-seq: 0 " not in template:
        raise Refusal("packaged controller STATE template lacks the declared state-order/state-seq 0")
    return rendered


def publish_state(root: Path, topic: str, content: str) -> Path:
    """Publish the complete STATE.md atomically; STATE.md itself registers the topic."""
    target = root / topic
    if target.exists() or target.is_symlink():
        state_file = target / "STATE.md"
        if state_file.exists() or state_file.is_symlink():
            raise Refusal(f"controller topic already exists: {state_file}")
        raise Refusal(f"controller topic directory already exists without STATE.md: {target}; refusing to reuse it")
    root_created = not root.exists()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise Refusal(f"cannot create controller state root {root}: {error}") from None
    temp_path: Path | None = None
    target_created = False
    state_published = False
    try:
        fd, name = tempfile.mkstemp(prefix=".controller-start-", dir=root)
        temp_path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.mkdir(target)
        except FileExistsError:
            raise Refusal(
                f"controller topic directory already exists without STATE.md: {target}; refusing to reuse it"
            ) from None
        target_created = True
        os.link(temp_path, target / "STATE.md")
        state_published = True
        temp_path.unlink()
        temp_path = None
        directory_fd = os.open(target, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Refusal:
        if state_published:
            (target / "STATE.md").unlink(missing_ok=True)
        if target_created:
            target.rmdir()
        raise
    except OSError as error:
        if state_published:
            (target / "STATE.md").unlink(missing_ok=True)
        if target_created:
            target.rmdir()
        raise Refusal(f"cannot publish {target / 'STATE.md'}: {error}") from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        if root_created:
            try:
                root.rmdir()
            except OSError:
                pass
    return target / "STATE.md"


def load_compact():
    path = Path(__file__).resolve().parent / "ctl-compact.py"
    name = "ctl_compact_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Refusal(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_marker(session_dir: Path) -> str:
    try:
        return (session_dir / "topic").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def write_topic_marker(session_dir: Path, topic: str, *, create: bool) -> None:
    marker = session_dir / "topic"
    current = read_marker(session_dir)
    if create:
        if current == topic and marker.exists():
            return
        temporary = session_dir / f".topic.{os.getpid()}"
        temporary.write_text(topic + "\n", encoding="utf-8")
        temporary.replace(marker)
    else:
        if current == topic:
            if not marker.exists():
                temporary = session_dir / f".topic.{os.getpid()}"
                temporary.write_text(topic + "\n", encoding="utf-8")
                temporary.replace(marker)
            return
        if current:
            raise Refusal(
                f"session {session_dir.name!r} is already recorded as topic {current!r} "
                f"at {session_dir / 'topic'}; refusing to rewrite it to {topic!r}"
            )
        temporary = session_dir / f".topic.{os.getpid()}"
        temporary.write_text(topic + "\n", encoding="utf-8")
        temporary.replace(marker)


def ensure_session_dir(root: Path, session_id: str, topic: str | None, *, create_marker: bool) -> Path:
    if not SESSION_ID_RE.fullmatch(session_id) or session_id in {".", ".."}:
        raise Refusal(f"invalid session id {session_id!r}; use a plain directory name")
    session_dir = root / "sessions" / session_id
    if session_dir.is_symlink():
        raise Refusal(f"session dir is a symlink: {session_dir}")
    for sub in ("compact", "briefs", "reviews", "runs"):
        (session_dir / sub).mkdir(parents=True, exist_ok=True)
    if topic:
        write_topic_marker(session_dir, topic, create=create_marker)
    return session_dir


# The operational role a ctl-start launch binds: this verb is the controller launcher (`ctl start`
# / `ctl resume`); the agctl lifecycle vocabulary calls that role `controller`.
OPERATIONAL_ROLE = "controller"


def write_launch_binding(root: Path, topic: str, session_id: str, session_dir: Path,
                         module) -> str | None:
    """Write the versioned per-session `binding.json` at COMMIT (AGC-84).

    Called only after the readiness-confirmed commit and only after `register_session` accepted the
    row: the record (`agctl-session-binding/1`) names the conversation, topic, operational role
    (`controller`), harness and account markers, and the state root. A binding already naming
    THIS topic stands (a resumed conversation keeps its original creation time); one naming
    another topic is rewritten for the topic just committed. Returns the record written, or None
    when a binding already stood; a failure is reported as a WARN message (never raised) -- the
    registration already committed is the durable fact.
    """
    persistence = module._persist
    existing, _error = persistence.read_binding(session_dir)
    if existing is not None and existing.get("topic") == topic:
        return None
    try:
        return persistence.write_binding(
            session_dir, session_id=session_id, topic=topic, role=OPERATIONAL_ROLE,
            harness=session_harness(root, session_id), account=session_account(root, session_dir),
            state_root_path=root,
        )
    except Exception as issue:  # noqa: BLE001 - fail-open: registration already committed
        print(f"WARN: could not write binding.json for {session_id!r}: {issue}", file=sys.stderr)
        return None


def register_session_for_topic(root: Path, topic: str, session_id: str,
                               *, operation_id: str | None = None) -> dict:
    """Register an existing session directory for `topic` (the COMMIT step).

    `operation_id` is passed through to the ONE writer (`ctl-compact.py:register_session`), which
    echoes it in the result as a diagnostic; the retry guard is the row comparison. After the
    index row is accepted, the versioned per-session `binding.json` is ensured (fail-open with a
    WARN on stderr; a binding failure never turns an accepted registration into a failure)."""
    normalized_operation_id = (operation_id or "").strip() or None
    if not SESSION_ID_RE.fullmatch(session_id) or session_id in {".", ".."}:
        raise Refusal(f"invalid session id {session_id!r}; use a plain directory name")
    if not PROJECT_RE.fullmatch(topic) or topic in {".", ".."}:
        raise Refusal(
            f"invalid controller topic {topic!r}; use letters, digits, dot, underscore or hyphen, "
            "beginning with a letter or digit"
        )
    session_dir = root / "sessions" / session_id
    if session_dir.is_symlink() or not session_dir.is_dir():
        raise Refusal(
            f"session directory does not exist for {session_id!r}: {session_dir}; run prepare first"
        )
    module = load_compact()
    result = module.register_session(root, topic, session_dir, operation_id=normalized_operation_id)
    if not result.get("ok"):
        raise Refusal(
            f"could not register session {session_id} for topic {topic}: {result.get('reason')}"
        )
    binding_record = write_launch_binding(root, topic, session_id, session_dir, module)
    if binding_record is not None:
        result = {**result, "binding": str(module._persist.binding_path(session_dir))}
    # The unchanged-row path returns early without echoing the id; the commit still carries the
    # caller's operation id so a retrying launch can confirm which operation it was.
    if normalized_operation_id is not None and result.get("operation_id") is None:
        result = {**result, "operation_id": normalized_operation_id}
    return result


def resolve_recorded_id(root: Path, topic: str) -> str:
    """The session id `sessions/index.tsv` records for `topic`.

    NEWEST ROW WINS: `ctl-compact.py:session_dirs` reads the table last-row-wins, and a legacy
    table can hold more than one row for a topic (the ONE writer `register_session` replaces
    them, but older state predates it). Returning the FIRST row let topic resume pick an older
    conversation than every other reader. The id is returned as the directory leaf under
    `<root>/sessions/` (the shape `commit` writes)."""
    index = root / "sessions" / "index.tsv"
    if not index.is_file():
        raise Refusal(f"no session index at {index}")
    found = ""
    for line in index.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0].strip() == topic and fields[1].strip():
            found = fields[1].strip()
    if found:
        directory = Path(found)
        return directory.name if directory.is_absolute() else found
    raise Refusal(f"no session id recorded for topic {topic!r} in {index}")


HARNESS_NAMES = ("pi", "claude", "codex")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def read_marker_file(session_dir: Path, name: str) -> str:
    try:
        return (session_dir / name).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def write_marker_file(session_dir: Path, name: str, value: str, *, create: bool) -> None:
    if not value:
        return
    if not SESSION_ID_RE.fullmatch(Path(session_dir).name):
        return
    marker = session_dir / name
    current = read_marker_file(session_dir, name)
    if current == value and marker.exists():
        return
    if not create and current and current != value:
        raise Refusal(
            f"session {session_dir.name!r} is already recorded with {name} {current!r} "
            f"at {marker}; refusing to rewrite it to {value!r}"
        )
    if not create and current:
        return
    temporary = session_dir / f".{name}.{os.getpid()}"
    temporary.write_text(value + "\n", encoding="utf-8")
    temporary.replace(marker)


def session_harness(root: Path, session_id: str) -> str:
    """The HARNESS a recorded conversation belongs to, from evidence on disk.

    1. the `<session_dir>/harness` marker written at prepare (new sessions);
    2. else the transcript store that holds the id under the HOME's pi/claude dirs;
    3. else the pi namespace shape (`vbpub-...`, pi's launcher naming) -> pi, a UUID -> claude.
    Empty when nothing identifies it."""
    session_dir = root / "sessions" / session_id
    recorded = read_marker_file(session_dir, "harness")
    if recorded in HARNESS_NAMES:
        return recorded
    home = Path.home()
    pi_store = Path(os.environ.get("PI_CTL_SESSION_DIR") or (home / ".pi/agent/sessions"))
    uuid_match = UUID_RE.search(session_id)
    token = uuid_match.group(0) if uuid_match else session_id
    try:
        if token and (list(pi_store.glob(f"*/*{token}*.jsonl")) or list(pi_store.glob(f"*{token}*.jsonl"))):
            return "pi"
    except OSError:
        pass
    try:
        if token and list((home / ".claude/projects").glob(f"*/*{token}*.jsonl")):
            return "claude"
    except OSError:
        pass
    if session_id.startswith("vbpub-"):
        return "pi"
    if UUID_RE.fullmatch(session_id):
        return "claude"
    return ""


def session_account(root: Path, session_dir: Path) -> str:
    return read_marker_file(session_dir, "account")


def account_warning(expected: str, recorded: str, session_id: str, topic: str) -> str:
    """A conversation recorded on another ACCOUNT may legitimately be resumed on a new route
    (AGC-26 relaunch moves a session onto another account), so a mismatch is ANNOUNCED, never a
    refusal. The harness is the hard boundary; the account is a visible change."""
    if not expected or not recorded or expected == recorded:
        return ""
    print(
        f"WARN: conversation {session_id!r} for topic {topic or '<none>'!r} was recorded on account "
        f"{recorded!r}; this resume uses account {expected!r}",
        file=sys.stderr,
    )
    return "1"


def expected_harness_check(expected: str, actual: str, session_id: str, topic: str, resuming: str) -> None:
    if not expected or not actual or expected == actual:
        return
    remedy = f"ctl -H {resuming} start --topic {topic} --prose-from {session_id}" if topic else \
        f"ctl -H {resuming} start --prose-from {session_id}"
    raise Refusal(
        f"conversation {session_id!r} for topic {topic or '<none>'!r} belongs to harness {actual!r}, "
        f"not {expected!r}: a conversation on another harness cannot be resumed here; "
        f"start a fresh one with the old prose seeded ({remedy}), or resume it on {actual!r}"
    )


def infer_recorded_id_is_pi(root: Path, session_id: str) -> bool:
    return session_harness(root, session_id) == "pi"


def derive_topic_for_session(root: Path, session_id: str) -> str:
    session_dir = root / "sessions" / session_id
    marker = read_marker(session_dir)
    if marker:
        return marker
    index = root / "sessions" / "index.tsv"
    if index.is_file():
        for line in index.read_text(encoding="utf-8").splitlines():
            fields = line.split("\t")
            if len(fields) >= 2 and fields[1].strip():
                directory = fields[1].strip()
                leaf = Path(directory).name if directory.startswith("/") else directory
                if leaf == session_id and fields[0].strip():
                    return fields[0].strip()
    return ""


def topic_exists(root: Path, topic: str) -> bool:
    if (root / topic / "STATE.md").is_file():
        return True
    index = root / "sessions" / "index.tsv"
    if not index.is_file():
        return False
    for line in index.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0].strip() == topic and fields[1].strip():
            directory = Path(fields[1].strip())
            candidate = directory if directory.is_absolute() else root / "sessions" / directory
            if (candidate / "STATE.md").is_file():
                return True
    return False


def ensure_topic(root: Path, repository: Path, topic: str) -> list[str]:
    if not PROJECT_RE.fullmatch(topic) or topic in {".", ".."}:
        raise Refusal(
            f"invalid controller topic {topic!r}; use letters, digits, dot, underscore or hyphen, "
            "beginning with a letter or digit"
        )
    notes: list[str] = []
    state_file = root / topic / "STATE.md"
    if not state_file.exists():
        content = controller_template(topic)
        publish_state(root, topic, content)
        notes.append(f"STATE created from the skeleton: {state_file}")
    prime = root / topic / "PRIME.md"
    if prime.exists():
        notes.append(f"PRIME kept: {prime}")
    else:
        command = [
            sys.executable, "-I", str(Path(__file__).resolve().parent / "ctl-prime.py"),
            topic, "--state-dir", str(root), "--repo-root", str(repository),
        ]
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if result.returncode != 0 or not prime.is_file():
            detail = (result.stderr or result.stdout).strip()
            raise Refusal(f"the generic prime cannot be rendered for {topic!r}: {detail}")
        notes.append(f"PRIME rendered: {prime}")
    return notes


def fence_for(body: str) -> str:
    longest = max((len(match.group(0)) for match in re.finditer(r"`+", body)), default=0)
    return "`" * max(3, longest + 1)


def prose_block(topic: str, body: str) -> str:
    fence = fence_for(body)
    return (
        "Below you find the last prose/summaries from the last session. We will continue its work "
        f"in the context of your controller role {topic}:\n\n"
        f"{fence}\n{body.rstrip(chr(10))}\n{fence}\n"
    )


def build_prose(old_session_id: str, topic: str, session_dir: Path) -> Path:
    script = Path(__file__).resolve().parent / "ctl-resume-prose.py"
    command = [sys.executable, "-I", str(script), f"--session-id={old_session_id}"]
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as error:
        raise Refusal(f"cannot run ctl-resume-prose.py for {old_session_id}: {error}") from None
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise Refusal(f"prose extraction for session {old_session_id} refused: {detail}")
    body = result.stdout
    if not body.strip():
        raise Refusal(f"prose extraction for session {old_session_id} returned EMPTY output")
    artifact = session_dir / SEED_PROSE_NAME
    temporary = session_dir / f".{SEED_PROSE_NAME}.{os.getpid()}"
    temporary.write_text(prose_block(topic, body), encoding="utf-8", newline="\n")
    temporary.replace(artifact)
    return artifact


def emit(**pairs: object) -> None:
    for key, value in pairs.items():
        print(f"{key}\t{'' if value is None else value}")


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl start",
        description="Prepare a controller topic's persistence/session (and optional seed prose). "
                    "Used by `ctl start` and `ctl resume`.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="ensure a topic and prepare a new session id (no registration)")
    prepare.add_argument("--topic", dest="topic", required=True)
    prepare.add_argument("--session-id", required=True)
    prepare.add_argument("--prose-from", default="")
    prepare.add_argument("--harness", default="", choices=("", *HARNESS_NAMES))
    prepare.add_argument("--account", default="")
    prepare.add_argument("--state-dir")
    prepare.add_argument("--repo-root")

    resume = sub.add_parser("resume", help="resolve/ensure a recorded session for resume (no registration)")
    resume.add_argument("--topic", dest="topic", default="")
    resume.add_argument("--session-id", default="")
    resume.add_argument("--harness", default="", choices=("", *HARNESS_NAMES),
                        help="the harness this resume runs on; a conversation recorded for another "
                             "harness is refused (fresh start with --prose-from instead)")
    resume.add_argument("--adopt", action="store_true",
                        help="explicitly adopt an explicit --session-id that differs from the topic's "
                             "index row (or has no row); announced loudly")
    resume.add_argument("--account", default="")
    resume.add_argument("--state-dir")
    resume.add_argument("--repo-root")

    resolve = sub.add_parser("resolve", help="READ-ONLY resolution of a topic's recorded session "
                             "(index row + harness + account; creates nothing)")
    resolve.add_argument("--topic", dest="topic", required=True)
    resolve.add_argument("--harness", default="", choices=("", *HARNESS_NAMES))
    resolve.add_argument("--account", default="")
    resolve.add_argument("--state-dir")
    resolve.add_argument("--repo-root")

    commit = sub.add_parser("commit", help="register a prepared session in sessions/index.tsv")
    commit.add_argument("--topic", dest="topic", required=True)
    commit.add_argument("--session-id", required=True)
    commit.add_argument("--operation-id", default="", metavar="ID",
                        help="optional caller-chosen operation id echoed in the commit result")
    commit.add_argument("--state-dir")
    commit.add_argument("--repo-root")

    recorded = sub.add_parser("recorded-id", help="print the recorded session id for a topic")
    recorded.add_argument("--topic", dest="topic", required=True)
    recorded.add_argument("--state-dir")
    recorded.add_argument("--repo-root")

    args = parser.parse_args(argv)
    try:
        repository = repo_root(args.repo_root)
        root = state_root(args.state_dir, repository)
        if args.command == "recorded-id":
            print(resolve_recorded_id(root, args.topic))
            return 0
        if args.command == "commit":
            commit_result = register_session_for_topic(root, args.topic, args.session_id,
                                                       operation_id=args.operation_id)
            session_dir = root / "sessions" / args.session_id
            print(f"session registered: {args.topic}\t{session_dir.name}", file=sys.stderr)
            emit(topic=args.topic, session_id=args.session_id, session_dir=session_dir, registered=True,
                 operation_id=commit_result.get("operation_id"),
                 binding=commit_result.get("binding") or "")
            return 0
        if args.command == "prepare":
            if not PROJECT_RE.fullmatch(args.topic or "") or args.topic in {".", ".."}:
                raise Refusal(
                    f"invalid controller topic {args.topic!r}; use letters, digits, dot, underscore "
                    "or hyphen, beginning with a letter or digit"
                )
            if not SESSION_ID_RE.fullmatch(args.session_id or "") or args.session_id in {".", ".."}:
                raise Refusal(f"invalid session id {args.session_id!r}")
            topic_existed = (root / args.topic / "STATE.md").exists()
            session_existed = (root / "sessions" / args.session_id).exists()
            notes = ensure_topic(root, repository, args.topic)
            session_dir = ensure_session_dir(root, args.session_id, args.topic, create_marker=True)
            if args.harness:
                write_marker_file(session_dir, "harness", args.harness, create=True)
            if args.account:
                write_marker_file(session_dir, "account", args.account, create=True)
            notes.append(
                f"session prepared: {session_dir} (registration deferred until the launch is confirmed; "
                "commit with `ctl start commit`)"
            )
            prose_path = None
            if args.prose_from:
                prose_path = build_prose(args.prose_from, args.topic, session_dir)
                notes.append(f"seed prose saved: {prose_path} (paste unsent; Enter is NOT sent)")
            for note in notes:
                print(note, file=sys.stderr)
            emit(state_root=root, topic=args.topic, topic_dir=root / args.topic,
                 session_id=args.session_id, session_dir=session_dir,
                 harness=args.harness or session_harness(root, args.session_id),
                 account=args.account or session_account(root, session_dir),
                 prose_path=prose_path or "",
                 topic_created=0 if topic_existed else 1,
                 session_created=0 if session_existed else 1)
            return 0
        if args.command == "resolve":
            topic = args.topic or ""
            if not PROJECT_RE.fullmatch(topic) or topic in {".", ".."}:
                raise Refusal(f"invalid controller topic {topic!r}")
            session_id = resolve_recorded_id(root, topic)
            if not SESSION_ID_RE.fullmatch(session_id) or session_id in {".", ".."}:
                raise Refusal(f"invalid session id {session_id!r} recorded for topic {topic!r}")
            harness = session_harness(root, session_id)
            expected_harness_check(args.harness, harness, session_id, topic, args.harness)
            session_dir = root / "sessions" / session_id
            account = session_account(root, session_dir)
            account_warning(args.account, account, session_id, topic)
            emit(state_root=root, topic=topic, topic_dir=root / topic, session_id=session_id,
                 session_dir=session_dir, harness=harness, account=account)
            return 0
        if args.command == "resume":
            topic = args.topic or ""
            session_id = args.session_id or ""
            if not session_id:
                if not topic:
                    raise Refusal("resume needs --topic NAME or a session id")
                session_id = resolve_recorded_id(root, topic)
            if not SESSION_ID_RE.fullmatch(session_id or "") or session_id in {".", ".."}:
                raise Refusal(f"invalid session id {session_id!r}")
            if topic:
                if not PROJECT_RE.fullmatch(topic) or topic in {".", ".."}:
                    raise Refusal(f"invalid controller topic {topic!r}")
                if not topic_exists(root, topic):
                    raise Refusal(
                        f"controller topic {topic!r} does not exist under {root}; use `ctl start --topic {topic}` "
                        "to create it, or resume by session id"
                    )
                # The INDEX is authoritative for a topic. An explicit id that differs from the
                # topic's recorded row used to be silently taken (the launcher passed its private
                # pointer), which could re-register an older conversation as the newest row.
                if args.session_id:
                    indexed = ""
                    try:
                        indexed = resolve_recorded_id(root, topic)
                    except Refusal:
                        indexed = ""
                    if indexed and indexed != session_id and not args.adopt:
                        raise Refusal(
                            f"explicit session id {session_id!r} conflicts with topic {topic!r}'s index row "
                            f"{indexed!r}; the topic index is authoritative -- resume without --session-id "
                            "to use the recorded conversation, or pass --adopt to adopt the explicit id"
                        )
                    if args.adopt and indexed != session_id:
                        print(
                            f"WARN: adopting explicit session id {session_id!r} for topic {topic!r} over "
                            f"the index row {indexed or '<none>'}; registration is committed only after the "
                            "launch is confirmed",
                            file=sys.stderr,
                        )
            elif session_id:
                topic = derive_topic_for_session(root, session_id)
            recorded_harness = session_harness(root, session_id)
            expected_harness_check(args.harness, recorded_harness, session_id, topic, args.harness)
            session_existed = (root / "sessions" / session_id).exists()
            session_dir = ensure_session_dir(root, session_id, topic or None, create_marker=False)
            account_warning(args.account, session_account(root, session_dir), session_id, topic)
            if args.harness:
                write_marker_file(session_dir, "harness", args.harness, create=False)
            for note in (f"session ensured: {session_dir} (registration deferred until the launch is confirmed)",):
                print(note, file=sys.stderr)
            emit(state_root=root, topic=topic, topic_dir=(root / topic) if topic else "",
                 session_id=session_id, session_dir=session_dir,
                 harness=recorded_harness or args.harness,
                 account=session_account(root, session_dir), prose_path="",
                 topic_created=0, session_created=0 if session_existed else 1)
            return 0
        raise Refusal(f"unknown ctl start operation: {args.command}")
    except Refusal as error:
        print(f"ctl start: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())
