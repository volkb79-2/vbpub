#!/usr/bin/env python3
"""Resolve WHICH controller role this session is, and say what to do next (CTL-168).

WHY THIS EXISTS. Starting a controller used to require knowing the kit: the operator had to
remember `CTX_ROLE`, which state directory a role keeps, whether a `sessions/index.tsv` row exists,
and that a session's own directory wins over the role's. The SessionStart hook then printed those
raw commands (`run scripts/controller/resume-read.sh <role>`, `run ctl-session-dir.sh <role>`) and a
list of thirteen role names, leaving the reader to work out which one applied. The operator's rule
(2026-12-23): "usually an operator would just start a harness of his choice and start typing - the
agctl/controller scripts skill should be used to do anything needed / derived dynamically. the user
should not need to know how to call scripts."

So this verb DERIVES the answer from the estate and reports it in one call:

  * an existing role RESUMES from its files -- a session-directory row in `sessions/index.tsv` wins
    for STATE/HANDOFF/DECISIONS (that is the reader's own rule, `resume-read.sh:499-501`), the role
    directory supplies the plan and the prime;
  * a role with no STATE.md is NEW -- it gets the skeleton, a generic prime from the template, and
    the role record that makes every later compaction resolve to it;
  * no role carrier at all is UNCONFIGURED -- the verb says so and NAMES the candidate roles, and
    the skill around it asks the operator instead of guessing. It never invents a role: CTL-163's
    whole class of defect was a guess ("absent means main") that sent a session to another role's
    files.

IT WRITES NOTHING unless `--apply` is given, because a wrong guess written to disk is the
contamination this ticket exists to end. `--apply` is idempotent: an existing role is never
overwritten, a prime is never replaced, and a role record already naming this role is left alone.

WHAT IT CANNOT ESTABLISH. A harness hook receives only `session_id`; it cannot read the session
NAME. So when neither `--role` nor an environment carrier nor a recorded role exists, this verb
lists candidates and refuses to pick one -- an unknown session name is not a role.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

ROLE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
STATE_ROOT_NAME = ".controller-state"
MAIN_NAMES = {"main", "vbpub-main-controller", "vbpub-main"}
INDEX = "sessions/index.tsv"


class Refusal(ValueError):
    """A refusal that writes nothing."""


def state_root(raw: str | None) -> Path:
    if raw is not None:
        if not raw.strip():
            raise Refusal("--state-dir names no directory (the value is empty)")
        return Path(raw).expanduser().absolute()
    current = Path.cwd().resolve()
    for candidate in (current, *current.parents):
        if (candidate / STATE_ROOT_NAME).is_dir():
            return candidate / STATE_ROOT_NAME
        if candidate.name == STATE_ROOT_NAME:
            return candidate
    raise Refusal("cannot find .controller-state; run inside a checkout or pass --state-dir")


def session_dirs(root: Path) -> dict[str, Path]:
    """role -> registered session directory, from `<root>/sessions/index.tsv`.

    The SAME index `resume-read.sh`'s `session_dir()` reads and the same absolute-or-relative rule
    (AGC-71/T4): two tools naming one role's files must not disagree about which file that is.
    """
    try:
        lines = (root / INDEX).read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    found: dict[str, Path] = {}
    for line in lines:
        role, sep, directory = line.partition("\t")
        if not sep or not role or not directory:
            continue
        found[role] = Path(directory).absolute() if Path(directory).is_absolute() else root / "sessions" / directory
    return found


def recorded_role(root: Path, session: str) -> str:
    """The role recorded for this session id, or "" when none is a plain role name."""
    if not session or not ROLE_NAME_RE.fullmatch(session):
        return ""
    try:
        value = (root / "sessions" / session / "role").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return value if ROLE_NAME_RE.fullmatch(value) else ""


def project_roles(root: Path) -> list[str]:
    """Every role whose directory holds a readable regular STATE.md (symlinks refused).

    The ONE predicate for "a role is present", the same one `resume-read.sh:project_role` and
    `ctx-hooks.derived_project_roles` ask, so the candidate list here cannot disagree with the
    list a hook prints.
    """
    roles = []
    for entry in sorted(root.iterdir() if root.is_dir() else []):
        if entry.name in {"sessions", "handovers", "archive", "briefs", "runs", "logs", "hooks"}:
            continue
        state = entry / "STATE.md"
        if entry.is_dir() and not entry.is_symlink() and state.is_file() and not state.is_symlink() and os.access(state, os.R_OK):
            roles.append(entry.name)
    return roles


def resolve(root: Path, args: argparse.Namespace) -> tuple[str, str]:
    """(role, how it was derived). Carriers in the order a launcher's statement beats a record."""
    for source, value in (("--role", args.role), ("CTX_ROLE env", os.environ.get("CTX_ROLE")), ("PI_CTL_NAME env", os.environ.get("PI_CTL_NAME"))):
        name = (value or "").strip()
        if not name:
            continue
        if name in MAIN_NAMES:
            return "main", source
        if source == "PI_CTL_NAME env" and name.startswith("vbpub-"):
            name = name[len("vbpub-"):]
        if ROLE_NAME_RE.fullmatch(name):
            return name, source
    name = (args.session_name or "").strip()
    if name.startswith("vbpub-"):
        name = name[len("vbpub-"):]
    if name and ROLE_NAME_RE.fullmatch(name):
        return name, "--session-name"
    recorded = recorded_role(root, args.session)
    if recorded:
        return recorded, "recorded session role"
    return "", "none"


