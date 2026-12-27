#!/usr/bin/env python3
"""Bootstrap apache-mariadb's stable CIU root during an offline bundle install.

The adapter creates the persistent stack directory, its git identity, the
instance launcher and -- when the operator answered the install-time
``auto_update_timer`` question with true -- a systemd timer that periodically
runs the self-copied installer's ``update``. The installed stack owns its
configuration after the release is installed: ``bootstrap.sh`` reads
``bootstrap.env`` in the stack folder and CIU writes its own state under
``stack/.ciu/``, so updates never rewrite the operator's domain set, receipts or
secrets.

Why the pieces exist:

``stack/`` and its empty git identity
    CIU-163 (open): a standalone CIU root that is not a git repository cannot
    run ``ciu env generate`` or ``ciu up``. The installed instance must not need
    the vbpub checkout, so the identity is created here, exactly as
    ``tls-edge/installer/adapter.py::_ensure_git`` does for the same reason.

``bin/apache-mariadb``
    The stack's one entry point. It is NOT a venv console script -- this
    project ships no Python package, and get.py refuses a ``LAUNCHERS`` entry
    whose ``venv/bin/<cmd>`` does not exist -- so the adapter writes it. It
    always runs the ACTIVE release's ``bootstrap.sh`` from the stable folder
    and puts that folder first on ``PATH``, so the ``ciu`` the stack runs is
    this installation's pinned wheel (``stack/ciu`` is get.py's own stub for
    ``current/venv/bin/ciu``).

auto-update timer (opt-in)
    ``[[project.installer.questions]]`` asks ``auto_update_timer`` (bool,
    default false); get.py stores every answer in ``<root>/shared/answers.toml``
    and exports that path as ``CMRU_INSTALLER_ANSWERS`` before the adapter
    runs. When the answer is true the adapter writes
    ``apache-mariadb-update.service`` and ``apache-mariadb-update.timer`` (weekly,
    ``Persistent=true``) that run
    ``/usr/bin/env python3 <root>/bin/apache-mariadb-installer update --scope <scope>
    --root <root>``.
    The scope is the RESOLVED scope get.py exported as ``CMRU_INSTALLER_SCOPE``
    (``system`` or ``user``), not a property of the instance path: any root --
    the default ``/srv/apache-mariadb-instance`` or any ``--root PATH`` -- can
    be a system-scope install. A system-scope instance's units go to
    ``/etc/systemd/system`` (enabled with ``systemctl`` when it is on PATH);
    a user-scope instance gets its units in
    ``${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user`` and only the two
    ``systemctl --user`` commands printed. When ``CMRU_INSTALLER_SCOPE`` is
    absent or empty (the adapter run by hand, outside get.py), the scope is derived
    from the effective uid: root -> system, any other user -> user; any other
    non-empty value is refused rather than silently falling back. Without
    ``systemctl`` the unit files are still written and the command to run is
    printed; the install never fails because systemd is absent. When the answer
    is false any previously written unit files are removed.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

STACK_DIR = "stack"
LAUNCHER = "apache-mariadb"
INSTALLER_RUNNER = "apache-mariadb-installer"
UNIT_PREFIX = "apache-mariadb-update"
SYSTEMD_SYSTEM_DIR = Path("/etc/systemd/system")
# The resolved install scope get.py exports to the adapter (SPEC S6.8); the adapter
# has no baked install root: --root can name any directory for either scope.
SCOPE_ENV = "CMRU_INSTALLER_SCOPE"
ANSWERS_ENV = "CMRU_INSTALLER_ANSWERS"
AUTO_UPDATE_QUESTION = "auto_update_timer"
TIMER_SCHEDULE = "weekly"
# How the timer's ExecStart resolves Python; the installer is stdlib-only and
# runs under the system PATH, not a particular venv.
PYTHON_RUNNER = "/usr/bin/env python3"


def _release_root(raw: str) -> Path:
    release_root = Path(raw).resolve()
    if (
        release_root.name != "tree"
        or release_root.parent.parent.name != "releases"
        or len(release_root.parents) < 3
    ):
        raise ValueError(f"unexpected CMRU release tree path: {release_root}")
    return release_root


def _ensure_git(stack: Path, project: str = "apache-mariadb") -> None:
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
        f"# apache-mariadb instance launcher, written by installer/adapter.py for {quoted}.\n"
        "# Runs the ACTIVE release's bootstrap.sh from the stable stack folder with\n"
        "# the ciu this installation pins; the next install/update rewrites it, so\n"
        "# edit bootstrap.env (or bootstrap.env.local beside it) instead of this.\n"
        "set -eu\n"
        f'ROOT="{quoted}"\n'
        'STACK="$ROOT/stack"\n'
        'if [ ! -f "$STACK/bootstrap.sh" ]; then\n'
        "    printf 'apache-mariadb: %s is missing; reinstall the instance\\n'"
        ' "$STACK/bootstrap.sh" >&2\n'
        "    exit 1\n"
        "fi\n"
        '# `stack/` first on PATH: `ciu` is the installer\'s stub for the wheel this\n'
        "# installation pins, and bootstrap.env's APACHE_MARIADB_CIU default resolves to it.\n"
        'PATH="$STACK:$PATH"\n'
        "export PATH\n"
        '# The stack\'s hooks run under the bundled interpreter, not the host\'s:\n'
        '# bootstrap.env only fills an unset name, so this wins over its default.\n'
        'APACHE_MARIADB_PYTHON="$ROOT/current/venv/bin/python"\n'
        "export APACHE_MARIADB_PYTHON\n"
        'exec bash "$STACK/bootstrap.sh" "$@"\n'
    ).encode("utf-8")


def write_launcher(instance_root: Path) -> None:
    """Atomically write <root>/bin/apache-mariadb, idempotently (install and update)."""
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


# ─── Optional auto-update timer (opt-in installer question) ──────────────────

def _answers_path(instance_root: Path) -> Path:
    """The answers file get.py exports, else the stored copy under the root."""
    raw = os.environ.get(ANSWERS_ENV, "").strip()
    return Path(raw) if raw else instance_root / "shared" / "answers.toml"


def auto_update_enabled(instance_root: Path) -> bool:
    """The ``auto_update_timer`` answer: true only when stored as boolean true."""
    path = _answers_path(instance_root)
    if not path.is_file():
        return False
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return values.get(AUTO_UPDATE_QUESTION) is True


def install_scope(instance_root: Path) -> str:
    """The resolved install scope: the ``CMRU_INSTALLER_SCOPE`` value get.py exports
    (``system`` or ``user``), else the effective-uid derivation (root -> system,
    any other user -> user). An unset/empty value derives; any other non-empty value
    is refused (defaults and fallbacks are hazards). ``instance_root`` is unused: the
    path does not decide the scope -- a ``--root`` install can be either."""
    value = os.environ.get(SCOPE_ENV, "").strip()
    if not value:
        return "system" if os.geteuid() == 0 else "user"
    if value in ("system", "user"):
        return value
    raise ValueError(
        f"{SCOPE_ENV}={value!r} is invalid; expected 'system' or 'user' "
        "(an unset or empty value derives the scope from the effective uid)."
    )


def _systemd_dir(scope: str) -> Path:
    """Where the unit files belong: the system dir or the per-user config dir."""
    if scope == "system":
        return SYSTEMD_SYSTEM_DIR
    base = os.environ.get("XDG_CONFIG_HOME", "").strip() or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def _systemd_paths(instance_root: Path) -> tuple[str, Path, Path, Path]:
    """(scope, directory, service path, timer path) for this instance's units."""
    scope = install_scope(instance_root)
    directory = _systemd_dir(scope)
    return (
        scope,
        directory,
        directory / f"{UNIT_PREFIX}.service",
        directory / f"{UNIT_PREFIX}.timer",
    )


