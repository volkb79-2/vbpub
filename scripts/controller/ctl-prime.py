#!/usr/bin/env python3
"""Render a role's GENERIC prime from the packaged template (CTL-167).

WHY THIS EXISTS. Before this verb, a role's prime was whatever someone had written years earlier.
Seven live roles (`assay`, `core`, `edge`, `hostobs`, `platform`, `rollback`, and `cmru` before its
local file) read their PRIME from the dead main-era `PROGRAM-2026-11-24/PRIME-<role>.md`, and those
files named a "main controller" that has not existed since 2026-11-24, plus plan files
(`PLAN-<role>.md`) and an `operator-decisions.md` that the reader no longer opens. A successor
starting from one of those begins misdirected by text nobody re-read (CTL-163's class).

The operator's rule (2026-12-23): a prime should be GENERIC -- "we just add the part which project
and folders this controller acts on". So the template carries the invariants that are true of every
role (authority, the persistence contract, how work is done), and the role supplies only its paths.
An OLD prime is never carried forward: starting a successor from stale prose is the defect, not the
starting point.

WHAT IT DOES NOT DO. It never overwrites an existing `PRIME.md` (a role that has customised its
prime keeps it; use `--force` to replace deliberately), and it never invents project paths it was
not given: `--owns` and `--out-of-scope` are the caller's statements, and the rendered file SAYS
which sections are still placeholders rather than shipping a plausible-looking guess.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from importlib import resources
from pathlib import Path
from typing import Any

PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
TEMPLATE = "templates/controller-prime.md"
PLACEHOLDER_NOTE = "<!-- FILL THIS IN PER ROLE."


class Refusal(ValueError):
    """A refused render that writes nothing."""


def state_root(raw: str | None, repository: Path) -> Path:
    if raw is not None:
        if not raw.strip():
            raise Refusal("--state-dir names no directory (the value is empty)")
        return Path(raw).expanduser().absolute()
    return repository / ".controller-state"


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
    raise Refusal("cannot find the repository root; run ctl prime inside a checkout or pass --repo-root")


def template_text() -> str:
    try:
        return (
            resources.files("agctl").joinpath(TEMPLATE).read_text(encoding="utf-8")
        )
    except ModuleNotFoundError:
        # The same source-package fallback ctl-new.py uses: the packaged templates live in agctl,
        # and a checkout invocation may not have it installed as a distribution.
        source_package = Path(__file__).resolve().parents[2] / "agctl/src"
        if (source_package / "agctl").is_dir():
            sys.path.insert(0, str(source_package))
            return (
                resources.files("agctl").joinpath(TEMPLATE).read_text(encoding="utf-8")
            )
        raise Refusal(f"cannot read the packaged prime template ({TEMPLATE}): agctl is not importable")
    except OSError as error:
        raise Refusal(f"cannot read the packaged prime template ({TEMPLATE}): {error}") from None


def _load_compact_authority() -> Any:
    """Load `ctl-compact.py` by path for its ONE rule on where persistence is written (CTL-164).

    Registered before execution for the same reason `ctl-state-prune.py` does it: the module
    publishes itself under `SHARED_MODULE_NAME` while it imports, and a by-path load that leaves
    the registry empty raises there.
    """
    name = "ctl_prime_compact_authority"
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "ctl-compact.py")
    if spec is None or spec.loader is None:
        raise SystemExit("ctl prime: cannot load ctl-compact.py (the persistence-base authority)")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def persistence_base(root: Path, project: str) -> str:
    """Where the READER serves this role's STATE/HANDOFF/DECISIONS, asked of the ONE authority.

    A registered session dir (`sessions/index.tsv`) owns those files and the role directory is
    frozen history -- so a prime that hard-codes `.controller-state/<role>/` for STATE tells a
    successor to open a file the reader never serves. That is CTL-170's lesson (ask the reader,
    never restate its rule) arriving through the template, reported by the `hostobs` migration
    agent against a role whose session dir holds all three files.
    """
    compact = _load_compact_authority()
    base, _source = compact.compact_write_base(root, project)
    try:
        shown = base.relative_to(Path.cwd())
    except ValueError:
        shown = base
    return str(shown)


def render(project: str, owns: list[str], out_of_scope: list[str], persist_base: str) -> str:
    text = template_text()
    if "{{PROJECT}}" not in text:
        raise Refusal("the packaged prime template has no {{PROJECT}} marker")
    # STRUCTURAL EDITS FIRST, ON THE RAW TEMPLATE, THEN the project substitution. Doing it the
    # other way was MEASURED to fail: `{{PROJECT}}` is replaced inside the marker line too, so a
    # later search for it finds nothing and the replacement silently does not happen. That is the
    # "a substitution naming the wrong string ships a plausible file" defect -- so the search
    # strings below are the TEMPLATE's, and a miss is a REFUSAL, never a quiet pass.
    # THE WHOLE "Where you act" LIST COMES FROM --owns (CTL-171, corrected after review): the
    # template used to carry BOTH `- \`{{PROJECT}}/\`` and a guessed `- \`docs/design/{{PROJECT}}/\``,
    # and only the first was substituted. Dropping the guess under `if owns:` left the no-`--owns`
    # branch still emitting it -- and `ctl session --apply` with no `--owns` is the REAL fresh-role
    # path, so the verb whose help says "never invents paths" invented one in its default mode.
    # A measured consequence: core/edge/platform/assay/ciu/truenas/wp-aio/harness-audit all had a
    # `docs/design/<role>/` that does not exist. A path a role owns must be MEASURED, so the template
    # now carries ONE marker and everything under it is the caller's statement.
    # EACH STATED LINE CARRIES ITS OWN NEWLINE, and the marker itself names NO newline (CTL-174).
    # The first form searched for `{{OWNED_PATHS}}\n` and substituted a string without one, so it
    # ate the template's newline and fused the caller's last line onto the `.controller-state/...`
    # line: `- \`tls-edge/\`- \`.controller-state/edge/\`` -- one broken path as far as a reader is
    # concerned. Measured on 9 of the 12 primes rendered 2026-12-23. A marker that owns a newline it
    # does not emit is the same class as a marker naming the wrong string.
    stated = "".join(f"- `{path}`\n" for path in owns)
    marker = "{{OWNED_PATHS}}"
    before = text
    text = text.replace(marker, stated)
    if text == before:
        raise Refusal(
            "the --owns substitution did not match the template's owned-paths marker; the template "
            "changed under this verb, so refusing rather than shipping an unfilled prime"
        )
    if out_of_scope:
        stated = "; ".join(out_of_scope)
        marker = (
            "Out of scope: `scripts/controller/**` unless this role is the tooling one; "
            "`.controller-state/<any\nother role>/`; any other project's tree."
        )
        before = text
        text = text.replace(marker, f"Out of scope: {stated}.")
        if text == before:
            raise Refusal(
                "the --out-of-scope substitution did not match the template; refusing rather than "
                "shipping an unfilled prime"
            )
    marker = "{{PERSIST_BASE}}"
    before = text
    text = text.replace(marker, persist_base)
    if text == before:
        raise Refusal(
            "the --persist-base substitution did not match the template's persistence-base marker; "
            "refusing rather than shipping a prime that points at the wrong STATE directory"
        )
    if owns:
        text = text.replace(
            "<!-- FILL THIS IN PER ROLE. These are the only paths you may write. -->\n", ""
        )
    text = text.replace("{{PROJECT}}", project)
    if "{{PROJECT}}" in text:
        raise Refusal("the packaged prime template contains an unresolved project marker")
    return text


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl prime",
        description=(
            "Render a role's PRIME.md from the GENERIC template. Never overwrites an existing "
            "prime unless --force, and never invents paths: state them with --owns."
        ),
    )
    parser.add_argument("project", help="plain project role name, not a path")
    parser.add_argument("--state-dir", help="controller state root (default: <repo>/.controller-state)")
    parser.add_argument("--repo-root", help="checkout used to locate the state root (default: current checkout)")
    parser.add_argument(
        "--owns",
        action="append",
        default=[],
        metavar="PATH",
        help="a path this role owns; repeatable. Without any, the template keeps its placeholder note",
    )
    parser.add_argument(
        "--out-of-scope",
        action="append",
        default=[],
        metavar="TEXT",
        help="one out-of-scope statement; repeatable",
    )
    parser.add_argument("--force", action="store_true", help="replace an existing PRIME.md")
    parser.add_argument("--dry-run", action="store_true", help="print the rendered text, write nothing")
    args = parser.parse_args(argv)

    if not PROJECT_RE.fullmatch(args.project) or args.project in {".", ".."}:
        print(
            f"ctl prime: invalid role name {args.project!r}; use letters, digits, dot, underscore "
            "or hyphen, beginning with a letter or digit",
            file=sys.stderr,
        )
        return 2
    try:
        root = state_root(args.state_dir, repo_root(args.repo_root))
        target = root / args.project / "PRIME.md"
        text = render(args.project, args.owns, args.out_of_scope,
                      persistence_base(root, args.project))
        if args.dry_run:
            print(text)
            return 0
        if target.exists() and not args.force:
            raise Refusal(
                f"{target} already exists; this role has a prime. Pass --force to replace it "
                "(do that deliberately: a customised prime is usually better than a generic one)"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    except Refusal as error:
        print(f"ctl prime: {error}", file=sys.stderr)
        return 2

    print(f"written: {target}")
    if PLACEHOLDER_NOTE in text:
        print(
            "NOTE: the 'Where you act' section still carries a placeholder -- pass --owns to state "
            "this role's paths. A prime that names nothing is generic on purpose, not complete."
        )
    print(
        f"next: `scripts/controller/resume-read.sh {args.project}` reads it as the PRIME slice; it "
        "WINS over any shared PROGRAM-*/PRIME file."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