def base_geometry(root: Path, role: str, index: dict[str, Path]) -> tuple[Path, Path, str]:
    """(state_base, plan_base, explanation) -- WHICH directory supplies STATE/HANDOFF/DECISIONS.

    `state_base` follows the reader: a registered session directory with a STATE.md owns the role's
    persistence and the role directory is frozen history for those files (`resume-read.sh:499-501`).
    `plan_base` is always the role directory: `plan_slice` asks `ctl plan-path`, which derives
    `<root>/<role>/plan.yaml` for EVERY role including any `main` (AGC-43/CTL-163).
    """
    role_dir = root / role
    registered = index.get(role)
    if registered is not None and (registered / "STATE.md").exists():
        return registered, role_dir, f"session directory {registered.name} (registered in {INDEX})"
    return role_dir, role_dir, f"role directory {role_dir.name} (no session row with a STATE.md)"


def describe(root: Path, role: str, how: str, index: dict[str, Path], session: str) -> list[str]:
    state_base, plan_base, why = base_geometry(root, role, index)
    rows = [f"role: {role} (from {how})"]
    rows.append(f"state base: {state_base}  <- {why}")
    state_file = state_base / "STATE.md"
    rows.append(f"STATE: {'present' if state_file.is_file() else 'MISSING'} at {state_file}")
    for name, label in (("HANDOFF.md", "HANDOFF"), ("DECISIONS.md", "DECISIONS"), ("HANDOVER.md", "successor handover")):
        path = state_base / name
        if path.is_file():
            rows.append(f"{label}: {path.stat().st_size} B at {path}")
    plan = plan_base / "plan.yaml"
    rows.append(f"PLAN: {'present' if plan.is_file() else 'MISSING'} at {plan}")
    prime = root / role / "PRIME.md"
    shared = next(iter(sorted(root.glob(f"PROGRAM-*/PRIME-{role}.md"))), None) if role else None
    if prime.is_file():
        rows.append(f"PRIME: {prime.stat().st_size} B at {prime} (wins over any shared prime)")
    elif shared is not None:
        rows.append(
            f"PRIME: none of this role's own; it would READ the stale shared {shared} -- render one "
            f"with `ctl prime {role} --owns <path>`"
        )
    else:
        rows.append(f"PRIME: none (own or shared) -- render one with `ctl prime {role} --owns <path>`")
    if session:
        rec = root / "sessions" / session / "role"
        current = recorded_role(root, session)
        rows.append(
            f"role record: {rec} -> {'(none)' if not current else current}"
            + ("" if not current else (" (matches)" if current == role else f" (DIFFERS from {role}; --replace-record rewrites it)"))
        )
    return rows


def apply_role(
    root: Path, role: str, session: str, owns: list[str], render_prime: bool, replace_record: bool
) -> list[str]:
    """Create/complete this role's state and record it for this session. Idempotent; never overwrites.

    A record that DIFFERS is refused unless `--replace-record`: it means this session id is already
    known under another role, and overwriting it would silently move a live controller's
    persistence. The refusal names both roles so the operator decides, rather than the tool.
    """
    done = []
    role_dir = root / role
    state_file = role_dir / "STATE.md"
    if state_file.is_file():
        done.append(f"STATE kept: {state_file}")
    else:
        skeleton = state_skeleton(role)
        role_dir.mkdir(parents=True, exist_ok=True)
        state_file.write_text(skeleton, encoding="utf-8", newline="\n")
        done.append(f"STATE created from the skeleton: {state_file}")
    if render_prime:
        done.append(render_prime_for(root, role, owns))
    if session and ROLE_NAME_RE.fullmatch(session):
        record = root / "sessions" / session / "role"
        current = recorded_role(root, session)
        if current == role:
            done.append(f"role record kept: {record}")
        elif current and not replace_record:
            raise Refusal(
                f"this session is already recorded as {current!r} at {record}; refusing to rewrite it "
                f"to {role!r}. If that role is wrong, re-run with --replace-record (it moves this "
                "session's persistence, so state it deliberately)"
            )
        else:
            record.parent.mkdir(parents=True, exist_ok=True)
            temporary = record.with_name(f".role.{os.getpid()}")
            temporary.write_text(role + "\n", encoding="utf-8")
            temporary.replace(record)
            done.append(f"role recorded: {record} -> {role}")
    else:
        done.append("role NOT recorded: no usable session id (pass --session; a record is what makes every later compaction resolve here)")
    return done