def _quote(value: str) -> str:
    """Quote one ExecStart argument with systemd's own quoting rule.

    systemd expands ``%`` specifiers and ``$`` environment variables even inside
    double quotes, so both are doubled; ``\\`` and ``"`` follow the C-style quote
    rule."""
    escaped = (
        value.replace("\\", "\\\\").replace('"', '\\"')
        .replace("%", "%%").replace("$", "$$")
    )
    return '"' + escaped + '"'


def _describe(value: Path) -> str:
    """Escape one Description= value: systemd expands ``%`` specifiers there too,
    while ``$`` is not expanded in a description."""
    return str(value).replace("%", "%%")


def _exec_start(instance_root: Path, scope: str) -> str:
    runner = instance_root / "bin" / INSTALLER_RUNNER
    if any(char in str(runner) for char in "\n\r"):
        raise ValueError(f"install root {instance_root!r} contains a control character")
    # The unit files are systemd's; a space in the path would split ExecStart
    # arguments, so both the runner and the instance root are quoted. --root names
    # THIS instance: without it get.py's update targets the scope's default root.
    return (
        f"{PYTHON_RUNNER} {_quote(str(runner))} update --scope {scope} "
        f"--root {_quote(str(instance_root))}"
    )


def _service_unit(instance_root: Path, scope: str) -> bytes:
    text = (
        "[Unit]\n"
        f"Description=apache-mariadb bundle auto-update ({_describe(instance_root)})\n"
        "Wants=network-online.target\n"
        "After=network-online.target docker.service\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={_exec_start(instance_root, scope)}\n"
        "TimeoutStartSec=30min\n"
    )
    return text.encode("utf-8")


