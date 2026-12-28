#!/usr/bin/env python3
"""Resolve WHICH controller role this session is, and say what to do next (CTL-168).

WHY THIS EXISTS. Starting a controller used to require knowing the kit: `CTX_ROLE`, which state
directory a role keeps, whether a `sessions/index.tsv` row exists, and that a session's own
directory wins over the role's. The operator's rule (2026-12-23): "usually an operator would just
start a harness of his choice and start typing - the agctl/controller scripts skill should be used
to do anything needed / derived dynamically. the user should not need to know how to call scripts,
all in the skill."

So this verb DERIVES the answer from the estate and reports it in one call:
  * an existing role RESUMES from its files;
  * a role with no state is NEW -- it gets the skeleton, a generic prime, and the role record;
  * no role carrier at all is UNCONFIGURED -- the verb names the candidates and the skill asks the
    operator. It NEVER guesses: CTL-163's whole defect class was a guess that sent a session to
    another role's files.

THE GEOMETRY IS NOT RE-DERIVED HERE (CTL-170). An earlier version of this file restated the
reader's rules in its own words and got THREE of them wrong -- measured by a reviewer on
2026-12-23: `main`'s prime path (`PRIME-main-controller.md`, not `PRIME-main.md`), `main`'s handover
(a registered session dir's HANDOFF wins even with NO STATE.md), and `CTL_SESSION_DIR` (which
`pi-ctl-launch.sh` exports and `resume-read.sh` honours before the index). A second implementation
of a rule drifts from the first -- that is CTL-164's lesson. So the write base comes from
`ctl-compact.py:compact_write_base` (THE ONE RULE), the plan path from `ctx-hooks.py:plan-path`, and
only the PRIME/successor slices -- which `ctl-compact` does not model -- are mirrored here, stated
against `resume-read.sh` line by line.

IT WRITES NOTHING unless `--apply`. `--apply` validates EVERYTHING first and only then writes, so a
refusal leaves the tree exactly as it was (a refusal that half-created a role directory was
measured on the earlier version). `--apply` is idempotent: an existing STATE, prime or matching
record is kept, never overwritten.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROLE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
STATE_ROOT_NAME = ".controller-state"
# `ctx-hooks.py:PLAN_MAIN_NAMES` -- the spellings that mean the main role. `vbpub-main` is NOT one
# of them (it is an ordinary role name there), so it is not one here either: two tools must not
# disagree about which directory a role's files are in.
MAIN_NAMES = ("main", os.environ.get("CTX_MAIN_CONTROLLER") or "vbpub-main-controller")
MAIN_PRIME = "PRIME-main-controller.md"
# Directories under the state root that are the ESTATE's, not a role's. `project_roles` skips them
# when listing candidates, so `--apply` must refuse them: writing a role into `sessions/` would
# create a role its own candidate list refuses to show.
RESERVED = {"sessions", "handovers", "archive", "briefs", "runs", "logs", "hooks", "successor-runs"}
SCRIPT_DIR = Path(__file__).resolve().parent


class Refusal(ValueError):
    """A refusal that writes nothing (every check runs before the first write)."""


def shared_module():
    """`ctl-compact.py` loaded by path under its own shared name, so ONE rule decides the base."""
    path = SCRIPT_DIR / "ctl-compact.py"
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


def state_root(raw: str | None, base: Path) -> Path:
    if raw is not None:
        if not raw.strip():
            raise Refusal("--state-dir names no directory (the value is empty)")
        return Path(raw).expanduser().absolute()
    for candidate in (state_root_of(base), *state_root_of(base).parents):
        if candidate.name == STATE_ROOT_NAME:
            return candidate
    raise Refusal("cannot find .controller-state; run inside a checkout or pass --state-dir")


def state_root_of(path: Path) -> Path:
    for candidate in (path, *path.parents):
        if (candidate / STATE_ROOT_NAME).is_dir():
            return (candidate / STATE_ROOT_NAME).resolve()
    return path


def plan_path(root: Path, role: str) -> Path:
    """THE plan path, asked of `ctx-hooks.py plan-path` so it cannot disagree with the reader."""
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "hooks/ctx-hooks.py"), "plan-path", role, "--state-dir", str(root)],
            check=False, capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return root / role / "plan.yaml"
    out = result.stdout.strip()
    return Path(out) if result.returncode == 0 and out else root / role / "plan.yaml"


def recorded_role(root: Path, session: str) -> str:
    if not session or not ROLE_NAME_RE.fullmatch(session):
        return ""
    # Readers read `topic` first, then the legacy `role` marker.
    for name in ("topic", "role"):
        try:
            value = (root / "sessions" / session / name).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if value and ROLE_NAME_RE.fullmatch(value):
            return value
    return ""


def project_roles(root: Path) -> list[str]:
    """Every role whose own directory holds a readable regular STATE.md (symlinks refused).

    Mirrors `resume-read.sh:project_role`. `ctx-hooks.derived_project_roles` also skips the reserved
    directories; the exclusion set is shared with `--apply`'s guard below so the two agree.
    """
    roles = []
    if not root.is_dir():
        return roles
    for entry in sorted(root.iterdir()):
        state = entry / "STATE.md"
        if (
            entry.name not in RESERVED
            and not entry.name.startswith("PROGRAM-")
            and entry.is_dir()
            and not entry.is_symlink()
            and state.is_file()
            and not state.is_symlink()
            and os.access(state, os.R_OK)
        ):
            roles.append(entry.name)
    return roles


def normalise(name: str, source: str) -> str:
    """The role a carrier NAMES, or "" -- the same mapping `ctx-hooks.resolve_plan_role` applies."""
    name = (name or "").strip()
    if not name:
        return ""
    if name in MAIN_NAMES:
        return "main"
    if source == "PI_CTL_NAME env" and name.startswith("vbpub-"):
        name = name[len("vbpub-"):]
    return name if ROLE_NAME_RE.fullmatch(name) else ""


def resolve(root: Path, args: argparse.Namespace) -> tuple[str, str]:
    for source, value in (
        ("--topic", args.role),
        ("CTX_TOPIC env", os.environ.get("CTX_TOPIC")),
        ("CTX_ROLE env", os.environ.get("CTX_ROLE")),
        ("PI_CTL_NAME env", os.environ.get("PI_CTL_NAME")),
        ("--session-name", args.session_name),
    ):
        role = normalise(value or "", source)
        if role:
            return role, source
    recorded = recorded_role(root, args.session)
    if recorded:
        return normalise(recorded, "recorded session role"), "recorded session role"
    return "", "none"


def handoff_base_for(root: Path, role: str, base: Path) -> Path:
    """The directory whose HANDOFF.md `resume-read.sh:handoff_base` will print (CTL-212).

    THE STATE BASE AND THE HANDOVER BASE ARE DIFFERENT PREDICATES (CTL-205 split them): `state_base`
    (`ctl-compact.role_base`) is STATE.md-gated -- a session dir owns it only when it holds a STATE.md --
    while the reader's `handoff_base` (`resume-read.sh:208`) is HANDOFF.md-gated and falls back to
    `<root>/<role>`. This report used to set `handoff_base = base` for every role and re-derive it ONLY
    for `main`, so for any role whose registered row holds a HANDOFF but not a STATE (main's OWN live
    shape: `sessions/01a264ab STATE=N HANDOFF=Y`), `ctl session` said the handover was absent while the
    reader printed it -- and the onboarding skill tells the model to trust `ctl session` for that
    (`controller-onboarding/SKILL.md` "the reader decides ... ctl session prints that decision").
    ONE RULE FOR EVERY ROLE, `main` INCLUDED (CTL-163/CTL-188), mirroring the reader's precedence:
    an explicit `RESUME_HANDOFF_DIR` that holds a HANDOFF.md, else the role's first registered index row
    that holds one, else `<root>/<role>` (or `base`'s own dir when `base` is already that role dir and
    holds the file).

    SUPERSEDED (CTL-215, goal clause iii): this was the THIRD copy of the reader's `handoff_base` rule.
    `geometry()` now takes `ctl-compact.handoff_base` -- the ONE function the WRITE side also uses, so
    there is a single source, and its override arms (`RESUME_HANDOFF_DIR`, the ownership-gated exports)
    are the reader's own rather than this simplified mirror of just the index-row half. Kept for callers
    that import it by name; anything new should call `shared_module().handoff_base(root, role, honour_exports=True)`.
    """
    explicit = (os.environ.get("RESUME_HANDOFF_DIR") or "").strip()
    if explicit:
        candidate = Path(explicit).expanduser().absolute()
        if (candidate / "HANDOFF.md").is_file():
            return candidate
    try:
        rows = (root / "sessions" / "index.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        rows = []
    for line in rows:
        reg_role, sep, directory = line.partition("\t")
        if not sep or reg_role.strip() != role or not directory.strip():
            continue
        candidate = Path(directory.strip())
        if not candidate.is_absolute():
            candidate = root / "sessions" / directory.strip()
        if (candidate / "HANDOFF.md").is_file():
            return candidate
    # the reader's unconditioned last resort is the role's own directory (resume-read.sh:233)
    return root / role


def geometry(root: Path, role: str, session: str) -> dict[str, object]:
    """What the READER will open for this role, taken from the reader's own rule.

    `state_base` and its source come from `ctl-compact.py:compact_write_base` (THE ONE RULE, CTL-164);
    the HANDOVER base comes from `handoff_base_for` (CTL-212), which mirrors `resume-read.sh:handoff_base`
    rather than reusing the STATE.md-gated `state_base` -- the two are different predicates (CTL-205).
    """
    compact = shared_module()
    base, source = compact.compact_write_base(root, role)
    # CTL_SESSION_DIR IS HONOURED ONLY WHEN IT BELONGS TO THIS ROLE (CTL-206, fourth consumer).
    # This used to honour the export UNCONDITIONALLY (CTL-170), citing `resume-read.sh:159` returning
    # it before the index -- but CTL-205/206 made the reader's `handoff_base` refuse an export that
    # is NOT one of the role's own `sessions/index.tsv` rows, because `pi-ctl-launch.sh:340` exports
    # a fresh, UNREGISTERED `.controller-state/sessions/<id>` on every pi pane. So an unconditional
    # honour here made the REPORT name a foreign/stale export as the base while the READER opened the
    # role's own file -- the exact CTL-206 leak, in the one consumer the CTL-206 commit missed
    # (measured 2026-12-25: a fixture with an unregistered `sessions/ext-1234` export made the reader
    # open `sessions/reg-5678/HANDOFF.md` #3 while `ctl-session --json` reported
    # `state_base=.../sessions/ext-1234`). The ownership predicate is the SAME one rule the reader
    # applies: an index row for this role resolving to this directory.
    override = (os.environ.get("CTL_SESSION_DIR") or "").strip()
    if override:
        candidate = Path(override).expanduser().absolute()
        registered = compact.session_dirs(root).get(role)
        if registered is not None and candidate.is_dir():
            try:
                owns = registered.resolve() == candidate.resolve()
            except OSError:
                owns = False
            if owns:
                base, source = candidate, "CTL_SESSION_DIR (registered for this role)"
    handoff_base, handoff_base_source = compact.handoff_base(root, role, honour_exports=True)
    plan = plan_path(root, role)
    # ONE PRIME RULE FOR EVERY ROLE, `main` INCLUDED (CTL-188). The reader serves
    # `<root>/<role>/PRIME.md` and falls back to `$state/$PROGRAM/PRIME-<role>.md`; it NEVER serves a
    # session directory's PRIME.md, for main or for any project role. This report used to resolve
    # main through `base` (a session dir when one held a STATE.md) while the reader resolved it on
    # PRIME.md existING -- so the two named different files, and the report could print the INVERSE of
    # the warning it exists to give. Both sides now test the SAME path with the SAME predicate
    # (`is_file()` here is the reader's `-r` on a regular file), and every role takes the same branch.
    own_prime: list[Path] = [root / role / "PRIME.md"] if (root / role / "PRIME.md").is_file() else []
    own_prime_text = "this role's own PRIME"
    # PROGRAM RETIREMENT (2026-12-24): there is NO shared prime fallback any more, so this report no
    # longer looks for one. It used to locate it by the CONFIGURED programme directory rather than by
    # globbing (sorted(glob) picks the alphabetically-first dir, not the one the reader uses), which
    # is how the report once named a path the reader never opens. The reader now serves the role's
    # OWN `PRIME.md` and nothing else, so naming a retired directory here could only mislead a
    # successor into thinking a rules file exists where none is consulted. Emitted empty on purpose:
    # the KEY stays so any caller reading it keeps a stable shape.
    shared_prime: list[Path] = []
    successor = base / "HANDOVER.md"
    if not successor.exists():
        successor = root / "handovers" / f"vbpub-{role}-successor.md"
    return {
        "state_base": base, "state_base_source": source, "handoff_base": handoff_base,
        "plan": plan, "own_prime": own_prime, "shared_prime": shared_prime,
        "own_prime_text": own_prime_text, "successor": successor,
        "state_present": (base / "STATE.md").is_file(),
        "handoff_present": (handoff_base / "HANDOFF.md").is_file(),
        "decisions_present": (base / "DECISIONS.md").is_file(),
    }


def describe(root: Path, role: str, how: str, geo: dict[str, object], session: str) -> list[str]:
    base = geo["state_base"]
    rows = [f"role: {role} (from {how})"]
    rows.append(f"state base: {base}  <- {geo['state_base_source']}"
                + ("" if geo["handoff_base"] == base else f"; handover from {geo['handoff_base']} (the READER's HANDOFF rule)"))
    rows.append(f"STATE: {'present' if geo['state_present'] else 'MISSING'} at {base}/STATE.md")
    if geo["decisions_present"]:
        rows.append(f"DECISIONS: {(base / 'DECISIONS.md').stat().st_size} B at {base}/DECISIONS.md")
    if geo["handoff_present"]:
        rows.append(f"HANDOFF: {(geo['handoff_base'] / 'HANDOFF.md').stat().st_size} B at {geo['handoff_base']}/HANDOFF.md")
    rows.append(f"PLAN: {'present' if geo['plan'].is_file() else 'MISSING'} at {geo['plan']}")
    own, shared = geo["own_prime"], geo["shared_prime"]
    if own:
        rows.append(f"PRIME: {(own[0]).stat().st_size} B at {own[0]} ({geo['own_prime_text']})")
    elif shared:
        rows.append(f"PRIME: none of this role's own; it READS the stale shared {shared[0]} -- "
                    f"render one with `ctl prime {role} --owns <path>`")
    else:
        rows.append(f"PRIME: NONE (own or shared) -- render one with `ctl prime {role} --owns <path>`")
    if geo["successor"].exists():
        rows.append(f"successor handover: {geo['successor']}")
    if session:
        current = recorded_role(root, session)
        rec = root / "sessions" / session / "topic"
        if not rec.exists():
            rec = root / "sessions" / session / "role"
        rows.append(f"topic record: {rec} -> {current or '(none)'}"
                    + (" (matches)" if current == role else (f" (DIFFERS from {role}; --replace-record rewrites it)" if current else "")))
    return rows


def validate(root: Path, role: str, session: str, replace: bool) -> None:
    """EVERY refusal, before ANY write. A half-created role dir is worse than a refused one."""
    if not ROLE_NAME_RE.fullmatch(role):
        raise Refusal(f"role {role!r} is not a plain role name")
    if role in RESERVED or role.startswith("PROGRAM-"):
        raise Refusal(
            f"{role!r} is an ESTATE directory under the state root, not a controller role; "
            "writing a role there would create one the candidate list refuses to show"
        )
    if session:
        current = recorded_role(root, session)
        if current and current != role and not replace:
            raise Refusal(
                f"this session is already recorded as {current!r} at {root / 'sessions' / session / 'topic'} (or the legacy role marker); "
                f"refusing to rewrite it to {role!r}. If that role is wrong, re-run with "
                "--replace-record (it moves this session's persistence, so state it deliberately)"
            )
    # The prime must be RENDERABLE before we write anything, or a render refusal would leave a
    # STATE.md with no prime and no way to know.
    if not (root / role / "PRIME.md").exists():
        result = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "ctl-prime.py"), role, "--state-dir", str(root), "--dry-run"],
            check=False, capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise Refusal(f"the generic prime cannot be rendered for {role!r}: {(result.stderr or result.stdout).strip()}")


def apply_role(root: Path, role: str, session: str, owns: list[str]) -> list[str]:
    done = []
    state_file = root / role / "STATE.md"
    if state_file.is_file():
        done.append(f"STATE kept: {state_file}")
    else:
        (root / role).mkdir(parents=True, exist_ok=True)
        temporary = state_file.with_name(f".STATE.{os.getpid()}")
        temporary.write_text(state_skeleton(role), encoding="utf-8", newline="\n")
        temporary.replace(state_file)
        done.append(f"STATE created from the skeleton: {state_file}")
    prime = root / role / "PRIME.md"
    if prime.is_file():
        done.append(f"PRIME kept: {prime} (never replaced implicitly; use `ctl prime {role} --force`)")
    else:
        command = [sys.executable, str(SCRIPT_DIR / "ctl-prime.py"), role, "--state-dir", str(root)]
        for path in owns:
            command += ["--owns", path]
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        done.append(f"PRIME rendered: {prime}" if result.returncode == 0
                    else f"PRIME NOT rendered: {(result.stderr or result.stdout).strip()}")
    if session:
        record = root / "sessions" / session / "topic"
        record.parent.mkdir(parents=True, exist_ok=True)
        temporary = record.with_name(f".topic.{os.getpid()}")
        temporary.write_text(role + "\n", encoding="utf-8")
        temporary.replace(record)
        done.append(f"role recorded: {record} -> {role}")
        # CTL-227: the session owns the role's files only when `sessions/index.tsv` REGISTERS it
        # (ownership by registration, CTL-206). Without the row a fresh `--apply` left the session
        # dir with a `role` marker and no row, so `ctl compact` wrote the ROLE dir instead. The
        # canonical writer holds the ordering rule (one row per role, newest wins, seeding).
        if ROLE_NAME_RE.fullmatch(session):
            registered = shared_module().register_session(root, role, root / "sessions" / session)
            if registered.get("ok"):
                done.append(f"session registered: {role}\\t{registered['dir']} in {root / 'sessions' / 'index.tsv'}"
                            + (f" (seeded {', '.join(registered['seeded'])})" if registered.get("seeded") else ""))
            else:
                done.append(f"session NOT registered (fail-open): {registered.get('reason')}")
    else:
        done.append("role NOT recorded: no usable session id (a record is what makes every later "
                    "compaction resolve here)")
    return done


def state_skeleton(role: str) -> str:
    for package_root in (SCRIPT_DIR.parents[1] / "agctl/src",):
        template = package_root / "agctl/templates/controller-state.md"
        if template.is_file():
            text = template.read_text(encoding="utf-8")
            if "{{PROJECT}}" not in text:
                raise Refusal(f"the STATE template has no {{{{PROJECT}}}} marker: {template}")
            return text.replace("{{PROJECT}}", role)
    try:
        from importlib import resources

        text = resources.files("agctl").joinpath("templates/controller-state.md").read_text(encoding="utf-8")
        return text.replace("{{PROJECT}}", role)
    except Exception as error:  # noqa: BLE001 - any read failure is the same refusal
        raise Refusal(f"cannot read the packaged controller STATE template: {error}") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ctl session",
        description=("Derive which controller topic this session is and report what to do next. Writes "
                     "nothing without --apply; an existing topic is never overwritten."))
    parser.add_argument("--state-dir", help="controller state root (default: discover .controller-state)")
    parser.add_argument("--topic", "--role", dest="role", help="state the topic explicitly (beats every other carrier)")
    parser.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                        help="this session's id (default: $CLAUDE_CODE_SESSION_ID)")
    parser.add_argument("--session-name", help="this session's NAME when a hook cannot read it (e.g. vbpub-rustdesk)")
    parser.add_argument("--owns", action="append", default=[], metavar="PATH",
                        help="a path this role owns; repeatable (passed to `ctl prime`)")
    parser.add_argument("--apply", action="store_true",
                        help="create the role's STATE, render its prime and record the role for this session")
    parser.add_argument("--no-prime", action="store_true", help="with --apply, do not render a PRIME.md")
    parser.add_argument("--replace-record", action="store_true",
                        help="with --apply, rewrite a role record that DIFFERS from the resolved role")
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    args = parser.parse_args(argv)

    try:
        root = state_root(args.state_dir, Path.cwd().resolve())
        role, how = resolve(root, args)
        if not role:
            candidates = project_roles(root)
            if args.json:
                print(json.dumps({"status": "unconfigured", "state_root": str(root), "session": args.session,
                                  "candidates": candidates, "next": "ask the operator which role this is"}, indent=2))
            else:
                print(f"UNCONFIGURED: no role carrier for this session ({args.session or 'no session id'}).")
                print("Candidates on disk: " + (", ".join(candidates) or "none"))
                print("ASK the operator which role this session is. A role is never guessed: a wrong one")
                print("writes another controller's files (CTL-163).")
                print(f"Then: `ctl session --role <name> --session {args.session or '<id>'} --apply`")
            return 0
        geo = geometry(root, role, args.session)
        status = "existing" if (geo["state_present"] or geo["handoff_present"]) else "new"
        applied: list[str] = []
        if args.apply:
            validate(root, role, args.session, args.replace_record)
            applied = apply_role(root, role, args.session, args.owns) if not args.no_prime else apply_role(
                root, role, args.session, [])
            geo = geometry(root, role, args.session)
        rows = describe(root, role, how, geo, args.session)
        if args.json:
            print(json.dumps({"status": status, "role": role, "derived_from": how,
                              "state_base": str(geo["state_base"]), "plan": str(geo["plan"]),
                              "report": rows, "applied": applied}, indent=2))
            return 0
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