def state_skeleton(role: str) -> str:
    try:
        from importlib import resources as res

        return res.files("agctl").joinpath("templates/controller-state.md").read_text(encoding="utf-8").replace("{{PROJECT}}", role)
    except Exception:
        source_package = Path(__file__).resolve().parents[2] / "agctl/src"
        if (source_package / "agctl").is_dir():
            sys.path.insert(0, str(source_package))
            try:
                return res.files("agctl").joinpath("templates/controller-state.md").read_text(encoding="utf-8").replace("{{PROJECT}}", role)
            except Exception:
                pass
    current = Path.cwd()
    for candidate in (current, *current.parents):
        template = candidate / "agctl/src/agctl/templates/controller-state.md"
        if template.is_file():
            return template.read_text(encoding="utf-8").replace("{{PROJECT}}", role)
    raise Refusal("cannot read the packaged controller STATE template from agctl")


def render_prime_for(root: Path, role: str, owns: list[str]) -> str:
    """Delegate to `ctl prime` so ONE verb owns the rendered prime, and a refusal is its own."""
    prime = root / role / "PRIME.md"
    if prime.is_file():
        return f"PRIME kept: {prime} (never replaced implicitly; use `ctl prime {role} --force` deliberately)"
    command = [sys.executable, str(Path(__file__).resolve().parent / "ctl-prime.py"), role, "--state-dir", str(root)]
    for path in owns:
        command += ["--owns", path]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        return f"PRIME NOT rendered: {(result.stderr or result.stdout).strip()}"
    return f"PRIME rendered: {prime}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl session",
        description=(
            "Derive which controller role this session is and report what to do next. Writes nothing "
            "without --apply; an existing role is never overwritten."
        ),
    )
    parser.add_argument("--state-dir", help="controller state root (default: discover .controller-state)")
    parser.add_argument("--role", help="state the role explicitly (beats every other carrier)")
    parser.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""), help="this session's id (default: $CLAUDE_CODE_SESSION_ID)")
    parser.add_argument("--session-name", help="this session's NAME when a hook cannot read it (e.g. vbpub-rustdesk)")
    parser.add_argument("--owns", action="append", default=[], metavar="PATH", help="a path this role owns; repeatable (passed to `ctl prime`)")
    parser.add_argument("--apply", action="store_true", help="create the role's STATE, render its prime and record the role for this session")
    parser.add_argument("--no-prime", action="store_true", help="with --apply, do not render a PRIME.md")
    parser.add_argument(
        "--replace-record",
        action="store_true",
        help="with --apply, rewrite a role record that DIFFERS from the resolved role (refused otherwise)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    args = parser.parse_args(argv)

    try:
        root = state_root(args.state_dir)
        index = session_dirs(root)
        role, how = resolve(root, args)
        if args.role and not ROLE_NAME_RE.fullmatch(args.role):
            raise Refusal(f"--role {args.role!r} is not a plain role name")
        if not role:
            candidates = project_roles(root)
            report = {
                "status": "unconfigured",
                "state_root": str(root),
                "session": args.session,
                "candidates": candidates,
                "next": "the skill asks the operator which role this session is; do not guess",
            }
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(f"UNCONFIGURED: no role carrier for this session ({args.session or 'no session id'}).")
                print("Candidates on disk: " + (", ".join(candidates) or "none"))
                print("Ask the operator which role this session is. A role is never guessed: a wrong one")
                print("writes another controller's files (CTL-163).")
                print(f"Then: `ctl session --role <name> --session {args.session or '<id>'} --apply`")
            return 0
        state_base, _plan, _why = base_geometry(root, role, index)
        registered_ok = index.get(role) is not None and (index[role] / "STATE.md").exists()
        status = "existing" if (root / role / "STATE.md").is_file() or registered_ok else "new"
        applied: list[str] = []
        # APPLY FIRST, THEN DESCRIBE: the report is what the caller acts on, so it must state the
        # estate AS IT IS NOW. Describing before applying printed "PRIME: none -- render one" and
        # then rendered one in the same breath, so the operator could not tell whether it existed.
        if args.apply:
            applied = apply_role(root, role, args.session, args.owns, not args.no_prime, args.replace_record)
        rows = describe(root, role, how, index, args.session)
        if args.json:
            print(json.dumps({"status": status, "role": role, "derived_from": how, "state_base": str(state_base), "report": rows, "applied": applied}, indent=2))
        else:
            for line in rows:
                print(line)
            for line in applied:
                print(line)
            print(f"next: `scripts/controller/resume-read.sh {role}` prints every slice you need (ONE call).")
            if status == "new":
                print("This role is NEW: fill in its STATE.md (what it is for, scope, first boundary) before work.")
            if not args.apply:
                print("Nothing was written. Re-run with --apply to create the role, render its prime and record it.")
        return 0
    except Refusal as error:
        print(f"ctl session: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