def _timer_unit(instance_root: Path) -> bytes:
    text = (
        "[Unit]\n"
        f"Description=Periodic apache-mariadb bundle update ({_describe(instance_root)})\n"
        "\n"
        "[Timer]\n"
        f"OnCalendar={TIMER_SCHEDULE}\n"
        "RandomizedDelaySec=6h\n"
        "Persistent=true\n"
        f"Unit={UNIT_PREFIX}.service\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return text.encode("utf-8")


def _write_atomic(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or (os.path.lexists(path) and not path.is_file()):
        raise FileExistsError(f"{path} must be a regular file")
    tmp = path.parent / f".{path.name}.tmp"
    if os.path.lexists(tmp):
        tmp.unlink()
    tmp.write_bytes(data)
    (os.chmod)(tmp, mode)
    os.replace(tmp, path)


def _systemctl(argv: list[str]) -> bool:
    """Run one systemctl command when it exists; True when it succeeded or is absent.

    A failed control command is reported, never raised: the unit files are on
    disk and the operator can enable them by hand (the caller prints how).
    """
    binary = shutil.which("systemctl")
    if binary is None:
        return False
    result = subprocess.run([binary, *argv], capture_output=True, text=True)
    if result.returncode:
        detail = (result.stdout + result.stderr).strip()
        print(f"[WARN] systemctl {' '.join(argv)} failed: {detail}", file=sys.stderr)
    return result.returncode == 0


def configure_auto_update(
    instance_root: Path,
    *,
    systemctl_fn: Callable[[list[str]], bool] | None = None,
    systemctl_available: bool | None = None,
    out: Callable[[str], None] | None = None,
) -> None:
    """Install or remove the auto-update timer according to the stored answer."""
    emit = out or (lambda line: print(line))
    scope, directory, service, timer = _systemd_paths(instance_root)
    has_systemctl = (
        shutil.which("systemctl") is not None
        if systemctl_available is None
        else systemctl_available
    )
    if auto_update_enabled(instance_root):
        _write_atomic(service, _service_unit(instance_root, scope))
        _write_atomic(timer, _timer_unit(instance_root))
        emit(f"apache-mariadb: auto-update timer written: {timer}")
        if scope == "system":
            if not has_systemctl:
                emit("apache-mariadb: systemctl not found; enable the timer manually:")
                emit(f"  systemctl daemon-reload && systemctl enable --now {UNIT_PREFIX}.timer")
                return
            run = systemctl_fn or _systemctl
            run(["daemon-reload"])
            if run(["enable", "--now", f"{UNIT_PREFIX}.timer"]):
                emit(f"apache-mariadb: auto-update timer enabled ({UNIT_PREFIX}.timer)")
            else:
                emit(
                    f"apache-mariadb: run 'systemctl enable --now {UNIT_PREFIX}.timer' "
                    "to activate it"
                )
        else:
            emit("apache-mariadb: enable the user timer with:")
            emit(
                f"  systemctl --user daemon-reload && "
                f"systemctl --user enable --now {UNIT_PREFIX}.timer"
            )
        return
    # Disabled (or the answer was flipped off): remove unit files this adapter owns.
    removed = False
    for path in (service, timer):
        if os.path.lexists(path):
            path.unlink()
            removed = True
    if removed:
        emit(f"apache-mariadb: auto-update timer removed from {directory}")
        if scope == "system" and has_systemctl:
            (systemctl_fn or _systemctl)(["disable", "--now", f"{UNIT_PREFIX}.timer"])


def bootstrap(instance_root: Path) -> None:
    """First install: the stack folder, its git identity, the launcher, the timer."""
    prepare(instance_root)
    write_launcher(instance_root)
    configure_auto_update(instance_root)


def apply(instance_root: Path) -> None:
    """Update/rollback: keep the folder and identity, rewrite the launcher and timer."""
    prepare(instance_root)
    write_launcher(instance_root)
    configure_auto_update(instance_root)


def check(instance_root: Path) -> None:
    stack = instance_root / STACK_DIR
    required = (
        stack / ".git",
        stack / "ciu",
        stack / ".gitignore",
        stack / "bootstrap.sh",
        stack / "bootstrap.env",
        stack / "hooks",
        stack / "templates",
        stack / "php" / "Dockerfile",
        stack / "web" / "Dockerfile",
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
        print(f"[ERROR] apache-mariadb adapter {args.action}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
