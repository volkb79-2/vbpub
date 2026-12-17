#!/usr/bin/env python3
"""Bootstrap wp-aio's stable CIU root during an offline bundle install.

The adapter creates only the persistent stack directory, its git identity and
the instance launcher. The installed stack itself owns its configuration after
the release is installed: ``bootstrap.sh`` reads ``bootstrap.env`` in the stack
folder and CIU writes its own state under ``stack/.ciu/``, so updates never
rewrite the operator's domain set, receipts or secrets.

Why the three pieces exist:

``stack/`` and its empty git identity
    CIU-163 (open): a standalone CIU root that is not a git repository cannot
    run ``ciu env generate`` or ``ciu up``. The installed instance must not need
    the vbpub checkout, so the identity is created here, exactly as
    ``tls-edge/installer/adapter.py::_ensure_git`` does for the same reason.

``bin/wp-aio``
    The stack's one entry point. It is NOT a venv console script -- this
    project ships no Python package, and get.py refuses a ``LAUNCHERS`` entry
    whose ``venv/bin/<cmd>`` does not exist -- so the adapter writes it. It
    always runs the ACTIVE release's ``bootstrap.sh`` from the stable folder
    and puts that folder first on ``PATH``, so the ``ciu`` the stack runs is
    this installation's pinned wheel (``stack/ciu`` is get.py's own stub for
    ``current/venv/bin/ciu``).
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

STACK_DIR = "stack"
LAUNCHER = "wp-aio"


def _release_root(raw: str) -> Path:
    release_root = Path(raw).resolve()
    if (
        release_root.name != "tree"
        or release_root.parent.parent.name != "releases"
        or len(release_root.parents) < 3
    ):
        raise ValueError(f"unexpected CMRU release tree path: {release_root}")
    return release_root


def _ensure_git(stack: Path, project: str = "wp-aio") -> None:
    """Create the empty git identity CIU currently requires (backlog CIU-163)."""
    if (stack / ".git").exists():
        return
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": f"{project}-installer",
        "GIT_AUTHOR_EMAIL": f"{project}-installer@localhost",
        "GIT_COMMITTER_NAME": f"{project}-installer",
        "GIT_COMMITTER_EMAIL": f"{project}-installer@localhost",
    })
    for argv in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "commit", "-q", "--allow-empty", "-m", f"{project} instance root (installer)"],
    ):
        result = subprocess.run(argv, cwd=stack, env=env, capture_output=True, text=True)
        if result.returncode:
            details = (result.stdout + result.stderr).strip()
            raise RuntimeError(f"{' '.join(argv)} failed: {details}")


def prepare(instance_root: Path) -> None:
    stack = instance_root / STACK_DIR
    stack.mkdir(mode=0o755, exist_ok=True)
    if stack.is_symlink() or not stack.is_dir():
        raise FileExistsError(f"{stack} must be a plain directory")
    _ensure_git(stack)


def _launcher_bytes(instance_root: Path) -> bytes:
    """The launcher script; every value it needs is fixed at install time."""
    base = os.path.abspath(str(instance_root))
    if any(char in base for char in "\n\r\0"):
        raise ValueError(f"install root {base!r} contains a control character")
    quoted = re.sub(r"([\"\\$`])", r"\\\1", base)
    return (
        "#!/bin/sh\n"
        f"# wp-aio instance launcher, written by installer/adapter.py for {quoted}.\n"
        "# Runs the ACTIVE release's bootstrap.sh from the stable stack folder with\n"
        "# the ciu this installation pins; the next install/update rewrites it, so\n"
        "# edit bootstrap.env (or bootstrap.env.local beside it) instead of this.\n"
        "set -eu\n"
        f'ROOT="{quoted}"\n'
        'STACK="$ROOT/stack"\n'
        'if [ ! -f "$STACK/bootstrap.sh" ]; then\n'
        "    printf 'wp-aio: %s is missing; reinstall the instance\\n'"
        ' "$STACK/bootstrap.sh" >&2\n'
        "    exit 1\n"
        "fi\n"
        '# `stack/` first on PATH: `ciu` is the installer\'s stub for the wheel this\n'
        "# installation pins, and bootstrap.env's WP_AIO_CIU default resolves to it.\n"
        'PATH="$STACK:$PATH"\n'
        "export PATH\n"
        '# The stack\'s hooks run under the bundled interpreter, not the host\'s:\n'
        '# bootstrap.env only fills an unset name, so this wins over its default.\n'
        'WP_AIO_PYTHON="$ROOT/current/venv/bin/python"\n'
        "export WP_AIO_PYTHON\n"
        'exec bash "$STACK/bootstrap.sh" "$@"\n'
    ).encode("utf-8")


def write_launcher(instance_root: Path) -> None:
    """Atomically write <root>/bin/wp-aio, idempotently (install and update)."""
    bindir = instance_root / "bin"
    bindir.mkdir(mode=0o755, exist_ok=True)
    if bindir.is_symlink() or not bindir.is_dir():
        raise FileExistsError(f"{bindir} must be a plain directory")
    target = bindir / LAUNCHER
    if target.is_symlink() or (os.path.lexists(target) and not target.is_file()):
        raise FileExistsError(f"{target} must be a regular file")
    data = _launcher_bytes(instance_root)
    tmp = bindir / f".{LAUNCHER}.tmp"
    if os.path.lexists(tmp):
        tmp.unlink()
    tmp.write_bytes(data)
    (os.chmod)(tmp, stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
    os.replace(tmp, target)


def bootstrap(instance_root: Path) -> None:
    """First install: the stack folder, its git identity and the launcher."""
    prepare(instance_root)
    write_launcher(instance_root)


def apply(instance_root: Path) -> None:
    """Update/rollback: keep the folder and identity, rewrite the launcher."""
    prepare(instance_root)
    write_launcher(instance_root)


def check(instance_root: Path) -> None:
    stack = instance_root / STACK_DIR
    required = (
        stack / ".git",
        stack / "ciu",
        stack / ".gitignore",
        stack / "bootstrap.sh",
        stack / "bootstrap.env",
        instance_root / "bin" / "ciu",
        instance_root / "bin" / LAUNCHER,
    )
    missing = [path for path in required if not os.path.lexists(path)]
    if missing:
        raise RuntimeError(
            "instance is incomplete; missing " + ", ".join(str(path) for path in missing)
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bootstrap", "apply", "health", "rollback"))
    parser.add_argument("--release-root", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)

    try:
        instance_root = _release_root(args.release_root).parents[2]
        if args.action == "health":
            check(instance_root)
        elif args.action == "bootstrap":
            bootstrap(instance_root)
        else:
            apply(instance_root)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"[ERROR] wp-aio adapter {args.action}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
