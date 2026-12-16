#!/usr/bin/env python3
"""Create one controller role state and print its copy-pasteable Claude launch line."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path


PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
CLAUDE_ACCOUNT_PREFIXES = {"anthropic", "opendesign"}


class Refusal(ValueError):
    """A refused creation that leaves no role state behind."""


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
    raise Refusal("cannot find the repository root; run ctl new inside a checkout or pass --repo-root")


def state_root(raw: str | None, repository: Path) -> Path:
    if raw is not None:
        if not raw.strip():
            raise Refusal("--state-dir names no directory (the value is empty)")
        return Path(raw).expanduser().absolute()
    return repository / ".controller-state"


def account_home_script(repository: Path) -> Path:
    path = repository / "scripts/controller/account-home.py"
    if not path.is_file():
        raise Refusal(f"account-home.py is missing from this checkout: {path}")
    return path


def account_labels(script: Path, registry: str | None) -> list[str]:
    command = [sys.executable, str(script), "--list"]
    if registry is not None:
        command.append(str(Path(registry).expanduser()))
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True)
    except OSError as error:
        raise Refusal(f"cannot run {script} --list: {error}") from None
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise Refusal(f"{script} --list failed: {detail}")
    labels: list[str] = []
    for number, line in enumerate(result.stdout.splitlines(), start=1):
        fields = line.split("\t")
        if len(fields) != 3 or not fields[0]:
            raise Refusal(f"{script} --list returned an invalid row at line {number}")
        labels.append(fields[0])
    return labels


def controller_template(project: str) -> str:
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
    rendered = template.replace("{{PROJECT}}", project)
    if "{{PROJECT}}" in rendered:
        raise Refusal("packaged controller STATE template contains an unresolved project marker")
    return rendered


def _already_exists(target: Path) -> Refusal:
    state_file = target / "STATE.md"
    if state_file.exists() or state_file.is_symlink():
        return Refusal(f"controller role already exists: {state_file}")
    return Refusal(
        f"controller role directory already exists without STATE.md: {target}; refusing to reuse it"
    )


def publish_state(root: Path, project: str, content: str) -> Path:
    """Publish the complete STATE.md atomically; STATE.md itself registers the role."""

    target = root / project
    if target.exists() or target.is_symlink():
        raise _already_exists(target)
    root_created = not root.exists()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise Refusal(f"cannot create controller state root {root}: {error}") from None

    temp_path: Path | None = None
    target_created = False
    state_published = False
    try:
        fd, name = tempfile.mkstemp(prefix=".controller-new-", dir=root)
        temp_path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.mkdir(target)
        except FileExistsError:
            raise _already_exists(target) from None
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctl new",
        description=(
            "Create a controller's STATE.md from the packaged skeleton and print the exact "
            "Claude launch command. An account label is required; this registry lists labels "
            "but does not report live login status."
        ),
    )
    parser.add_argument("project", help="plain project role name, not a path")
    parser.add_argument(
        "--account",
        help="registered Claude account label to put in the launch line (no default)",
    )
    parser.add_argument("--state-dir", help="controller state root (default: <repo>/.controller-state)")
    parser.add_argument("--repo-root", help="checkout used for the launch line (default: current checkout)")
    parser.add_argument("--accounts-registry", help="optional model-defaults.json passed to account-home.py")
    return parser


def run(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not PROJECT_RE.fullmatch(args.project) or args.project in {".", ".."}:
        print(
            f"ctl new: invalid project role {args.project!r}; use letters, digits, dot, underscore "
            "or hyphen, beginning with a letter or digit",
            file=sys.stderr,
        )
        return 2
    if args.project == "main":
        print(
            "ctl new: 'main' is reserved for the distinguished coordinator function; "
            "it is not a project role and resume-read.sh main selects its own special slices",
            file=sys.stderr,
        )
        return 2
    try:
        repository = repo_root(args.repo_root)
        root = state_root(args.state_dir, repository)
        account_script = account_home_script(repository)
        labels = account_labels(account_script, args.accounts_registry)
        claude_labels = [
            label for label in labels if label.partition(":")[0] in CLAUDE_ACCOUNT_PREFIXES
        ]
        if not args.account:
            available = ", ".join(claude_labels) or "none listed"
            raise Refusal(
                "--account is required; account-home.py lists registered labels, not live login "
                f"status. Claude-compatible registered labels: {available}. Choose an account "
                "you have authenticated before running the launch line."
            )
        if args.account not in labels:
            raise Refusal(
                f"account {args.account!r} is not listed by account-home.py; "
                f"known labels: {', '.join(labels) or 'none'}"
            )
        if args.account not in claude_labels:
            raise Refusal(
                f"account {args.account!r} is not a Claude launch label; "
                f"Claude-compatible labels: {', '.join(claude_labels) or 'none'}"
            )
        content = controller_template(args.project)
        state_file = publish_state(root, args.project, content)
        launch_argv = [
            "ctl",
            "-H",
            "claude",
            "start",
            "--new",
            "--name",
            f"vbpub-{args.project}",
            "--account",
            args.account,
            "--cwd",
            str(repository),
        ]
        state_value = shlex.quote(str(root))
        launch = (
            f"RESUME_READ_STATE={state_value} CTX_STATE_DIR={state_value} "
            + shlex.join(launch_argv)
        )
    except Refusal as error:
        print(f"ctl new: {error}", file=sys.stderr)
        return 2

    print(f"created: {state_file}")
    print(
        "PRIME: if PROGRAM-*/PRIME-" + args.project + ".md is absent, resume-read.sh reads "
        f"{root}/{args.project}/PRIME.md when present; you can add that file later."
    )
    print(f"registered account labels (from account-home.py): {', '.join(labels) or 'none'}")
    print(
        "live login state is unknown: account-home.py reports registry labels and homes only; "
        "the separate agctl accounts view reports local credential readiness, not a live login. "
        "Authenticate the selected label before launch."
    )
    print(launch)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
