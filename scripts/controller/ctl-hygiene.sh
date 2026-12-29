#!/usr/bin/env bash
# Hygiene notifier for the controller's memory index, handoff files and backlogs (P-plat-22b part C;
# spec: docs/design/agctl/CONTEXT-ECONOMY.md section 5). Report-only.
#
# usage: ctl-hygiene.sh            (no arguments; run by ctl-doctor.sh, or by hand)
# Output: one line per finding, `HYGIENE <rule> <path>: <value> (threshold <t>)`, nothing when all is well.
# Always exits 0. It never moves, edits or creates a file; it reads files and runs one read-only `git ls-files`.
# "Today" is the UTC date. Rules (spec: CONTEXT-ECONOMY.md section 5, plus review item R2-4 and AGC-71):
#   M1 MEMORY.md size       > 12288 B or > 70 lines (WARN); > 150 lines (ALERT; only the first 200 lines are loaded)
#   M2 stale marker         a line with IN PROGRESS / CURRENT / TEMPORARY whose first date is > 3 days old, or undated
#   M3 dead link            a ](<name>.md) target that is missing from the memory directory
#   P1 plan read share      a role's plan.yaml is larger than the EFFECTIVE cap its successor read applies
#   P2 state read share     the same for STATE.md (a topic's file; main's read prints no STATE slice)
#   P3 block read share     the same for the NEWEST `## RESUME HERE #N` block, never the whole handoff file
#   H1 handoff blocks       more than 2 `## RESUME HERE #N` / `## UPDATE ` blocks in a handoff/state file
#   H2 handoff size         such a file larger than 24576 B (manual-maintenance size, NOT a read cap)
#   S1 stale successor      handovers/vbpub-<role>-successor.md > 24 h older than the role STATE.md the reader prints;
#                           any other file there
#   B1 closed backlog       closed entries are > 30% of a tracked backlog's bytes (or the file's entries cannot be parsed)
#   D1 decision over-share  the live DECISIONS.md past the cap its successor read applies (EFFECTIVE, scaled for a
#                           role; the DECLARED value for main, whose read prints operator-decisions.md instead)
#   D2/D3                   a still-binding entry gone stale / a decision section buried in STATE
# The P rules and D1 speak the READER's vocabulary: BYTES, the EFFECTIVE cap (scaled from
# RESUME_READ_TOTAL by `ctl-compact.py`, the ONE authority), and the share a successor RECEIVES.
# A file INSIDE its effective cap prints NOTHING. H1/H2 are different true facts (block count, whole-file
# size) and keep their own thresholds; they do not claim to be read caps.
# Every role's files are resolved by the SAME rule `resume-read.sh` uses (`ctl-compact.role_base`):
# a registered session directory first, the role directory second - two tools naming one role and
# reading two different files was the defect (a 144,558 B central STATE.md reported while the
# reader printed a 14,565 B session one).
# Test seams (all optional): HYGIENE_MEMORY_DIR (default ~/.claude/projects/-workspaces-vbpub/memory),
# HYGIENE_REPO (default: the repository of this script; B1 reads its tracked backlogs), HYGIENE_STATE_DIR (default: the
# .controller-state of the repository's MAIN checkout), HYGIENE_TODAY (YYYY-MM-DD).
set -uo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=${HYGIENE_REPO:-$(cd -- "$SCRIPT_DIR/../.." && pwd -P)}
memory_dir=${HYGIENE_MEMORY_DIR:-${HOME:-}/.claude/projects/-workspaces-vbpub/memory}
state_dir=${HYGIENE_STATE_DIR:-}
if [[ -z $state_dir ]]; then
  # .controller-state is untracked and lives in the main checkout, not in a linked worktree.
  common=$(git -C "$repo" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || common=''
  if [[ $common == */.git ]]; then state_dir=${common%/.git}/.controller-state; else state_dir=$repo/.controller-state; fi
fi
# The caps are NOT parsed here any more. This check speaks the READER's vocabulary, so it asks the
# module that owns the arithmetic (`ctl-compact.py`, which `ctl-decisions.py`, `ctl-state-prune.py`
# and `ctl persistence` already load) instead of reading `.env.controller` itself: a local read with
# its own fallback is exactly how the old 9,000 B literal drifted 2.25x above the 4,000 B cap it
# stood in for. Read-only; nothing below writes, moves or creates a file.
python3 -I - "$repo" "$memory_dir" "$state_dir" "${HYGIENE_TODAY:-}" \
  "$SCRIPT_DIR/.env.controller" "$SCRIPT_DIR/ctl-compact.py" <<'PY' || true
import datetime
import importlib.util
import os
import pathlib
import re
import subprocess
import sys

repo, memory_dir, state_dir, today_arg, defaults_path, compact_path = sys.argv[1:7]
today = datetime.datetime.now(datetime.timezone.utc).date()
try:
    today = datetime.date.fromisoformat(today_arg) if today_arg else today
except ValueError:
    print("HYGIENE error HYGIENE_TODAY: ValueError (threshold a YYYY-MM-DD date)")
state_name = os.path.basename(state_dir.rstrip("/")) or ".controller-state"
# ONE authority for every cap this check reports (`ctl-compact.py`), loaded the way its other
# consumers load it: by path, registered before exec, one module object per process.
def load_authority(path):
    name = "ctl_compact_hygiene_source"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module

try:
    authority = load_authority(compact_path)
    CAPS = authority.read_caps(pathlib.Path(defaults_path))
    GEOMETRY = authority.read_geometry_config(pathlib.Path(defaults_path))
except Exception as error:      # a broken kit must not silence the rules that need no cap
    authority = None
    CAPS = {}
    GEOMETRY = {}
    print(f"HYGIENE error caps: {type(error).__name__} (threshold: readable {defaults_path} and "
          f"{compact_path})")


def effective_cap(slice_name, role, has_decisions):
    """The cap a successor's RESUME READ applies to this file, from the ONE authority."""
    if authority is None:
        return None
    return authority.effective_cap(slice_name, role, has_decisions, GEOMETRY)

def controller_roles():
    """Roles derived by the same on-disk STATE.md contract as resume-read.sh.

    CTL-163 item 2: `main` is NOT excluded by name. It used to be (`entry.name != "main"`), and
    every caller then had to prepend `"main"` by hand (`role_roots` did exactly that), which is
    the same special-casing stated in a second place. The membership test is the FILE, as it is
    in `resume-read.sh:project_role` and `ctx-hooks.py:derived_project_roles`: a `main` with a
    `STATE.md` is a role like any other, and a `main` without one is absent here for the same
    reason any role-less directory is. That second answer is what this estate currently gets
    (main's directory has no STATE.md, measured 2026-12-23), so removing the special case
    changes nothing today and states the rule for the day a `main` exists again.
    """
    try:
        with os.scandir(state_dir) as entries:
            roles = []
            for entry in entries:
                state_file = os.path.join(entry.path, "STATE.md")
                if (not entry.is_symlink() and entry.is_dir()
                        and not os.path.islink(state_file)
                        and os.path.isfile(state_file) and os.access(state_file, os.R_OK)):
                    roles.append(entry.name)
            return sorted(roles)
    except OSError:
        return []


def role_roots():
    """[(role, base, source)] for every role, resolved by the ONE rule the reader applies
    (`ctl-compact.role_base`, which mirrors `resume-read.sh`'s `session_dir()` and
    `read_topic`/`read_main`). `source` is `session-index`, `state-root`, `role-directory` or
    `state-dir`: a finding can say WHICH rule decided the path it names.

    CTL-163 item 2: the list is `controller_roles()` alone. It used to be
    `["main"] + controller_roles()` -- `main` named HERE because `controller_roles` excluded it
    by name, so the same exception was maintained in two functions that had to stay in step.
    Deferring to the one predicate means a `main` is measured exactly when it has a readable
    `STATE.md`. (main's directory has none today, measured 2026-12-23, so the files this rule
    reports for the estate do not change; what changes is that the rule can now speak for a
    `main` without a second list.)

    An unloadable authority answers [], because the resolution and the caps come from the same
    module; the `error caps` finding already names that, and guessing a path here would be a second
    copy of the rule this function exists to remove.
    """
    if authority is None:
        return []
    roots = []
    for role in controller_roles():
        base, source = authority.role_base(pathlib.Path(state_dir), role)
        roots.append((role, str(base), source))
    return roots


def plan_path_for(role):
    """The plan file a role's read prints, resolved by the ONE authority (`ctl-compact.plan_file_for`, the
    same derivation `hooks/ctx-hooks.py plan-path` owns): main's `<root>/../plan.yaml`, a topic's
    `<root>/<role>/plan.yaml`. A copy of that rule here would be the second implementation this unit removes."""
    return str(authority.plan_file_for(pathlib.Path(state_dir), role))


def programme_root(role):
    """The directory holding the STATE.md a successor handover is measured against: the SAME file
    the reader prints for that role (a role's session directory when one is registered)."""
    if authority is None:
        return os.path.join(state_dir, role)
    base, _source = authority.role_base(pathlib.Path(state_dir), role)
    return str(base)


# The live decision file each derived role MAY keep (DECISION-decisions-vs-state-20261214.md). Absent is
# normal: a topic with no DECISIONS.md has its decisions in its handoff, which rule D3 reports.
DECISION_FILE = "DECISIONS.md"
DECISION_ARCHIVE = "DECISIONS-archive.md"
# The verb that EXECUTES a disposition the controller picked (AGC-60). D1 names it and never calls
# it: hygiene is report-only, and a notifier that acts is a pruner.
DECISION_VERB = "ctl decisions"
# The documented removal forms, ONE vocabulary for D1's message and D2's skip below. `status:` and a
# retire KEY LINE are separate facts (`status: binding` beside `implemented-in: X` is the commonest
# real shape), and both are removal forms.
RETIRED_STATUSES = ("revoked", "superseded-by", "implemented-in", "implemented", "done")
# The decisions share is the READER's EFFECTIVE cap, asked of the authority above: reporting a file
# as fine when every successor read already truncates it is the defect D1 exists to catch, and for a
# topic with a DECISIONS.md that cap is SCALED below its declared value (measured 2026-12-18: 3,500
# of a declared 4,000). A literal here would drifted exactly the way the old 9,000 B one did.
# MAIN's D1 threshold is the DECLARED decision cap, read from the geometry config: `read_caps` deliberately
# carries ONLY the keys `ctl compact`/`ctl relaunch-run`/`ctl state prune` REQUIRE (the trio plus cadence),
# so asking it for `decision_file` answered None and every main decision file was reported as "UNKNOWN" -
# a false finding on a healthy tree. The declared value lives in `read_geometry_config`, which never refuses.
DECISION_BUDGET_BYTES = (GEOMETRY.get("caps") or {}).get("decision_file")
DECISION_BUDGET_KEY = "RESUME_READ_CAP_DECISION_FILE"
DECISION_STALE_DAYS = 21          # a still-binding entry older than this is a question, never a removal
STATUS_LINE = re.compile(r"^\s*(?:\*\*)?status(?:\*\*)?\s*[:=]\s*(?:\*\*)?\[?([A-Za-z-]+)\]?")
# The documented removal forms are LINES, not status values: `implemented-in:`, `revoked:`,
# `superseded-by:`. Only `implemented-in` used to be recognised as a key, so a correctly
# revoked or superseded entry was still reported as a stale binding rule.
KEY_LINE = re.compile(r"^\s*(?:\*\*)?(implemented[- ]in|revoked|superseded[- ]by)(?:\*\*)?\s*[:=]\s*(\S)", re.I)
# A CITATION is one of the file's ids as a TOKEN (DEC-002 is not DEC-0021) anywhere in the
# section. Known limit, deliberately not engineered around: a section that cites an old id
# and then adds a NEW unrecorded rule is quiet here. Making the test stricter (only a
# list-item form) silenced real sections that cite the file in prose, and this notifier's
# job is to raise a question for the controller, not to adjudicate.
def cites(body, declared):
    return any(re.search(r"\b%s\b" % re.escape(eid), body) for eid in declared)


def finding(rule, where, value, threshold):
    print(f"HYGIENE {rule} {where}: {value} (threshold {threshold})")


def read(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def state_rel(path):
    return state_name + "/" + os.path.relpath(path, state_dir)


def section(name):
    """Run one rule group; an exception becomes an `error` finding and never drops the groups after it."""
    def wrap(fn):
        try:
            fn()
        except Exception as exc:
            finding("error", name, type(exc).__name__, "no exception")
        return fn
    return wrap


# ---- M1, M2, M3: the memory index --------------------------------------------------------------------------------------
@section("M1-M3")
def memory_rules():
    memory = os.path.join(memory_dir, "MEMORY.md")
    data = read(memory)
    if data is not None:
        lines = data.decode("utf-8", errors="replace").splitlines()
        if len(data) > 12288:
            finding("M1", memory, f"{len(data)} B", "12288 B WARN")
        if len(lines) > 150:
            finding("M1", memory, f"{len(lines)} lines", "150 lines ALERT, Claude Code loads only the first 200")
        elif len(lines) > 70:
            finding("M1", memory, f"{len(lines)} lines", "70 lines WARN")
        marker = re.compile(r"IN PROGRESS|CURRENT|TEMPORARY")
        date = re.compile(r"\b20[0-9]{2}-[01][0-9]-[0-3][0-9]\b")
        link = re.compile(r"\]\(([^)/\s]+\.md)\)")
        for number, line in enumerate(lines, 1):
            if marker.search(line):
                found = date.search(line)
                try:
                    age = (today - datetime.date.fromisoformat(found.group(0))).days if found else None
                except ValueError:
                    age = None
                if age is None:
                    finding("M2", f"{memory}:{number}", "undated marker line", "a date within 3 days")
                elif age > 3:
                    finding("M2", f"{memory}:{number}", f"{found.group(0)} is {age} days old", "3 days")
            for target in link.findall(line):
                if not os.path.isfile(os.path.join(memory_dir, target)):
                    finding("M3", f"{memory}:{number}", f"dead link {target}", "the target exists in the memory directory")

# ---- P1-P3: the READ GEOMETRY of the files a successor's read SLICES (AGC-71) -----------------
# Every finding here speaks the READER's vocabulary: the bytes a file has, the EFFECTIVE cap the
# reader applies (scaled from `RESUME_READ_TOTAL` - never the declared one, which nobody honours),
# and the share a successor receives. A file inside its effective cap says NOTHING: the notifier is
# quiet when all is well, which is its whole contract.
#
# H1/H2 ARE NOT THIS RULE SET and are deliberately kept: they report a BLOCK COUNT and a WHOLE-FILE
# size, which are different true facts with their own thresholds. Measuring a 40 kB handover
# against a "read" threshold is wrong (the reader takes only the newest block) and so is measuring
# a 13 kB STATE against 24,576 B (the reader's STATE share is smaller). Both facts are reported;
# neither claims to be the read cap, and the wording says so. The DECISIONS.md read geometry is D1's
# (that file needs its own lifecycle vocabulary, and a second byte-share rule for it would double
# report the same file).
def has_decisions(base):
    return os.path.exists(os.path.join(base, DECISION_FILE))


def read_share(rule, role, base, path, slice_name, label, size=None):
    """One persistence file against the cap its SUCCESSOR READ applies. Silent inside the cap."""
    data = None if size is not None else read(path)
    if size is None:
        if data is None:
            return                     # absent is not empty: nothing is served, nothing to report
        size = len(data)
    cap = effective_cap(slice_name, role, has_decisions(base))
    where = state_rel(path)
    if cap is None:
        missing = ", ".join(GEOMETRY.get("missing") or []) or "the cap keys"
        finding(rule, where, f"{size} B {label}; EFFECTIVE cap unknown",
                f"{missing} absent from .env.controller (a cap is never guessed here)")
        return
    if size <= cap:
        return
    omitted = size - cap
    share = (omitted * 100 + size // 2) // size
    declared = (GEOMETRY.get("caps") or {}).get(slice_name)
    inside = (f" and INSIDE its declared {declared} B cap"
              if declared is not None and size <= declared else "")
    finding(rule, where,
            f"{size} B {label} > effective cap {cap} B{inside}: {omitted} B ({share}%) NOT served",
            f"{cap} B effective for role {role}" +
            (f" (declared {declared} B)" if declared is not None else ""))


@section("P1-P3")
def persistence_rules():
    for role, base, _source in role_roots():
        # P1: the role's own plan file. It is TEXT nothing parses, and the reader prints its HEAD.
        read_share("P1", role, base, plan_path_for(role), "plan", "plan.yaml")
        # P2: STATE.md, which only a TOPIC read prints (main has no STATE slice).
        if role != "main":
            read_share("P2", role, base, os.path.join(base, "STATE.md"), "state", "STATE.md")
        # P3: the NEWEST handoff block, never the whole file.
        block = authority.newest_handoff_block(pathlib.Path(os.path.join(base, "HANDOFF.md")))
        if block["bytes"] is not None:
            read_share("P3", role, base, block["path"], "block",
                       f"newest RESUME HERE #{block['number']} block", size=block["bytes"])

# ---- H1, H2: handoff and state files -----------------------------------------------------------------------------------
@section("H1-H2")
def handoff_rules():
    # THE FILES THE READER OPENS (AGC-71/T4): `role_roots` resolves each role's directory by the
    # SAME session-index rule `resume-read.sh` uses, so this rule stops reporting a stale central
    # file that no successor reads and starts reporting the one that is read.
    pairs = [(role, base) for role, base, _source in role_roots()]
    files = []
    for role, base in pairs:
        if role == "main":
            files.append(("main", os.path.join(base, "HANDOFF.md")))
        else:
            files.extend((role, os.path.join(base, filename))
                         for filename in ("HANDOFF.md", "HANDOVER.md", "STATE.md"))
    block = re.compile(r"^## (RESUME HERE #[0-9]+|UPDATE )")
    for topic, path in files:
        data = read(path)
        if data is None:
            continue
        blocks = sum(1 for line in data.decode("utf-8", errors="replace").splitlines() if block.match(line))
        if blocks > 2:
            finding("H1", state_rel(path), f"{blocks} blocks",
                    f"2; archive the older ones to {state_name}/archive/{topic}-{today.isoformat()}/")
        if len(data) > 24576:
            finding("H2", state_rel(path), f"{len(data)} B", "24576 B under manual maintenance, not a read cap")

# ---- S1: successor handovers -------------------------------------------------------------------------------------------
@section("S1")
def successor_rules():
    handovers = os.path.join(state_dir, "handovers")
    if os.path.isdir(handovers):
        programme = {f"vbpub-{role}-successor.md": role for role in controller_roles()}
        for name in sorted(os.listdir(handovers)):
            path = os.path.join(handovers, name)
            if not os.path.isfile(path):
                continue
            if name not in programme:
                finding("S1", state_rel(path), "not-a-programme-controller", "vbpub-<topic>-successor.md")
                continue
            state = os.path.join(programme_root(programme[name]), "STATE.md")
            if os.path.isfile(state):
                behind = os.stat(state).st_mtime - os.stat(path).st_mtime
                if behind > 24 * 3600:
                    finding("S1", state_rel(path), f"{behind / 3600:.1f} h older than {state_rel(state)}", "24 h")

# ---- D1, D2, D3: decisions outlive state (DECISION-decisions-vs-state-20261214.md) -----------------------------
decision_entry = re.compile(r"^## ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\b")
IMPLEMENTED = re.compile(r"(?:\*\*)?implemented[- ]in(?:\*\*)?\s*[:=]\s*(\S+)", re.I)
ENTRY_DATE = re.compile(r"\b(20[0-9]{2}-[01][0-9]-[0-3][0-9])\b")


def decision_roots():
    """(role, base) for every role whose READ prints `<base>/DECISIONS.md` -- the file the D-rules
    may threshold, because measuring anything else is the CTL-164/AGC-71 defect.

    CTL-163 (operator decision 2026-12-23): the state ROOT's `operator-decisions.md` was an
    ESTATE-WIDE log from the main-controller era (measured: 123 sections, ~14 projects), so it is
    FROZEN at `<state>/main/DECISIONS-FROZEN-ARCHIVE.md` and a NEW main writes its own
    `<state>/main/DECISIONS.md`. That file is not thresholded YET, and the reason is a FACT rather
    than an exception written here: main's read still takes the old slice lineup, which carries no
    `decision_file` slice (see `slice_lineup` in `ctl-compact.py`), so no effective cap exists to
    compare against. The membership test asks the ONE authority instead of naming `main`, so when
    CTL-163's read-shape slice gives main the topic lineup, D1 starts measuring it here with no
    further edit. The FROZEN archive is a different file name and is never a D1 subject.
    """
    roots = []
    for role, base, _source in role_roots():
        if not os.path.isdir(base):
            continue
        if authority is None or "decision_file" in authority.slice_lineup(role, True):
            roots.append((role, base))
    return roots


def decision_budget(topic):
    """The share a successor's read of THIS decision file gets, and where the number came from.

    A topic's read prints DECISIONS.md and spends `RESUME_READ_CAP_DECISION_FILE` of the budget, so
    the EFFECTIVE (scaled) cap is the threshold - measured 2026-12-18: 3,500 of a declared 4,000 on
    a role that HAS the file.

    CTL-163 removed the `main` special case: main's OWN decisions are now `<state>/main/DECISIONS.md`,
    a topic file like any other, so NO role uses the "declared cap" return any more. The branch that
    produced it went with the root file (now `DECISIONS-FROZEN-ARCHIVE.md`, frozen and NOT measured).
    """
    return effective_cap("decision_file", topic, True), "effective (scaled) cap for this role"


def decision_entries(data):
    """[(id, bytes, status, retire-key, first date)] for each `## <ID>` entry.

    `status` is the `status:` line's value; `retire-key` is the key word of an
    `implemented-in:` / `revoked:` / `superseded-by:` LINE, which is the documented removal
    form (the `status:` value is only the shorter of the two). They are separate fields:
    `status: binding` together with `implemented-in: X` is the commonest shape, and one
    field cannot hold both.
    """
    entries, current = [], None
    for raw in data.splitlines(keepends=True):
        line = raw.decode("utf-8", errors="replace")
        match = decision_entry.match(line)
        if match:
            current = [match.group(1), 0, "", "", None]
            entries.append(current)
        if current is None:
            continue
        current[1] += len(raw)
        found = STATUS_LINE.match(line)
        if found and not current[2]:
            current[2] = found.group(1).lower()
        found = KEY_LINE.match(line)
        if found and not current[3]:
            current[3] = found.group(1).lower().replace(" ", "-")
        found = ENTRY_DATE.search(line)
        if found and current[4] is None:
            current[4] = found.group(1)
    return entries


@section("D1-D3")
def decision_rules():
    # A topic's decision file is `<base>/DECISIONS.md`. `main` resolves through `role_base` too, so
    # its live file is `<state>/main/DECISIONS.md`; its FROZEN archive (`DECISIONS-FROZEN-ARCHIVE.md`)
    # is deliberately NOT measured -- it is history, and a cap finding on history is noise.
    for topic, root in decision_roots():
        decisions = os.path.join(root, DECISION_FILE)
        data = read(decisions)
        declared = set()
        if data is not None:
            declared = {entry[0] for entry in decision_entries(data)}
            budget, budget_note = decision_budget(topic)
            if budget is None:
                finding("D1", state_rel(decisions), f"{len(data)} B live decisions",
                        f"UNKNOWN: {DECISION_BUDGET_KEY} is absent from .env.controller; no cap is "
                        "invented here")
            elif len(data) > budget:
                # AGC-60: D1's message names the DISPOSITION and the verb, not just the archive file.
                # "move entries with implemented-in/revoked to DECISIONS-archive.md" told a controller
                # nothing about WHY an entry was over, and nothing in the tree read the file it named.
                # The two cases are different work: an entry that retired itself can be rotated whole
                # by the tool; an entry that is merely old cannot be rotated at all, and age is never
                # a removal reason (DEC-001 §3.2) -- it may need folding into a doc, or nothing.
                retired = [entry[0] for entry in decision_entries(data)
                           if entry[3] or entry[2] in RETIRED_STATUSES]
                if retired:
                    remedy = (f"retire-class entries present ({', '.join(retired)}): "
                              f"'{DECISION_VERB} archive <ID> --state-dir <dir>' rotates ONE entry "
                              f"whole into {DECISION_ARCHIVE}, which resume-read.sh does not print")
                else:
                    remedy = ("no entry carries implemented-in/revoked/superseded-by: age is never a "
                              f"reason -- an entry may need folding into a tracked doc, or nothing "
                              f"('{DECISION_VERB}' reports which)")
                omitted = len(data) - budget
                share = (omitted * 100 + len(data) // 2) // len(data)
                finding("D1", state_rel(decisions),
                        f"{len(data)} B live decisions; {omitted} B ({share}%) NOT served",
                        f"{budget} B, {budget_note}; {remedy}")
            for entry in decision_entries(data):
                eid, size, status, retire, date = entry
                # Retired by either documented form: a `status:` value or a key line.
                if retire or status in RETIRED_STATUSES:
                    continue
                try:
                    age = (today - datetime.date.fromisoformat(date)).days if date else None
                except ValueError:
                    age = None
                if date and age is not None and age > DECISION_STALE_DAYS:
                    finding("D2", f"{state_rel(decisions)}#{eid}",
                            f"still binding, first dated {date} ({age} days)", "an implemented-in path, a revocation, or a re-affirmation")
                elif age is None:
                    # `age is None` also covers a date-SHAPED token that is not a calendar date
                    # (2026-13-31): that entry is undated in every sense that matters, and the
                    # old `elif not date` left it silently unreported (M2 already treats an
                    # impossible date as undated).
                    finding("D2", f"{state_rel(decisions)}#{eid}",
                            "still binding, no date on the entry", "a YYYY-MM-DD date on the entry")
        # D3: a STATE section that DECLARES ITSELF a decision record but has no entry in the decision
        # file. Structural, not lexical: "never"/"must not" appear in ordinary incident prose, and a
        # rule that fires on every such line is noise (the operator's "not a hard boundary" rule).
        # Match the HEADING, and report at most once per section. The heading rule is the ONE owner's
        # (`ctl-compact.decision_warning`'s DECISION_HEADING, loaded as `authority` above) so the
        # warning and the hygiene report cannot drift apart (HA-48: one regex matched the word
        # anywhere on a long boundary heading and named event sections up as decision sections).
        state = os.path.join(root, "STATE.md")
        blob = read(state)
        if blob is None:
            continue
        lines = blob.decode("utf-8", errors="replace").splitlines()
        DECLARES = authority.DECISION_HEADING
        heads = [(i, line) for i, line in enumerate(lines, 1) if DECLARES.match(line)]
        for index, (number, heading) in enumerate(heads):
            end = heads[index + 1][0] - 1 if index + 1 < len(heads) else len(lines)
            body = "\n".join(lines[number:end])
            if cites(body, declared):
                continue   # the section names a decision-file entry: the record lives there
            finding("D3", f"{state_rel(state)}:{number}", "decision section with no decision-file entry",
                    f"a {DECISION_FILE} entry for it, or the entry id cited in the section")

# ---- B1: closed backlog entries ----------------------------------------------------------------------------------------
@section("B1")
def backlog_rules():
    CLOSED = {"DONE", "FIXED", "CLOSED", "RESOLVED", "IMPLEMENTED", "SUPERSEDED", "WONTFIX"}
    # An entry heading carries an ID with at least one digit: CIU-104, CTL-01, B001, IOB-BL-40 (R2-4).
    heading = re.compile(r"^#{2,3} ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)\b")
    status = re.compile(r"^\s*(\*\*)?Status:?(\*\*)?:?\s*(\*\*)?([A-Z-]+)")
    try:
        listed = subprocess.run(
            ["git", "-C", repo, "ls-files", "-z", "--", "*KNOWN_ISSUES_TODO_BACKLOG.md", "*/nyxloom-trove/4-backlog.md"],
            capture_output=True, check=True).stdout.decode("utf-8", errors="replace").split("\0")
    except (OSError, subprocess.CalledProcessError):
        listed = []
    for rel in sorted(p for p in listed if p):
        data = read(os.path.join(repo, rel))
        if not data:
            continue
        entries = []   # [closed?, bytes, status resolved?]
        status_lines = 0
        for raw in data.splitlines(keepends=True):
            line = raw.decode("utf-8", errors="replace")
            match = heading.match(line)
            if match and any(ch.isdigit() for ch in match.group(1)):
                in_heading = {w for inner in re.findall(r"\(([^)]*)\)", line) for w in re.findall(r"[A-Z-]+", inner)}
                entries.append([bool(in_heading & CLOSED), 0, False])
            found = status.match(line)
            if found:
                status_lines += 1
                if entries and not entries[-1][2]:
                    entries[-1][2] = True
                    if found.group(4).strip("-") in CLOSED:
                        entries[-1][0] = True
            if entries:
                entries[-1][1] += len(raw)
        if not entries:
            if status_lines:
                finding("B1", rel, f"unparsed: 0 entries but {status_lines} Status lines", "at least 1 entry heading")
            continue
        closed = sum(size for is_closed, size, _ in entries if is_closed)
        if closed * 100 > 30 * len(data):
            count = sum(1 for e in entries if e[0])
            finding("B1", rel, f"{closed * 100 // len(data)}% of {len(data)} B in {count} closed of {len(entries)} entries", "30%")
PY
exit 0
