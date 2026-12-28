#!/usr/bin/env python3
"""``ctl-read-geometry`` -- the read geometry of ``resume-read.sh`` as ONE Python helper (AGC-84).

The reader's path geometry and no-argument topic derivation live in the shared controller module
``agctl/src/agctl/controller/persistence.py``. This stdlib-only helper exposes them to the shell
reader so the bash bodies stay byte-identical fallbacks when this file is absent (the deployed
``flat/`` copy, or a mutation-staging tree that carries only the shell script).

Subcommands, each printing ONE path line on stdout (exit 0), or exit 2 on a refusal:

  state-dir <role> <state>   the directory whose STATE.md the reader serves (export-gated like the
                             shell: ``CTL_SESSION_DIR``/``RESUME_SESSION_DIR`` only when the dir
                             holds a STATE.md AND is a registered row of the role).
  handoff <role> <state>     the directory whose HANDOFF.md the reader serves (``RESUME_HANDOFF_DIR``
                             existence-gated, exports ownership-gated, first row with HANDOFF.md).
  derive-topic <state>       the no-argument topic: carriers (``AGCTL_TOPIC``, ``CTX_TOPIC``,
                             ``PI_CTL_NAME``), then ``resolve_session`` with
                             ``CTL_SESSION_ID``/``CLAUDE_CODE_SESSION_ID`` (binding -> index row ->
                             ``topic`` marker; ``main`` alias), then a cwd inside a topic directory.
                             A ``conflict`` between evidence classes is REFUSED (exit 2) -- never
                             guessed. Prints nothing when nothing derives.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_persistence():
    source = SCRIPT_DIR.parents[1] / "agctl/src"
    path = source / "agctl/controller/persistence.py"
    name = "agctl.controller.persistence"
    package = sys.modules.setdefault("agctl.controller", types.ModuleType("agctl.controller"))
    package.__path__ = [str(path.parent)]
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"ctl-read-geometry: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


P = _load_persistence()


def _plain(value: str) -> bool:
    return bool(value) and P.ROLE_NAME_RE.fullmatch(value) is not None


def _session_id(environment) -> str:
    """The harness session id the reader keys on: CTL_SESSION_ID then CLAUDE_CODE_SESSION_ID;
    a malformed id is skipped (never repaired), as in resume-read.sh."""
    value = (environment.get("CTL_SESSION_ID") or environment.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    return value if _plain(value) else ""


def _cwd_topic(state: Path) -> str:
    """A cwd inside a direct child of the state root holding a readable regular STATE.md."""
    try:
        state_real = state.resolve()
        current = Path.cwd().resolve()
    except OSError:
        return ""
    for directory in [current, *current.parents]:
        if directory == state_real:
            return ""
        if directory.parent != state_real:
            continue
        name = directory.name
        if not _plain(name) or directory.is_symlink():
            return ""
        state_file = directory / "STATE.md"
        if state_file.is_symlink() or not state_file.is_file():
            return ""
        try:
            with state_file.open("rb"):
                pass
        except OSError:
            return ""
        return name
    return ""


def derive_topic(state: Path, environment) -> str | None:
    """The no-argument topic, or None on a refusal (`conflict` evidence -- never guessed)."""
    carried, _source = P.carrier_topic(environment)
    if carried:
        return carried
    result = P.resolve_session(state, _session_id(environment), env=environment)
    if result["evidence"] == "conflict":
        return None
    if result["topic"]:
        return P.main_name(result["topic"])
    return _cwd_topic(state)


USAGE = "usage: ctl-read-geometry.py {state-dir <role> <state>|handoff <role> <state>|derive-topic <state>}"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("-h", "--help"):
        if not argv:
            print(USAGE, file=sys.stderr)
            return 2
    if argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command = argv[0]
    if command == "state-dir" and len(argv) == 3:
        path, _source = P.state_base(Path(argv[2]), argv[1], honour_exports=True)
        print(path)
        return 0
    if command == "handoff" and len(argv) == 3:
        path, _source = P.handoff_base(Path(argv[2]), argv[1], honour_exports=True)
        print(path)
        return 0
    if command == "derive-topic" and len(argv) == 2:
        topic = derive_topic(Path(argv[1]), os.environ)
        if topic is None:
            print("ctl-read-geometry: session evidence conflicts; refusing to guess a topic",
                  file=sys.stderr)
            return 2
        if topic:
            print(topic)
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
