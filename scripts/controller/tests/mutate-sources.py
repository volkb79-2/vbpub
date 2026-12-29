#!/usr/bin/env python3
"""Create hand mutations in a disposable test tree."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys


repo = Path(__file__).resolve().parents[3]
root = Path(sys.argv[1]).resolve()
controller = root / "mutants/scripts/controller"
runner = root / "mutants/scripts/netcup/runner"

# ---------------------------------------------------------------- mutation scope
# DEC-011 / CTL-230: `CONTROLLER_MUTATION_SCOPE` (<paths|auto>) restricts staging to
# mutants whose SOURCE is a changed file. Unset/empty/`all` keeps the full set.
SCOPE_VARIABLE = "CONTROLLER_MUTATION_SCOPE"
SCOPE_LEGAL = ("'auto' (git diff against local main; in a worktree merge-base HEAD main), "
               "'all' (or unset: the full set), or a comma/colon/space-separated list "
               "of changed repository paths")
_scope_raw = os.environ.get(SCOPE_VARIABLE, "").strip()
_scope_mode = "all"
_scope_paths = set()


def _repo_resolved() -> Path:
    return repo.resolve()


def _normalize_repo_path(path: str, *, resolve: bool = True) -> str | None:
    full = Path(path)
    if not full.is_absolute():
        full = repo / full
    if resolve:
        full = full.resolve()
    try:
        return full.relative_to(_repo_resolved()).as_posix()
    except ValueError:
        return None


if _scope_raw and _scope_raw != "all":
    if _scope_raw == "auto":
        _scope_mode = "auto"
        if (repo / ".git").is_file():
            baseline = subprocess.run(
                ["git", "-C", str(repo), "merge-base", "HEAD", "main"],
                capture_output=True, text=True)
            if baseline.returncode != 0:
                raise SystemExit(
                    f"{SCOPE_VARIABLE}=auto: cannot find merge-base HEAD main: "
                    f"{baseline.stderr.strip()}")
            base_ref = baseline.stdout.strip()
        else:
            check = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "--verify", "main"],
                capture_output=True, text=True)
            if check.returncode != 0:
                raise SystemExit(
                    f"{SCOPE_VARIABLE}=auto: local 'main' does not exist: "
                    f"{check.stderr.strip()}")
            base_ref = "main"
        diff = subprocess.run(
            ["git", "-C", str(repo), "diff", "--name-only", base_ref],
            capture_output=True, text=True)
        if diff.returncode != 0:
            raise SystemExit(
                f"{SCOPE_VARIABLE}=auto: git diff against {base_ref} failed: "
                f"{diff.stderr.strip()}")
        for changed in diff.stdout.splitlines():
            if changed.strip():
                normalized = _normalize_repo_path(changed.strip())
                if normalized is not None:
                    _scope_paths.add(normalized)
    else:
        _scope_mode = "paths"
        tokens = [token for token in re.split(r"[,:\s]+", _scope_raw) if token]
        if not tokens:
            raise SystemExit(f"{SCOPE_VARIABLE}={_scope_raw!r} is not valid: expected {SCOPE_LEGAL}")
        for token in tokens:
            candidate = Path(token)
            full = candidate if candidate.is_absolute() else repo / candidate
            if not full.exists() and not full.is_symlink():
                raise SystemExit(
                    f"{SCOPE_VARIABLE}={_scope_raw!r}: {token} is not a repository path: "
                    f"expected {SCOPE_LEGAL}")
            normalized = _normalize_repo_path(token)
            if normalized is None:
                raise SystemExit(
                    f"{SCOPE_VARIABLE}={_scope_raw!r}: {token} is outside the repository: "
                    f"expected {SCOPE_LEGAL}")
            _scope_paths.add(normalized)


def source_in_scope(source: str) -> bool:
    if _scope_mode == "all":
        return True
    normalized = _normalize_repo_path(source)
    if normalized is None:
        return False
    if normalized in _scope_paths:
        return True
    # A path-list entry naming a directory covers every source below it.
    return any(normalized.startswith(entry + "/") for entry in _scope_directories)


_scope_directories: set[str] = set()
for _entry in list(_scope_paths):
    _candidate = _repo_resolved() / _entry
    if _candidate.is_dir():
        _scope_directories.add(_entry)


MANIFEST = root / "mutation-manifest.tsv"
_manifest_rows: list[tuple[str, str, str]] = []
_manifest_last_skipped: str | None = None


def _manifest_source(source: str) -> str:
    normalized = _normalize_repo_path(source)
    return normalized if normalized is not None else source


def _manifest_staged(staged: Path) -> str:
    try:
        return staged.resolve(strict=False).relative_to(root).as_posix()
    except ValueError:
        return staged.as_posix()


def claim_mutant(source: str, staged: Path, *, directory: bool = False) -> bool:
    """Record the mutant's manifest row and return whether it is in scope.

    A variant-directory mutant records its directory (trailing slash) as the
    staged key: the test harness addresses one or more files inside it.
    """
    in_scope = source_in_scope(source)
    source_name = _manifest_source(source)
    staged_name = _manifest_staged(staged)
    if directory:
        staged_name += "/"
    _manifest_rows.append((staged_name, source_name,
                           "in-scope" if in_scope else "skipped"))
    if not in_scope:
        # One line per out-of-scope SOURCE (variants sharing a source share the line).
        global _manifest_last_skipped
        if source_name != _manifest_last_skipped:
            print(f"SKIPPED (out of scope: {source_name})")
            _manifest_last_skipped = source_name
    else:
        _manifest_last_skipped = None
    return in_scope


# Older name kept for the helper signature; returns True when out of scope.
def out_of_scope(source: str, staged: Path, *, directory: bool = False) -> bool:
    return not claim_mutant(source, staged, directory=directory)


def write_manifest() -> None:
    with open(MANIFEST, "w", encoding="utf-8") as handle:
        for staged, source, status in _manifest_rows:
            handle.write(f"{staged}\t{source}\t{status}\n")


controller.mkdir(parents=True)
runner.mkdir(parents=True)
shutil.copy2(repo / "scripts/controller/lib.sh", controller / "lib.sh")
# The doctor runs ctl-hygiene.sh from its own directory: a doctor mutant must keep that default path working.
shutil.copy2(repo / "scripts/controller/ctl-hygiene.sh", controller / "ctl-hygiene.sh")
shutil.copy2(repo / "scripts/controller/opendesign-accounts.py", controller / "opendesign-accounts.py")
shutil.copy2(repo / "scripts/controller/pi-live.py", controller / "pi-live.py")
shutil.copy2(repo / "scripts/controller/job-status.sh", controller / "job-status.sh")
shutil.copy2(repo / "scripts/controller/resume-lib.sh", controller / "resume-lib.sh")


# Every controller script reads its defaults from `.env.controller` with `${KEY:?}`
# (see tests/test-config-centralized.sh), so the committed default set and the
# context policy travel WITH the scripts. A variant without them would be judged
# on a missing configuration instead of on the change it carries -- the wrapper
# would refuse at launch rather than run with the value under test.
CONFIG_SIBLINGS = (".env.controller",)


def copy_config(destination: Path) -> None:
    for name in CONFIG_SIBLINGS:
        shutil.copy2(repo / "scripts/controller" / name, destination / name)


copy_config(controller)

# ctl-relaunch-run.py LOADS its siblings by path (ctl-relaunch.py for the marker vocabulary,
# ctl-compact.py for the ONE tmux wrapper and the pane classifier). A mutant staged without
# them cannot even import, so it would be "killed" by every test for the wrong reason -- the
# staged-mutant lesson from the AGC-20 wiring mutants. They are copied once, beside every
# mutant that lives in this directory. ctl-decisions.py joined them for the same reason: ctl-compact.py
# loads it by path for the decision disposition report (AGC-60).
for _sibling in ("ctl-relaunch.py", "ctl-compact.py", "ctl-decisions.py", "pi-resume-lib.sh", "resume-lib.sh", "lib.sh",
                     "controller-config-projection.mjs", "context-policy.mjs"):
    shutil.copy2(repo / "scripts/controller" / _sibling, controller / _sibling)

# Brief C2 (2026-12-28): the topic-contract verbs load their siblings by SCRIPT_DIR; a lone mutant
# in `controller/` without them cannot load at all (a kill that proves nothing). Copy the sibling
# set once; `agctl/src` travels at `<root>/mutants/agctl/src` (parents[2] of a Python verb here).
for _sibling in ("ctl-state-prune.py", "ctl-state-edit.py", "ctl-state-rotate.py", "ctl-prime.py",
                 "ctl-resume-prose.py", "ctl-start.py", "model-defaults.json", "account-home.py",
                 "ctl-session-dir.sh", "pi-ctl-wait.sh"):
    shutil.copy2(repo / "scripts/controller" / _sibling, controller / _sibling)
if not (root / "mutants/agctl/src").exists():
    (root / "mutants/agctl").mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo / "agctl/src", root / "mutants/agctl/src")

# Step 7A: the template helper is resolved beside lib.sh / the wrappers; every mutant in
# `controller/` needs it beside them or the helpers fall back to the flat md files.
shutil.copy2(repo / "scripts/controller/ctl-templates.py", controller / "ctl-templates.py")
# A mutant wrapper must be judged on the change it carries, not on a missing
# sibling file: the continuation prompt and the run-mode rule files are read from
# SCRIPT_DIR, and review mode reads the one read-only argv definition.
for _sibling in (
    "continue-empty-completion.md",
    "implementer-prompt-rules.md",
    "implementer-yield-block.md",
    "review-prompt-rules.md",
    "pi-review-argv",
):
    shutil.copy2(repo / "scripts/controller" / _sibling, controller / _sibling)

def account_helper_mutant(name: str, before: str, after: str) -> Path:
    source = repo / "scripts/controller/opendesign-accounts.py"
    variant = controller / name
    if not claim_mutant("scripts/controller/opendesign-accounts.py", variant, directory=True):
        return variant
    original = source.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    variant.mkdir(parents=True)
    for filename in ("lib.sh", "ctl-templates.py", "codex-impl.sh", "pi-impl.sh", "resume-usage-limited.sh", "finisher-generic.md",
                     "continue-empty-completion.md", "implementer-prompt-rules.md",
                     "implementer-yield-block.md"):
        shutil.copy2(repo / "scripts/controller" / filename, variant / filename)
    copy_config(variant)
    target = variant / "opendesign-accounts.py"
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o755)
    return variant


def wrapper_mutant(source: str, name: str, before: str, after: str) -> Path:
    """A review-wrapper mutant staged in its own directory WITH its siblings.

    The wrappers launch `$SCRIPT_DIR/codex-impl.sh` (a path, not a command), so a
    variant sitting alone in `controller/` dies at launch with "No such file or
    directory" -- a kill that proves nothing about the change it carries. Stage
    the whole sibling set the launch reads, exactly as the account mutants do.
    """
    variant = controller / name.removesuffix(".sh")
    if not claim_mutant(source, variant, directory=True):
        return variant / name
    original = (repo / source).read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    variant.mkdir(parents=True, exist_ok=True)
    # ctl-limits.sh is resolved as $SCRIPT_DIR/ctl-limits.sh by codex-impl.sh, so
    # a variant without it loses the weekly information line and the limits check
    # fails for a missing file rather than for the change under test.
    for filename in ("lib.sh", "ctl-templates.py", "codex-impl.sh", "pi-impl.sh", "resume-usage-limited.sh",
                     "ctl-limits.sh", "continue-empty-completion.md", "implementer-prompt-rules.md",
                     "implementer-yield-block.md", "review-prompt-rules.md", "pi-review-argv"):
        shutil.copy2(repo / "scripts/controller" / filename, variant / filename)
    copy_config(variant)
    target = variant / name
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o755)
    return target


def mutant(source: str, name: str, before: str, after: str, destination: Path = controller,
           *, record: bool = True) -> Path:
    target = (controller / "hooks" / name) if "/hooks/" in source else destination / name
    if record and not claim_mutant(source, target):
        return target
    original = (repo / source).read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    # A hook mutant must keep the hook's own directory: ctx-hooks.py resolves
    # its controller source relative to __file__, and a mutant staged one directory
    # shallower died at import -- a "kill" that proved nothing.
    if "/hooks/" in source:
        destination = controller / "hooks"
        destination.mkdir(parents=True, exist_ok=True)
    target = destination / name
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o755)
    if "/hooks/" in source:
        # The mutant must be able to LOAD: a semantic mutation that also fails at
        # import would be "killed" by every test for the wrong reason.
        loaded = subprocess.run(
            [sys.executable, str(target), "--help"], capture_output=True, text=True
        )
        if loaded.returncode != 0:
            raise SystemExit(
                f"{name}: the staged mutant cannot load: "
                f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}"
            )
    return target


mutant("scripts/controller/compact-resume.sh", "compact-resume-no-changed-receipt",
       '  [[ -n $receipt && $receipt != "$receipt_before" ]] || return 1',
       '  [[ -n $receipt ]] || return 1')
mutant("scripts/controller/compact-resume.sh", "compact-resume-no-session-id-check",
       '    [[ $session_id == "$expected_session_id" ]] || return 1',
       '    [[ -n $session_id ]] || return 1')
mutant("scripts/controller/hooks/ctx-hooks.py", "compact-receipt-any-source",
       '        if source == "compact":\n            write_compact_receipt(args, hook, log_path)',
       '        if True:\n            write_compact_receipt(args, hook, log_path)')


def pi_ctl_mutant(name: str, before: str, after: str) -> Path:
    source = repo / "scripts/controller/pi-ctl/core.mjs"
    target = controller / f"pi-ctl-{name}" / "core.mjs"
    if not claim_mutant("scripts/controller/pi-ctl/core.mjs", target):
        return target
    original = source.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    variant = controller / f"pi-ctl-{name}"
    variant.mkdir(parents=True)
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o644)
    # core.mjs imports ../context-policy.mjs and ../controller-config-projection.mjs: a staged
    # variant several directories deep must carry both beside it or it fails to LOAD (a kill that
    # proves nothing) rather than failing on the mutation.
    for _sibling in ("context-policy.mjs", "controller-config-projection.mjs"):
        shutil.copy2(repo / "scripts/controller" / _sibling, variant / _sibling)
    return target


def pi_ctl_bridge_mutant(name: str, before: str, after: str) -> Path:
    # bridge.mjs imports ./core.mjs, so a bridge mutant needs the unmutated core
    # beside it; the test entry selects the bridge module explicitly.
    source = repo / "scripts/controller/pi-ctl/bridge.mjs"
    target = controller / f"pi-ctl-{name}" / "bridge.mjs"
    if not claim_mutant("scripts/controller/pi-ctl/bridge.mjs", target):
        return target
    original = source.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    variant = controller / f"pi-ctl-{name}"
    variant.mkdir(parents=True)
    shutil.copy2(repo / "scripts/controller/pi-ctl/core.mjs", variant / "core.mjs")
    (variant / "core.mjs").chmod(0o644)
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o644)
    return target


def mutation_runner_mutant(name: str, before: str, after: str) -> Path:
    return mutant("scripts/controller/tests/mutation-runner.sh", name, before, after)


mutation_runner_mutant(
    "mutation-runner-missing-result.sh",
    "    printf 'WORKER ERROR: could not write result for %s\\n' \"$label\" >&2\n    return 70",
    "    printf 'WORKER ERROR: could not write result for %s\\n' \"$label\" >&2\n    return 0",
)
mutation_runner_mutant(
    "mutation-runner-spawn-failure.sh",
    "  if ! mutation_runner_command_available \"$@\"; then\n    status=127\n    outcome=SPAWN_ERROR",
    "  if false; then\n    status=127\n    outcome=SPAWN_ERROR",
)
mutation_runner_mutant(
    "mutation-runner-duplicate-label.sh",
    "  if [[ -e $MUTATION_RUNNER_REGISTERED/$label ]]; then\n"
    "    mutation_runner_fail \"$label\" 'duplicate check label would share a log and result path'",
    "  if false; then\n"
    "    mutation_runner_fail \"$label\" 'duplicate check label would share a log and result path'",
)
mutation_runner_mutant(
    "mutation-runner-invalid-width.sh",
    "    [[ $value != 0 ]] || return 1",
    "    : # mutant lets zero reach the effective-width guard",
)
mutation_runner_mutant(
    "mutation-runner-survivor-stop.sh",
    "mutation_runner_should_stop() {\n"
    "  mutation_runner_observe_survivor\n"
    "  (( MUTATION_RUNNER_SURVIVOR_OBSERVED != 0 ))\n"
    "}",
    "mutation_runner_should_stop() {\n"
    "  return 1\n"
    "}",
)
mutation_runner_mutant(
    "mutation-runner-override-error-killed.sh",
    "    elif mutation_runner_override_unreadable \"$log\" \"$@\"; then",
    "    elif false; then",
)
mutation_runner_mutant(
    "mutation-runner-late-wait.sh",
    "      if (( ${#MUTATION_RUNNER_PIDS[@]} > 0 )); then\n"
    "        if ! mutation_runner_reap_one; then break; fi\n"
    "        continue\n"
    "      fi",
    "      if (( ${#MUTATION_RUNNER_PIDS[@]} > 0 )); then\n"
    "        break # mutant skips the final worker wait\n"
    "      fi",
)


def pi_review_mutant(name: str, before: str, after: str) -> Path:
    """A pi-review.sh mutant keeps its siblings: the launcher runs
    "$SCRIPT_DIR/pi-impl.sh", so a copy without them would fail for every check
    and be "killed" by a missing file instead of by the mutation."""
    source = repo / "scripts/controller/pi-review.sh"
    variant = controller / name
    if not claim_mutant("scripts/controller/pi-review.sh", variant, directory=True):
        return variant / "pi-review.sh"
    original = source.read_text(encoding="utf-8")
    if original.count(before) != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {original.count(before)}: {before!r}")
    variant.mkdir(parents=True)
    for filename in ("lib.sh", "ctl-templates.py", "pi-impl.sh", "pi-live.py", "opendesign-accounts.py",
                     "continue-empty-completion.md", "review-prompt-rules.md",
                     "implementer-prompt-rules.md", "implementer-yield-block.md", "pi-review-argv"):
        shutil.copy2(repo / "scripts/controller" / filename, variant / filename)
    copy_config(variant)
    # pi-impl.sh refuses to launch without its signal-guard shims beside it.
    shutil.copytree(repo / "scripts/controller/pi-shims", variant / "pi-shims")
    target = variant / "pi-review.sh"
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o755)
    return target


# AGC-47 nested the account alternation one level deeper (inside the non-subscription `else`),
# so the pattern follows the source's indentation. The MUTATION is unchanged: it still swaps the
# two accounts, which is what a reviewer sharing its implementer's account would look like.
pi_review_mutant("pi-review-account-inverted",
       "      volker) review_account=github2 ;;\n      github2) review_account=volker ;;",
       "      volker) review_account=volker ;;\n      github2) review_account=github2 ;;")
pi_review_mutant("pi-review-head-only",
       '  [[ $TREE_SYMHEAD == "$before_symhead" ]] || changed="${changed:+$changed, }head-branch"',
       '  :')
pi_review_mutant("pi-review-index-only",
       '  [[ $TREE_INDEX == "$before_index" ]] || changed="${changed:+$changed, }index-flags"',
       '  :')
pi_review_mutant("pi-review-exclude-only",
       '  [[ $TREE_EXCLUDE == "$before_exclude" ]] || changed="${changed:+$changed, }exclude"',
       '  :')
pi_review_mutant("pi-review-untracked-content-only",
       '  [[ $TREE_UNTRACKED == "$before_untracked" ]] || changed="${changed:+$changed, }untracked-content"',
       '  :')
pi_review_mutant("pi-review-diff-only",
       '  [[ $TREE_DIFF == "$before_diff" ]] || changed="${changed:+$changed, }diff"',
       '  :')
# One definition of the review argv, in its own file: the mutant RE-INTRODUCES
# the tool narrowing that the operator reversed on 2026-12-13, and the suite
# must kill it -- a role is a prompt, never a sandbox (AGC-10).
def pi_review_argv_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/pi-review-argv", variant, directory=True):
        return variant / "pi-review.sh"
    variant.mkdir(parents=True)
    for filename in ("lib.sh", "ctl-templates.py", "pi-impl.sh", "pi-live.py", "opendesign-accounts.py",
                     "continue-empty-completion.md", "pi-review.sh",
                     "review-prompt-rules.md", "implementer-prompt-rules.md",
                     "implementer-yield-block.md"):
        shutil.copy2(repo / "scripts/controller" / filename, variant / filename)
    copy_config(variant)
    shutil.copytree(repo / "scripts/controller/pi-shims", variant / "pi-shims")
    original = (repo / "scripts/controller/pi-review-argv").read_text(encoding="utf-8")
    if original.count(before) != 1:
        raise SystemExit(f"pi-review-argv: expected one mutation target, found {original.count(before)}: {before!r}")
    (variant / "pi-review-argv").write_text(original.replace(before, after, 1), encoding="utf-8")
    return variant / "pi-review.sh"


pi_review_argv_mutant("pi-review-tools-narrowed-again",
                     "--no-extensions\n",
                     "--tools\nread,grep,find,ls\n--no-extensions\n")
def pi_review_lib_mutant(name: str, before: str, after: str) -> Path:
    """A mutant of a helper that now lives in `lib.sh` (moved there by unit 4's
    A4 so every review entry point shares ONE tree recorder).

    The variant directory still needs `pi-review.sh` and its siblings, so the
    same copy list is made; the mutation then applies to the variant's OWN
    `lib.sh`, because the launcher sources the lib from its script directory.
    Addressing `lib.sh` in the repo root would mutate every lane's shared
    helper, which is the opposite of a per-mutant directory."""
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "pi-review.sh"
    variant.mkdir(parents=True)
    for filename in ("pi-review.sh", "lib.sh", "ctl-templates.py", "pi-impl.sh", "pi-live.py", "opendesign-accounts.py",
                     "continue-empty-completion.md", "review-prompt-rules.md",
                     "implementer-prompt-rules.md", "implementer-yield-block.md", "pi-review-argv"):
        shutil.copy2(repo / "scripts/controller" / filename, variant / filename)
    copy_config(variant)
    shutil.copytree(repo / "scripts/controller" / "pi-shims", variant / "pi-shims")
    source = repo / "scripts/controller/lib.sh"
    original = source.read_text(encoding="utf-8")
    if original.count(before) != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {original.count(before)}: {before!r}")
    (variant / "lib.sh").write_text(original.replace(before, after, 1), encoding="utf-8")
    return variant / "pi-review.sh"


pi_review_lib_mutant("pi-review-status-no-uall",
       '  status=$(git -C "$wt" --no-optional-locks status --porcelain=v1 -uall 2>/dev/null) || return 1',
       '  status=$(git -C "$wt" --no-optional-locks status --porcelain=v1 2>/dev/null) || return 1')
pi_review_mutant("pi-review-budget-off",
       '  if (( now_epoch - started_epoch >= review_max_seconds )); then',
       '  if (( 0 )); then')
pi_review_mutant("pi-review-budget-bytes-off",
       '      if [[ $stream_bytes =~ ^[0-9]+$ ]] && (( stream_bytes >= review_max_bytes )); then',
       '      if (( 0 )); then')
pi_review_mutant("pi-review-stale-report-overwrite",
       'if report_path_taken; then\n  echo "the review report already exists',
       'if false; then\n  echo "the review report already exists')
# M1' (r2): the two post-launch write branches must record REVIEW-NO-REPORT in
# the marker before exiting 2, or their `EXIT=0 OUTCOME=SUCCESS` line 1 certifies
# a review whose report was never saved. The mutant drops the `cp` failure
# branch body, so a failed write falls through to exit 0: the test's rc-2 and
# marker assertions both catch it. The sibling branch (the pre-write re-check)
# needs no mutant of its own -- its test asserts rc 2 AND that the racing
# writer's file is untouched, which the same mutation would break -- so this
# suite pays one extra full run for the pair, not two.
pi_review_mutant("pi-review-report-write-failure-silent",
       'if ! cp -- "$CONTROLLER_RUNS_DIR/$name.last.txt" "$review_path"; then',
       'if false; then')
# M1: the report is persisted only for a settled-success class. The mutant keeps
# the old rule (any text in last.txt) and must be killed by the CONTEXT-FULL
# fixture, which carries partial text and a zero pi exit.
pi_review_mutant("pi-review-report-on-any-text",
       'if (( launch_rc == 0 )) && [[ $run_outcome == SUCCESS || $run_outcome == UNCOMMITTED ]] &&',
       'if (( launch_rc == 0 )) && [[ 1 == 1 ]] &&')
# M2: the earlier review's before-state must survive a retried run name. The
# mutant drops the refusal, so the material is re-rendered (and pi-impl then
# refuses), which the byte-identical assertion catches.
pi_review_mutant("pi-review-material-overwrite",
       'if [[ -e $REVIEW_MATERIAL_DIR/before-state.txt || -L $REVIEW_MATERIAL_DIR/before-state.txt ]]; then',
       'if false; then')
# M3: the process group must be VERIFIED before it is signalled. The mutant
# signals the group unconditionally, which the pgid shim makes an ESRCH: the log
# then claims a group stop it never made, and the pid-only message is gone.
pi_review_mutant("pi-review-group-unverified",
       'if [[ $launch_pgid =~ ^[0-9]+$ ]] && (( launch_pgid == launch_pid )); then',
       'if true; then')
# NOTE: the "a launch not confirmed stopped must not be waited on" branch has no
# mutant. Nothing in this suite can construct a child that survives TERM+KILL
# (a KILL to the wrapper's own child always works), so a mutant of it would
# survive on behaviour the suite cannot observe -- a false green, which is worse
# than an uncertified safety valve. The branch is stated in the script header
# and the README instead.
pi_review_mutant("pi-review-foreign-marker",
       'if ! marker_is_ours && [[ $marker_before != absent ]]; then',
       'if false; then')
pi_review_mutant("pi-review-realpath-fallback",
       'review_path=$(realpath -m -- "$report_path") || {',
       'review_path=$(realpath -m -- "$report_path") || review_path=$report_path; false || {')

mutant("scripts/controller/ctl-status.sh", "ctl-status-infra.sh",
       "if (( streak >= 2 || flag_newer == 1 )); then",
       "if (( streak >= 3 || flag_newer == 1 )); then")
mutant("scripts/controller/ctl-status.sh", "ctl-status-flag.sh",
       "${flag_mtime:-0} -gt $pass_epoch", "${flag_mtime:-0} -lt $pass_epoch")
# AGC-31: the two defects the wiring shipped with. Each is judged by
# tests/test-ctl-restart-check.sh through its CTL_RESTART_CHECK_SCRIPT seam.
#   (a) a `while read` without a trailing newline drops the LAST line, so the only
#       eligible route vanished from restart-due's argv;
#   (b) applying a restart relaunched onto the env DEFAULT instead of the decided
#       route, which can return the session to the exhausted account.
mutant("scripts/controller/ctl-restart-check.sh", "ctl-restart-check-drops-agent-dir.sh",
       # AGC-32: a SUBSCRIPTION route is selected by its agent DIRECTORY, so a join that resolves
       # one and does not FORWARD it relaunches onto a different account with no error.
       '[[ -z $launcher_agent_dir ]] || route_exec_args+=(--agent-dir "$launcher_agent_dir")',
       ': # the agent dir was resolved and dropped')
mutant("scripts/controller/route-relaunch.sh", "route-relaunch-drops-agent-dir.sh",
       # The same defect one layer down: the executor is handed the route but not its selector.
       # The anchor is the SPACE form, because that is what production sends -- every caller in
       # this kit passes `--agent-dir PATH` as two words, and a mutant of only the `=` form
       # SURVIVED (measured 2026-12-15): the test kept passing through the arm that was never
       # mutated, which is a kill that proves nothing in the other direction.
       '    --provider|--model|--thinking|--agent-dir)\n'
       '      (($# >= 2)) || fail "$1 needs a value"\n'
       '      route_args+=("$1" "$2"); shift ;;',
       '    --provider|--model|--thinking)\n'
       '      (($# >= 2)) || fail "$1 needs a value"\n'
       '      route_args+=("$1" "$2"); shift ;;')
mutant("scripts/controller/route-resolve.sh", "route-resolve-relative-agent-home.sh",
       # A relative auth_home resolves against the pane's cwd, which selects a DIFFERENT ACCOUNT
       # -- not a broken path. The GUARD is what stops a silent wrong account, so the mutation
       # removes it: any path is accepted.
       r"    /*|'~/'*) ;;",
       r"    *) ;;")
mutant("scripts/controller/route-relaunch.sh", "route-relaunch-hardcoded-quit.sh",
       # AGC-26: the exit verb must be the HARNESS's own. Hard-coding pi's /quit means a
       # claude pane gets a literal string typed at it, and the session never exits.
       'send-keys -t "$pane" "$quit_verb" Enter',
       'send-keys -t "$pane" \'/quit\' Enter')
# AGC-31: the resolver's two load-bearing properties. Each is judged by its own test,
# through the test's own subject seam, so the mutant is the SUBJECT rather than the
# real file.
mutant("scripts/controller/ctl-restart-check.sh", "ctl-restart-check-drop-resolved-tuple.sh",
       # The APPLY branch must hand the executor the tuple the RESOLVER returned. Dropping it
       # (or letting the env default stand in) relaunches onto the account the decision exists
       # to escape -- the very defect AGC-31 corrects.
       '--quit "$launcher_quit" "$role"',
       '"$role"')
mutant("scripts/controller/route-resolve.sh", "route-resolve-guess-provider.sh",
       # The provider token must be the SERVICE plus the account half of the account's declared
       # key_var, never a lowercased variable name: pi does not know every variable name as a
       # provider (measured 2026-12-15: `OPENDESIGN_API_KEY_VOLKER` is `opendesign_volker`,
       # while its lowercased spelling is a provider pi refuses).
       'provider_token=${provider}_$(',
       'provider_token=$(')
# AGC-26 want 2: the helper's two load-bearing properties, each judged by its own test
# through the test's own subject seam.
mutant("scripts/controller/ctl-relaunch-run.py", "ctl-relaunch-run-compact-idle-bar.py",
       # The helper must NOT type into an OWN TURN. `ready` accepts own_turn (harness
       # generating, empty prompt) because that is a session compacting ITSELF; a relaunch
       # EXITS the session, so an own turn is ending work mid-flight.
       'if state_facts["idle"] and not state_facts["draft"] and not state_facts["dialog"]:',
       'if state_facts["ready"]:')
mutant("scripts/controller/ctl-relaunch-run.py", "ctl-relaunch-run-hardcoded-quit.py",
       # The exit verb is the HARNESS's own, read from the marker: /exit for claude, /quit
       # for pi. Hard-coding one types a literal string at the wrong program.
       'tmux("send-keys", "-t", pane, verb, "Enter")',
       'tmux("send-keys", "-t", pane, "/quit", "Enter")')
mutant("scripts/controller/ctl-relaunch-run.py", "ctl-relaunch-run-any-harness-in-any-pane.py",
       # The pane must RUN the harness the marker names. Accepting claude/node/pi
       # indiscriminately is what lets pi's /quit land in a running Claude session
       # (measured 2026-12-15: a pi marker in a claude pane passed the old check).
       'allowed = {"claude": ("claude", "node"), "pi": ("pi",)}.get(harness, ())',
       'allowed = ("claude", "node", "pi")')
# AGC-32: a SUBSCRIPTION account is selected by PI_CODING_AGENT_DIR and by nothing else. A
# launcher that accepts --agent-dir but does not PUT IT IN THE PANE ENVIRONMENT launches the
# API-key dialect with no error anywhere -- the wrong account, silently. Staged through
# wrapper_mutant because pi-ctl-launch.sh derives REPO_ROOT from its OWN PATH and runs
# `git -C "$REPO_ROOT" rev-parse`: a copy sitting flat in `controller/` dies at git discovery
# (measured 2026-12-15, rc=128 "not a git repository"), a kill that proves nothing.
wrapper_mutant("scripts/controller/pi-ctl-launch.sh", "pi-ctl-launch-drops-agent-dir.sh",
       'if [[ -n $route_agent_dir ]]; then controller_env+=("PI_CODING_AGENT_DIR=$route_agent_dir"); fi',
       ': # the selector is accepted and dropped')
# The staged variant is told the REAL repo root through the launcher's path seam
# (PI_CTL_REPO_ROOT). Without it every variant dies at `git -C ... rev-parse` and the kill
# says nothing about the change it carries; see the seam's comment in pi-ctl-launch.sh.
_STAGED_REPO_ROOT = str(repo)
mutant("scripts/controller/ctl-relaunch.py", "ctl-relaunch-arm-not-detached.py",
       # The armed helper must NOT share this caller's session: `ctl relaunch` is normally run
       # from the pane it is about, so a helper in that session dies with the /exit it carries
       # out -- leaving a marker no consumer will ever finish.
       'stdin=subprocess.DEVNULL, start_new_session=True, close_fds=True,',
       'stdin=subprocess.DEVNULL, start_new_session=False, close_fds=True,')
mutant("scripts/controller/ctl-relaunch.py", "ctl-relaunch-claude-preflight-for-pi.py",
       # A pi pane has NO `❯` (Claude's marker), so ctl-compact.py's Claude preflight can
       # never pass it: the mutant sends every harness down that branch, which is exactly
       # how `--harness pi` was un-writable before (measured 2026-12-15).
       'if args.harness == "claude":\n        facts = ctl_compact_markers.preflight(pane)',
       'if True:\n        facts = ctl_compact_markers.preflight(pane)')

mutant("scripts/controller/ctl-restart-check.sh", "ctl-restart-check-drop-last-candidate.sh",
       "while IFS= read -r candidate || [[ -n $candidate ]]; do",
       "while IFS= read -r candidate; do")
mutant("scripts/controller/ctl-restart-check.sh", "ctl-restart-check-apply-any-route.sh",
       # The RESOLVER REFUSAL IS the guard now: the mutant applies the restart anyway, and a
       # relaunch with no route argument lands on the env DEFAULT -- exactly the defect the
       # resolver corrected (measured 2026-12-15: `DUE onto routeB` -> `RELAUNCH %9 assay`).
       '    say "a restart is due for \'$account\' onto route \'$chosen_route\', but this route cannot be resolved to launcher arguments: $resolved"\n'
       '    say "nothing was applied"\n'
       '    exit 4 ;;',
       '    "$relaunch_bin" "$(seam PANE \'%9\')" "$role" || fail "the relaunch failed"\n'
       '    exit 3 ;;')

mutant("scripts/controller/job-check.sh", "job-check-empty-final.sh",
       '    elif not text:', '    elif False:')
mutant("scripts/controller/job-check.sh", "job-check-tool-call-case.sh",
       "text[-600:], re.M | re.I", "text[-600:], re.M")
mutant("scripts/controller/job-check.sh", "job-check-report-path.sh",
       'if [[ $report != /* ]]; then', 'if [[ $report == /* ]]; then')
mutant("scripts/controller/job-check.sh", "job-check-gate-binding.sh",
       "sys.exit(0 if bound and passed else 1)", "sys.exit(0)")
mutant("scripts/controller/job-check.sh", "job-check-gate-final-verdict.sh",
       'passed = final_verdict == "PASS"', 'passed = final_verdict in ("PASS", "FAIL")')
# A1: `--lane` restricts the verdict to that lane; without it any lane's line decides.
# RE-TARGETED 2026-12-18: the BLOCKING 1 shard fix replaced `same_lane` with the
# `lane_forms` split (full lane vs its shard form vs neither), so the old anchor no
# longer existed and the lane reported `expected one mutation target, found 0`.
# The MEANING is unchanged: remove the lane filter entirely, so ANY lane's verdict
# line decides -- which is the defect this mutant exists to prove is caught.
mutant("scripts/controller/job-check.sh", "job-check-gate-lane-binding.sh",
       '        return ""\n\n    full = [(n, v) for (n, v) in verdicts if lane_forms(n) == "full"]',
       '        return ""\n    full = []  # lane filter removed: any lane\'s verdict line decides\n    _unused = (')
# A1: a header naming ANOTHER project dir is not this project's evidence.
mutant("scripts/controller/job-check.sh", "job-check-gate-project-binding.sh",
       'passed = passed and project_state != "other"', 'passed = passed  # project mismatch tolerated')
mutant("scripts/controller/job-check.sh", "job-check-report-head.sh",
       'if (( worktree_exists )) && [[ -n $head_full ]] && ! grep -Fq -- "$head_full" "$report" && ! grep -Fq -- "$head_short" "$report"; then',
       'if False; then')
mutant("scripts/controller/job-check.sh", "job-check-reasoning-end.sh",
       'elif turn_state == "completed" and turn_last_item == "reasoning":', 'elif False:')
mutant("scripts/controller/job-check.sh", "job-check-usage-limit.sh",
       'usage_limited = (\n    (turn_state == "failed" and usage_reset is not None)\n    or (pi_detected and pi_stop_reason == "error" and pi_usage_limited)\n)',
       'usage_limited = False')
mutant("scripts/controller/job-check.sh", "job-check-usage-retry-binding.sh",
       '    elif event_type == "turn.failed":\n        turn_state = "failed"\n        usage_reset = sys.argv[2] or None',
       '    elif event_type == "turn.failed":\n        turn_state = "failed"\n        usage_reset = None')
mutant("scripts/controller/job-check.sh", "job-check-killed-run.sh",
       'elif turn_state != "completed":', 'elif False:')
mutant("scripts/controller/job-check.sh", "job-check-mid-wait-trailing.sh",
       '        if pending_wait:', '        if False:')
mutant("scripts/controller/job-check.sh", "job-check-mid-wait-resolution.sh",
       "            pending_wait = None", "            pending_wait = pending_wait")
mutant("scripts/controller/hx.sh", "hx-identity.sh",
       'if ! controller_host_api_check "$host" >/dev/null; then', 'if false; then')
# The switch lives in lib.sh, sourced from SCRIPT_DIR, so a lib mutant is judged through a
# variant DIRECTORY holding the caller and the mutated library (the same shape as
# gate_with_lib_mutant). Two defects that the old `-n` test had: OFF read as ON, and any
# non-empty value (including `0`) read as ON.
def remote_gate_with_lib_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "remote-gate.sh"
    variant.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "scripts/controller/remote-gate.sh", variant / "remote-gate.sh")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "remote-gate.sh"


def hx_with_lib_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "hx.sh"
    variant.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "scripts/controller/hx.sh", variant / "hx.sh")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "hx.sh"


_SWITCH_OFF = "    ''|0|false|no|off) printf 'off\\n'; return 0 ;;"
remote_gate_with_lib_mutant("remote-gate-lib-provider-switch-inverted", _SWITCH_OFF,
                            "    ''|0|false|no|off) printf 'on\\n'; return 0 ;;")
# The exact defect the vocabulary prevents: `0`/`false` read as ON by a non-empty test.
remote_gate_with_lib_mutant("remote-gate-lib-provider-switch-nonempty", _SWITCH_OFF,
                            "    ''|0|false|no|off) if [[ -n ${!key-} ]]; then printf 'on\\n'; return 0; fi; printf 'off\\n'; return 0 ;;")
hx_with_lib_mutant("hx-lib-provider-switch-inverted", _SWITCH_OFF,
                   "    ''|0|false|no|off) printf 'on\\n'; return 0 ;;")
mutant("scripts/controller/release-from-wt.sh", "release-archive.sh",
       'if [[ $archive_mode == auto && $branch == rel-* ]] || [[ $archive_mode == on ]]; then',
       'if [[ $archive_mode == off ]]; then')
mutant("scripts/controller/release-from-wt.sh", "release-clean.sh",
       'if [[ -n $(git -C "$worktree" status --porcelain 2>/dev/null) ]]; then', 'if false; then')
mutant("scripts/controller/push-image.sh", "push-image-status.sh",
       'for rc in "${statuses[@]}"; do (( rc == 0 )) || exit 1; done', ': # deliberately ignore pipeline exit statuses')

# skills-sync.sh: five ways the ownership/staleness contract can be weakened.
# Each turns a state the script must tell apart into its neighbour: a foreign
# stamp becomes ours, a local edit is clobbered, a stale source reads as
# current, a dangling link is adopted as absent, and `check` stops being able to
# fail.
mutant("scripts/controller/skills-sync.sh", "skills-stamp-ownership.sh",
       '[[ $tool == "$OWNER" ]] || { printf \'unmanaged\\n\'; return 0; }',
       '[[ -n $tool ]] || { printf \'unmanaged\\n\'; return 0; }')
mutant("scripts/controller/skills-sync.sh", "skills-modified-clobber.sh",
       'if ((overwrite_modified)); then', 'if true; then')
mutant("scripts/controller/skills-sync.sh", "skills-stale-detection.sh",
       '[[ $stamped == "$want" ]] || { printf \'stale\\n\'; return 0; }',
       ': # a moved source reads as current')
# A DANGLING symlink must not read as `absent`: that branch is the one that
# calls install_one, which rm -rf's and recreates the directory. Losing the
# `-L` half turns "refuse an unmanaged link" into "replace it".
mutant("scripts/controller/skills-sync.sh", "skills-dangling-symlink.sh",
       'if [[ ! -e $dest && ! -L $dest ]]; then', 'if [[ ! -e $dest ]]; then')
# `--help` dropping the header's own facts: a fixed `sed -n '3,14p'` range lost
# the first description line (and would lose more as the header grows).
mutant("scripts/controller/skills-sync.sh", "skills-usage-range.sh",
       'usage() { awk \'NR>1 && /^#/ { sub(/^# ?/, ""); print; next } NR>1 { exit }\' "${BASH_SOURCE[0]}"; }',
       'usage() { sed -n \'3,14p\' "${BASH_SOURCE[0]}" | sed \'s/^# \\{0,1\\}//\'; }')
# Reviewer additions: `--dest` arity (the test helper puts it last, which hid
# `--dest DIR --dry-run` being rejected), a failed copy reported as success, and
# a write below a `synced` directory.
mutant("scripts/controller/skills-sync.sh", "skills-dest-arity.sh",
       '[[ $# -ge 1 && $1 != -* ]] ||', '[[ $# == 1 ]] ||')
mutant("scripts/controller/skills-sync.sh", "skills-install-failure.sh",
       'echo "ERROR cannot stage $name in $base" >&2; failed=1; return 1',
       'echo "ERROR cannot stage $name in $base" >&2; return 1')
mutant("scripts/controller/skills-sync.sh", "skills-synced-guard.sh",
       '      */synced/*)', '      */synced-never/*)')
# `--dry-run` that writes anyway (only visible on a tree that needs work).
mutant("scripts/controller/skills-sync.sh", "skills-dry-run-writes.sh",
       '  if ((dry_run)); then\n    printf \'would', '  if ((dry_run > 5)); then\n    printf \'would')
mutant("scripts/controller/skills-sync.sh", "skills-check-exit.sh",
       '  check) ((failed)) && { echo "FAIL $failed target(s) are not current" >&2; exit 1; }; exit 0 ;;',
       '  check) exit 0 ;;')

shutil.copy2(repo / "scripts/controller/lib.sh", root / "mutants/scripts/controller/lib.sh")
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-threshold.sh",
       'if (( consec_infra >= MAX_CONSEC_INFRA )); then',
       'if (( consec_infra > MAX_CONSEC_INFRA )); then', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-fallback.sh",
       "write_auto_pause || { log 'pause metadata write failed; touching empty flag'; touch \"$BASE/host-sat-queue.disabled.$HOST\"; }",
       "write_auto_pause || log 'metadata write failed'", runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-probe.sh",
       '[[ -n $nproc && -n $load1 && -n $memsome && -n $iofull && -n $memavail && -n $swapused && -n $oomkill && -n $rootfree ]] || {',
       '[[ -n $nproc ]] || {', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-stop-alias.sh",
       'if ! controller_host_scalar "$host" guard >/dev/null; then',
       'if false; then', runner)
# CTL-12: the remote-gate cache. The observable defects: a publish that rewrites
# the cache file in place (a reader can see a half-written tool), a copy trusted
# by name instead of verified by content, a refresh lock that is not held, an
# ABSENCE reported as a refresh failure (the two refusals collapse again), and an
# unrecorded identity (a reader cannot know which revision ran).
#
# The per-invocation staging NAME is deliberately not mutated into a shared name:
# the serialised refresh lock already makes two stagers mutually exclusive inside
# one cache dir, so such a mutant is equivalent on observable behaviour and could
# not be killed honestly. The unique name is still required (a crashed invocation
# must not leave a file another one publishes), which the leftover-staging case
# checks.
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-inplace-publish.sh",
       'if ! mv -f -T -- "$stage" "$published" 2>/dev/null; then',
       'if ! cp -- "$stage" "$published" 2>/dev/null; then', runner)
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-name-only-validity.sh",
       'published_is_valid() {',
       'published_is_valid() {\n  [[ -s $1 ]] && return 0', runner)
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-stray-repo.sh",
       'repo=${REMOTE_GATE_REPO:-}',
       'repo=${repo:-${REMOTE_GATE_REPO:-}}', runner)
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-lock-ignored.sh",
       'if ! flock -w "$lock_wait" "$refresh_fd"; then',
       'if false; then', runner)
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-absent-as-refresh.sh",
       '  absent_refusal "$commit"',
       '  refresh_refusal "cannot read blob $commit:$tool from $repo"', runner)
mutant("scripts/netcup/runner/remote-gate-cache.sh", "remote-gate-cache-identity-missing.sh",
       "  printf 'cache=%s\\nref=%s\\ncommit=%s\\nidentity=blob:%s\\n' \\\n    \"$published\" \"$ref\" \"$commit\" \"$blob\"",
       "  printf 'cache=%s\\nref=%s\\ncommit=%s\\n' \\\n    \"$published\" \"$ref\" \"$commit\"", runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-start-config.sh",
       'host_text=$(queue_hosts) || exit 2', "host_text=$(queue_hosts) || host_text=''", runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-stop-config.sh",
       'host_text=$(controller_host_list) || exit 2', "host_text=$(controller_host_list) || host_text=''", runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-controller-lib.sh",
       'if [[ -f $REPO_ROOT/scripts/controller/lib.sh ]]; then', 'if [[ -f $SCRIPT_DIR/lib.sh ]]; then', runner)

# CTL-19: a name with no `.done` is only RUNNING when the owner record says so.
mutant("scripts/controller/job-check.sh", "job-check-dead-owner-running.sh",
       '  if [[ -n $dead_reason ]]; then',
       '  if false; then')
mutant("scripts/controller/job-check.sh", "job-check-owner-pid-alive-only.sh",
       '      if [[ $owner_ticks =~ ^[0-9]+$ && $live_ticks =~ ^[0-9]+$ && $owner_ticks != "$live_ticks" ]]; then',
       '      if false; then')
mutant("scripts/controller/job-check.sh", "job-check-owner-boot.sh",
       '    if [[ -n $owner_boot && -n $current_boot && $owner_boot != "$current_boot" ]]; then',
       '    if false; then')
mutant("scripts/controller/job-check.sh", "job-check-owner-liveness.sh",
       '    elif [[ ! -e /proc/$owner_pid ]] && ! kill -0 "$owner_pid" 2>/dev/null; then',
       '    elif false; then')
mutant("scripts/controller/job-check.sh", "job-check-run-traversal.sh",
       '[[ $run =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $run != *..* ]] || { echo "invalid run name" >&2; exit 2; }',
       ': # removed run-name traversal guard')
# A name that no wrapper ever owned is a distinct state, and the line says so
# instead of borrowing RUNNING's claim about a process.
mutant("scripts/controller/job-check.sh", "job-check-missing-done-owner-record.sh",
       "      printf 'owner record: none (%s absent",
       "      : printf 'owner record: none (%s absent")
# CTL-19: the Codex wrapper owns its run name and states its outcome on every
# exit path, including a resume whose child fails.
mutant("scripts/controller/codex-impl.sh", "codex-run-name-claim.sh",
       'controller_run_claim "$name" || exit 2',
       ': # name ownership not claimed')
mutant("scripts/controller/codex-impl.sh", "codex-resume-stale-marker.sh",
       '  rm -f -- "$out/$name.done" "$out/$name.last.txt"\n  codex_launched=1',
       '  codex_launched=1')
mutant("scripts/controller/codex-impl.sh", "codex-resume-stale-last-text.sh",
       'rm -f -- "$out/$name.done" "$out/$name.last.txt"',
       'rm -f -- "$out/$name.done"')
mutant("scripts/controller/codex-impl.sh", "codex-finish-stale-last-text.sh",
       '  if (( codex_launched == 1 )); then\n'
       '    codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"\n'
       '    if [[ ! -e $out/$name.done ]]; then',
       '  if (( codex_launched == 1 )); then\n'
       '    if [[ ! -e $out/$name.done ]]; then')
mutant("scripts/controller/codex-impl.sh", "codex-term-trap.sh",
       "trap 'exit 143' TERM", ': # TERM does not run codex_finish')
mutant("scripts/controller/codex-impl.sh", "codex-effort-vocabulary.sh",
       'case $effort in\n  minimal|low|medium|high|xhigh|max) ;;\n  *)\n    echo \'CODEX_EFFORT must be one of minimal, low, medium, high, xhigh, max\' >&2\n    exit 2\n    ;;\nesac',
       ': # CODEX_EFFORT vocabulary is not validated')
# CTL-14 (blocker 2): the Codex child inherits the wrapper's ownership
# descriptor, and a SIGKILLed wrapper then strands its run name while the agent
# (or a daemon the agent left) keeps the flock. Both launch paths must close it.
def codex_wrapper_with_lib_mutant(name: str, before: str, after: str) -> Path:
    """A codex-impl.sh mutant with its own lib.sh copy: the wrapper sources
    lib.sh from its own directory, so a lib mutation must ship beside it or the
    real library is loaded and the mutation is never exercised."""
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "codex-impl.sh"
    variant.mkdir(parents=True, exist_ok=True)
    for sibling in ("codex-impl.sh", "lib.sh", "ctl-templates.py", "opendesign-accounts.py", "opendesign-models.py"):
        source = repo / "scripts/controller" / sibling
        if source.is_file():
            shutil.copy2(source, variant / sibling)
    shutil.copy2(repo / "scripts/controller/continue-empty-completion.md", variant / "continue-empty-completion.md")
    shutil.copy2(repo / "scripts/controller/implementer-prompt-rules.md", variant / "implementer-prompt-rules.md")
    shutil.copy2(repo / "scripts/controller/implementer-yield-block.md", variant / "implementer-yield-block.md")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "codex-impl.sh"


codex_wrapper_with_lib_mutant(
    "codex-run-name-child-close",
    '  eval "exec $fd>&-" 2>/dev/null || :\n  return 0\n}\n\ncontroller_run_owner_pid',
    '  :\n  return 0\n}\n\ncontroller_run_owner_pid',
)
# CTL-22: EVERY Codex exec site closes the ownership descriptor, and the resume
# and auto-resume sites are the ROUTINE ones. A shared-function mutant (the
# `codex-run-name-child-close` lib mutant) cannot tell the three call sites
# apart, so one mutant per site: deleting the call on that line alone must make
# its own SIGKILL case fail.
mutant("scripts/controller/codex-impl.sh", "codex-newlaunch-child-close.sh",
       '  if (controller_close_ownership_fds && \\\n'
       '    nice codex exec -C "$worktree"',
       '  if (\\\n'
       '    nice codex exec -C "$worktree"')
mutant("scripts/controller/codex-impl.sh", "codex-resume-child-close.sh",
       '  if (cd -- "$worktree" && controller_close_ownership_fds && \\\n'
       '    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\\"$effort\\"" \\\n'
       '    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$session_id"',
       '  if (cd -- "$worktree" && \\\n'
       '    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\\"$effort\\"" \\\n'
       '    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$session_id"')
mutant("scripts/controller/codex-impl.sh", "codex-autoresume-child-close.sh",
       '  if (cd -- "$worktree" && controller_close_ownership_fds && \\\n'
       '    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\\"$effort\\"" \\\n'
       '    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$thread_id"',
       '  if (cd -- "$worktree" && \\\n'
       '    nice codex exec resume -m "$model" "${project_doc_args[@]}" -c "model_reasoning_effort=\\"$effort\\"" \\\n'
       '    "${codex_exec_flags[@]}" --skip-git-repo-check --json "$thread_id"')
mutant("scripts/controller/job-check.sh", "job-check-report-litter.sh",
       "stray=$(git -C \"$worktree\" status --short --ignored 2>/dev/null | grep -E '^\\?\\? (reports|scripts/.*/reports)/' | head -2 || true)",
       "stray='' ")
mutant("scripts/controller/job-check.sh", "job-check-merge-trailer.sh",
       'commits=$(git -C "$worktree" rev-list "$base..HEAD" 2>/dev/null)',
       'commits=$(git -C "$worktree" rev-list --no-merges "$base..HEAD" 2>/dev/null)')
mutant("scripts/controller/job-check.sh", "job-check-any-claude-trailer.sh",
       'Claude [A-Za-z0-9. ]+', 'Claude NEVER')
# AGC-53 replaced job-check's route `case` with a delegation to `review_trailer`, so the mutant
# targets the new route LIST instead of the old label line. Its MEANING is unchanged: a pinned
# deepseek route (`deepseek-volker`, `deepseek-github2`) must be audited, and a mutant that drops
# it sends those runs to `unknown route`, which is what the witness has to catch.
mutant("scripts/controller/job-check.sh", "job-check-deepseek-pinned-routes.sh",
       '    luna|sol|claude|deepseek|deepseek-volker|deepseek-github2|deepseek-pi|deepseek-pi-volker|deepseek-pi-github2|opencode)',
       '    luna|sol|claude|deepseek|deepseek-pi|opencode)')
account_helper_mutant(
    "codex-deepseek-catalog-safety",
    'not isinstance(model, dict) or model.get("tool_mode") is not None',
    'False',
)
mutant("scripts/controller/codex-impl.sh", "codex-pinned-route-fallback.sh",
       'start "$od_account" "$catalog" >/dev/null || exit $?',
       'start auto "$volker_catalog" "$github2_catalog" >/dev/null || exit $?')
mutant("scripts/controller/codex-impl.sh", "codex-manual-resume-account.sh",
       'od_start_kind=resume', 'od_start_kind=auto-resume')
mutant("scripts/controller/codex-impl.sh", "codex-bookkeeping-exit-overwrite.sh",
       '    bookkeeping_rc=$?', '    bookkeeping_rc=$?\n    rc=$bookkeeping_rc')
mutant("scripts/controller/codex-impl.sh", "codex-route-sidecar-unpinned.sh",
       'route_record=deepseek-$od_account', 'route_record=deepseek')
mutant("scripts/controller/codex-impl.sh", "codex-unknown-route-fallback.sh",
       '*) echo "unknown CODEX_ROUTE=$route" >&2; exit 2 ;;',
       '*) route=luna; route_home=${CODEX_HOME_LUNA:-"$HOME/.codex"}; default_model=gpt-6-luna; default_effort=xhigh; auto_default=0 ;;')
mutant("scripts/controller/codex-impl.sh", "codex-pinned-route-effort.sh",
       '  deepseek-volker|deepseek-github2)\n'
       '    od_account=${route#deepseek-}\n'
       '    route_record=$route\n'
       '    od_start_kind=pinned\n'
       '    default_model=${CODEX_OPENDESIGN_MODEL:?CODEX_OPENDESIGN_MODEL is not set: it comes from scripts/controller/.env.controller (the Open Design route model id)}\n'
       '    default_effort=high',
       '  deepseek-volker|deepseek-github2)\n'
       '    od_account=${route#deepseek-}\n'
       '    route_record=$route\n'
       '    od_start_kind=pinned\n'
       '    default_model=${CODEX_OPENDESIGN_MODEL:?CODEX_OPENDESIGN_MODEL is not set: it comes from scripts/controller/.env.controller (the Open Design route model id)}\n'
       '    default_effort=max')
mutant("scripts/controller/.env.controller", "opencode-default-provider.sh",
       'OPENCODE_PROVIDER=opendesign_github2', 'OPENCODE_PROVIDER=opendesign')
# A3/CTL-37: without the claim, a second launch truncates a live run's records under the
# same name. The witness holds the lock and requires the refusal to leave the stream intact.
mutant("scripts/controller/h-opencode-job.sh", "opencode-name-unclaimed.sh",
       'controller_run_claim "$name" || exit 2', ': # name never claimed')
mutant("scripts/controller/README.md", "README-home-override-route.md",
       '`CODEX_HOME_OVERRIDE` wins on Luna and an explicit `CODEX_ROUTE=sol`',
       '`CODEX_HOME_OVERRIDE` is honoured on every route.')
mutant("scripts/controller/rules.md", "RULES-stale-last-text.md",
       'Every Codex exec path derives `.last.txt` from that invocation\'s stream on\n   normal and signal exits; verify the result from git before publication.',
       'A\n   resumed Codex run\'s `.last.txt` may be stale: verify its result from git.')
mutant("scripts/controller/codex-impl.sh", "codex-autoresume-bound.sh",
       'while (( auto_count < auto_limit )) && reasoning_end',
       'while (( auto_count <= auto_limit )) && reasoning_end')
mutant("scripts/controller/codex-impl.sh", "codex-project-doc-budget.sh",
       'project_doc_args=(-c "$project_doc_key=$project_doc_bytes")', 'project_doc_args=()')
mutant("scripts/controller/codex-impl.sh", "codex-project-doc-guard.sh",
       '    *"$project_doc_key"*) return 0 ;;', '    *) return 0 ;;')
mutant("scripts/controller/codex-impl.sh", "codex-autoresume-attempt-stream.sh",
       '  # The whole invocation stream is the source of truth. A failed or empty later\n'
       '  # attempt must not erase a completed agent message that this invocation\'s\n'
       '  # primary child (or an earlier continuation) already produced.\n'
       '  codex_extract_last_text "$out/$name.jsonl" "$out/$name.last.txt"',
       '  codex_extract_last_text "$attempt_stream" "$out/$name.last.txt"')
mutant("scripts/controller/codex-impl.sh", "codex-autoresume-limit-validation.sh",
       'raise SystemExit(0 if value <= 2147483647 else 1)', 'raise SystemExit(0)')
mutant("scripts/controller/codex-impl.sh", "codex-stale-run-markers.sh",
       '  if (( ${#existing[@]} > 0 )); then\n    if [[ ${CONTROLLER_RUN_FORCE:?CONTROLLER_RUN_FORCE is not set: it comes from scripts/controller/.env.controller (0 refuses a name with evidence, 1 replaces one)} != 1 ]]; then',
       '  if (( ${#existing[@]} > 0 )); then\n    if false; then')
mutant("scripts/controller/codex-impl.sh", "codex-stale-run-resume-mode.sh",
       'if [[ $mode == new ]]; then\n  existing=()',
       'if true; then\n  existing=()')
mutant("scripts/controller/job-check.sh", "job-check-any-sol-trailer.sh",
       '|gpt-6-sol|', '|')
# AGC-53: the sol route is now audited by the common `trailer_mode=single` assignment that every
# single-trailer route shares, so the old per-label line is gone. The MEANING is preserved --
# a single-trailer route must be AUDITED, not skipped -- by turning that assignment into `none`,
# which makes every such route stop carrying a required trailer.
mutant("scripts/controller/job-check.sh", "job-check-sol-route-trailer.sh",
       '      trailer=$(review_trailer "$audit_route") || { echo "no trailer for route \'$audit_route\'" >&2; exit 2; }\n      trailer_mode=single',
       '      trailer=$(review_trailer "$audit_route") || { echo "no trailer for route \'$audit_route\'" >&2; exit 2; }\n      trailer_mode=none')
mutant("scripts/controller/job-check.sh", "job-check-any-multi-trailer.sh",
       'if (( count == 0 )); then', 'if (( count != 1 )); then')
mutant("scripts/controller/job-check.sh", "job-check-usage-limit-message-flags.sh",
       'if not usage_limited:', 'if True:')
mutant("scripts/controller/job-check.sh", "job-check-reattach-evidence.sh",
       'if reattach_ok:', 'if False:')
# Unit 4's A4 (step 2): the review adjudication helpers, judged by
# tests/test-review-adjudication.sh through LIB_SCRIPT. Each mutant must be
# killed by a NAMED assertion in that test, not by a crash.
# (1) Every commit reads as FOREIGN, so a reviewer's own easy fix is branded a
# defect -- the exact false RED this split exists to prevent.
mutant("scripts/controller/lib.sh", "review-adjudication-foreign-any-trailer.sh",
       '    [[ $body == *"$trailer"* ]] || printf \'%s\\n\' "$sha"',
       '    printf \'%s\\n\' "$sha"')
# (2) The verdict OVERWRITES the marker instead of being appended beside the
# wrapper's own line, so the run's outcome class is destroyed.
mutant("scripts/controller/lib.sh", "review-adjudication-verdict-overwrites.sh",
       '  if marker_is_ours; then\n    printf \'%s\\n\' "$word" >> "$marker_path" || return 2',
       '  if marker_is_ours; then\n    printf \'%s\\n\' "$word" > "$marker_path" || return 2')
# Step 3: `review_adjudicate` is the one adjudicator the Codex and Claude review
# wrappers call instead of `exec`ing their child. A mutant that lets an unsettled
# or report-less review read CLEAN is the defect this whole unit exists to close.
# CTL-146 read that pin the other way round: keeping NO-REPORT in this list made
# a review WITH complete text on disk exit 6 and write no verdict at all, so the
# mutant now REINTRODUCES the class into the failure list -- restoring exactly the
# false failure -- while the text-less sibling is caught by REVIEW-NO-REPORT.
mutant("scripts/controller/lib.sh", "review-adjudicate-no-report-class-fails.sh",
       "    CONTEXT-FULL | TOOL-CALL-NO-TEXT | INCOMPLETE | ERROR | \\",
       "    CONTEXT-FULL | TOOL-CALL-NO-TEXT | NO-REPORT | INCOMPLETE | ERROR | \\")
# CTL-146's text test must ask for NON-EMPTY text. `-e` (exists) survived the
# whole suite until an empty-last.txt case was added: pi writes empty or
# whitespace-only text for a message cut off by its context window, so a review
# that said nothing would have been certified with a zero exit. Measured
# 2026-12-23 -- the first fixture could not distinguish the cases.
mutant("scripts/controller/lib.sh", "review-adjudicate-s-is-not-e.sh",
       '      if [[ ! -s ${CONTROLLER_RUNS_DIR:-}/$(basename -- "$marker_file" .done).last.txt ]]; then',
       '      if [[ ! -e ${CONTROLLER_RUNS_DIR:-}/$(basename -- "$marker_file" .done).last.txt ]]; then')
# The route -> trailer mapping must stay in ONE place. A wrapper's private copy
# (which both wrappers had, while claiming to read job-check.sh's) drifts silently
# because only job-check's was exercised; this mutant drifts the shared helper.
mutant("scripts/controller/lib.sh", "review-trailer-drift.sh",
       "    sol) printf 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>' ;;",
       "    sol) printf 'Co-Authored-By: Codex gpt-6-sol <noreply@openai.com>' ;;\n    claude) printf 'Co-Authored-By: Claude <noreply@anthropic.com>' ;;")
# The foreign-commit branch must actually RED the run; a mutant that drops it
# lets an untrailered commit be reported as an allowed fix.
mutant("scripts/controller/lib.sh", "review-adjudicate-no-foreign.sh",
       "    if [[ -z $foreign ]] && [[ -n $trailer_line ]] && [[ -n $added ]]; then",
       "    if [[ -n $trailer_line ]] && [[ -n $added ]]; then")
# Step 5: REVIEW-FIXED-TREE must NOT be a red word. A mutant that adds it to the
# red list brands every legitimate easy-fix review as a failure.
# A review that CANNOT be adjudicated must say so, never pass by silence.
# The three CONSUMERS must each report the skip. A reader that hides it leaves an
# unverified review reading as a clean run -- the same silence, one layer down.
mutant("scripts/controller/job-check.sh", "job-check-adjudication-skip-silent.sh",
       """  if grep -qF -- 'ADJUDICATION-SKIPPED' "$done_file"; then
    echo "ADJUDICATION-SKIPPED: the review could not be adjudicated (the reviewed path is not a git checkout); its tree is unverified (see $done_file)"
  fi""",
       "  :")
mutant("scripts/controller/ctl-status.sh", "ctl-status-adjudication-skip-silent.sh",
       '  grep -qF -- \'ADJUDICATION-SKIPPED\' "$marker" && note_words="${note_words:+$note_words }ADJUDICATION-SKIPPED"',
       '  :')
mutant("scripts/controller/job-status.sh", "job-status-adjudication-skip-silent.sh",
       '    if any("ADJUDICATION-SKIPPED" in line for line in marker):\n        status = f"{status} (not adjudicated: the reviewed path is not a git checkout)"',
       '    if False:\n        status = f"{status} (not adjudicated: the reviewed path is not a git checkout)"')
wrapper_mutant("scripts/controller/h-codex-review.sh", "review-adjudication-skip-silent.sh",
       '''  echo "h-codex-review: $worktree is not a git checkout, so the review cannot be adjudicated; the launch proceeds and the run is marked ADJUDICATION-SKIPPED" >&2
fi''',
       '''  :
fi''')
# AGC-30 #4: the review OWNER's receipt, not the child's `.done`, says when a
# review is over. The child writes `.done` the moment the reviewer settles, but
# the wrapper adjudicates after that, so each READER must consult the receipt
# FIRST -- a reader that checks `.done` first reports FINISHED for exactly the
# window the receipt exists to cover. And the writer must CLAIM the receipt
# before the launch, or the window has no marker in it at all.
mutant("scripts/controller/job-status.sh", "job-status-receipt-after-done.sh",
       """    receipt = runs_dir / f"{name}.review"
    receipt_kind = receipt_kinds[name]
    if receipt_kind == "receipt":
        state, what = receipt_state(receipt)
        print(receipt_line(name, state, what))
        continue
    if receipt_kind != "absent":
        print(
            f"{name}: REVIEW-RECEIPT-ANOMALY ({receipt} exists as {receipt_kind}, "
            "not a regular receipt; adjudication state cannot be read)"
        )
        continue""",
       """    if (runs_dir / f"{name}.done").is_file():
        print(finished_line(name))
        continue
    receipt = runs_dir / f"{name}.review"
    receipt_kind = receipt_kinds[name]
    if receipt_kind == "receipt":
        state, what = receipt_state(receipt)
        print(receipt_line(name, state, what))
        continue
    if receipt_kind != "absent":
        print(
            f"{name}: REVIEW-RECEIPT-ANOMALY ({receipt} exists as {receipt_kind}, "
            "not a regular receipt; adjudication state cannot be read)"
        )
        continue""")
# AGC-48 made this read the CONFIGURED runs dir (`$runs_dir`) instead of the home default, so the
# pattern follows. The MEANING is unchanged: a receipt must be read even when a `.done` exists.
mutant("scripts/controller/ctl-status.sh", "ctl-status-receipt-after-done.sh",
       """    receipt_path=$runs_dir/$name.review""",
       """    if [[ -f $runs_dir/$name.done ]]; then continue; fi
    receipt_path=$runs_dir/$name.review""")
mutant("scripts/controller/job-check.sh", "job-check-receipt-silent.sh",
       """  receipt)
    echo "REVIEW-NOT-ADJUDICATED: the review owner has not published a verdict ($receipt_file: $(review_receipt_state "$receipt_file")); $(head -n 1 "$done_file" 2>/dev/null || echo 'no .done yet') is the CHILD's record, not the review's"
    red=1
    ;;""",
       """  receipt) ;;""")
wrapper_mutant("scripts/controller/h-pi-review.sh", "review-receipt-never-claimed.sh",
       'receipt=$(review_receipt_path "$CONTROLLER_RUNS_DIR" "$name")',
       'receipt=')
mutant("scripts/controller/job-check.sh", "job-check-fixed-tree-red.sh",
       "  for verdict in REVIEW-MODIFIED-TREE REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED; do\n    grep -qF -- \"$verdict\" \"$done_file\" && review_verdict=$verdict",
       "  for verdict in REVIEW-MODIFIED-TREE REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED REVIEW-FIXED-TREE; do\n    grep -qF -- \"$verdict\" \"$done_file\" && review_verdict=$verdict")
mutant("scripts/controller/ctl-status.sh", "ctl-status-fixed-tree-red.sh",
       "  for candidate in REVIEW-MODIFIED-TREE REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED; do",
       "  for candidate in REVIEW-MODIFIED-TREE REVIEW-BUDGET REVIEW-NO-REPORT REVIEW-NOT-SETTLED REVIEW-FIXED-TREE; do")
mutant("scripts/controller/lib.sh", "usage-retry-time-only-lib.sh",
       'r"[A-Za-z]{3,9}\\s+\\d{1,2}(?:st|nd|rd|th)?,\\s+\\d{4}\\s+\\d{1,2}:\\d{2}(?:\\s*[AP]M)?"',
       'r"NEVER_MATCH_A_DATED_RETRY"')
mutant("scripts/controller/lib.sh", "usage-retry-insufficient-balance.sh",
       'if current.get("code") == "insufficient_balance":', 'if False:')
# An explicit caller value must survive the config load. The guard that enforces it
# moved INTO the loader when config was centralised (`controller_apply_config_file`
# refuses to replace a value the caller exported), so the mutant moves with it. The
# old target -- a save/restore in `controller_init` -- became unreachable the moment
# the loader took over, and mutating unreachable code is a SURVIVOR that proves
# nothing: it was found surviving in the registered lane and the target was removed.
mutant("scripts/controller/lib.sh", "controller-run-dir-override.sh",
       '  [[ -v $key && -n ${!key-} && $seen_keys != *" $key "* ]] || return 0   # not caller-owned',
       '  return 0   # dead: never caller-owned, so the caller value is overwritten')
mutant("scripts/controller/lib.sh", "controller-config-skip-statement-lines.sh",
       '    if [[ $REPLY == unsupported ]]; then',
       '    if false; then')
mutant("scripts/controller/lib.sh", "controller-config-keep-bad-expansion.sh",
       '      if (( expansion_rc != 0 )); then',
       '      if false; then')
mutant("scripts/controller/lib.sh", "controller-config-literal-ansi-c.sh",
       '      ansi_c=1',
       '      ansi_c=0')
mutant("scripts/controller/lib.sh", "controller-config-swallow-host-refusal.sh",
       '    controller_apply_config_file "$host_file" 1 || return 2',
       '    controller_apply_config_file "$host_file" 1 || true')
# Step 6 (2026-12-29): the host-configuration source default is `toml` since the
# canary passed, with `AGCTL_CONTROLLER_CONFIG_LEGACY=1` as the documented rollback.
# A mutant restoring the pre-flip default, or dropping the rollback, must be killed
# by the default-source witnesses in test-controller-config.sh.
mutant("scripts/controller/lib.sh", "controller-config-source-default-legacy.sh",
       '  if [[ -z $source ]]; then\n    source=toml\n  fi',
       '  if [[ -z $source ]]; then\n    source=legacy\n  fi')
mutant("scripts/controller/lib.sh", "controller-config-source-drop-legacy-override.sh",
       '  if [[ ${AGCTL_CONTROLLER_CONFIG_LEGACY-} == 1 ]]; then\n    source=legacy\n  fi\n',
       '')
# AGC-30 finding 9. Each of these restores one measured defect, so a surviving
# mutant means the witnesses beside test-controller-config.sh do not bind that
# half of the fix.
mutant("scripts/controller/lib.sh", "controller-config-expand-single-quoted.sh",
       '    if [[ -n $value ]] && (( ! single_quoted )); then',
       '    if [[ -n $value ]]; then')
mutant("scripts/controller/lib.sh", "controller-config-eval-no-subshell.sh",
       '        expanded=$(eval "inner=\\"$value\\"" && printf \'%s\' "$inner") 2>"$error_file" \\\n          || expansion_rc=$?',
       '        expanded=$(eval "printf \'%s\' \\"$value\\"") 2>"$error_file" || expansion_rc=$?')
mutant("scripts/controller/lib.sh", "controller-config-expand-without-grammar.sh",
       '    (( single_quoted )) || controller_config_value_is_expandable "$value" "$file" "$line_no" "$key" \\\n      || return 1',
       '    (( 1 )) || controller_config_value_is_expandable "$value" "$file" "$line_no" "$key" \\\n      || return 1')
mutant("scripts/controller/resume-usage-limited.sh", "resume-usage-detection.sh",
       'if ! reset_time=$(usage_retry_text "$run_file" "$runs_dir/$run.err"); then continue; fi',
       'reset_time=unknown')
mutant("scripts/controller/resume-usage-limited.sh", "resume-future-retry.sh",
       "    if (( reset_epoch > now_epoch )); then", "    if false; then")
mutant("scripts/controller/resume-usage-limited.sh", "resume-skip-list.sh",
       'if is_skipped "$run"; then', 'if false; then')
mutant("scripts/controller/resume-usage-limited.sh", "resume-route-sidecar.sh",
       'if [[ ! -f $runs_dir/$run.route ]]; then', 'if false; then')
mutant("scripts/controller/resume-usage-limited.sh", "resume-route-value.sh",
       'case $route in sol|luna|deepseek|deepseek-volker|deepseek-github2) ;; *) echo "SKIP $run (invalid route sidecar)"; continue ;; esac',
       'case $route in *) ;; esac')
mutant("scripts/controller/resume-usage-limited.sh", "resume-sol-route.sh",
       'case $route in sol|luna|deepseek|deepseek-volker|deepseek-github2) ;; *) echo "SKIP $run (invalid route sidecar)"; continue ;; esac',
       'case $route in luna|deepseek|deepseek-volker|deepseek-github2) ;; *) echo "SKIP $run (invalid route sidecar)"; continue ;; esac')
mutant("scripts/controller/resume-usage-limited.sh", "resume-max-age-validation.sh",
       "if [[ ! $max_age =~ ^[0-9]+$ ]] || (( max_age <= 0 )); then",
       'if false; then')
mutant("scripts/controller/resume-usage-limited.sh", "resume-excluded-prefixes.sh",
       'if prefix=$(excluded_prefix "$run"); then', 'if false; then')
mutant("scripts/controller/resume-usage-limited.sh", "resume-worktree-map.sh",
       'if ! load_worktree_map "$worktree_map"; then', 'if false; then')
mutant("scripts/controller/resume-usage-limited.sh", "resume-live-wrapper.sh",
       'resumed_wrapper_is_alive "$resumed_name"\n  process_rc=$?', 'resumed_wrapper_is_alive "$resumed_name"\n  process_rc=1')
mutant("scripts/controller/resume-usage-limited.sh", "resume-claim-lock.sh",
       'flock -n "$lock_fd"\n  lock_rc=$?', 'true\n  lock_rc=0')
mutant("scripts/controller/start-after.sh", "start-after-time-guard.sh",
       '  [[ $now < $target ]] || break', '  break')
mutant("scripts/controller/start-after.sh", "start-after-target-validation.sh",
       '[[ $target =~ ^([01][0-9]|2[0-3])[0-5][0-9]$ ]]',
       '[[ $target =~ ^[0-9]{4}$ ]]')
mutant("scripts/controller/gate-run.sh", "gate-run-distinct-locks.sh",
       '[[ ${slot_lock[slot]} != "${slot_lock[other]}" ]] || {', 'true || {')
mutant("scripts/controller/gate-run.sh", "gate-run-absolute-locks.sh",
       '[[ -n $lock && $lock == /* ]] || {', '[[ -n $lock ]] || {')
mutant("scripts/controller/gate-run.sh", "gate-run-poll-second-slot.sh",
       '    poll_lock "$slot" "$@"\n    rc=$?',
       '    if [[ $slot == 2 ]]; then continue; fi\n    poll_lock "$slot" "$@"\n    rc=$?')
mutant("scripts/controller/gate-run.sh", "gate-run-refusal-example.sh",
       'gate-run: CONTROLLER_GATE_LOCK and CONTROLLER_GATE2_LOCK must both be configured as absolute paths; copy both names from .env.controller.local.example and export them before running',
       'gate-run: configure the gate lock paths before running')
for _name, _before, _after in (
    ("slots-range", '[[ $slots =~ ^[12345678]$ ]] || {', '[[ $slots =~ ^[0-9]+$ ]] || {'),
    ("slots-default", 'slots=${CONTROLLER_GATE_SLOTS:-$(controller_gate_slots_default)}', 'slots=3'),
    ("one-slot-needs-gate2", 'if (( slots == 1 )); then\n  required_locks', 'if false; then\n  required_locks'),
    ("one-slot-message", 'gate-run: CONTROLLER_GATE_LOCK must be configured as an absolute path (CONTROLLER_GATE_SLOTS=1 uses one slot)',
     'gate-run: CONTROLLER_GATE_LOCK and CONTROLLER_GATE2_LOCK must be set (CONTROLLER_GATE_SLOTS=1 uses one slot)'),
    ("lock-dir-absolute", '(( slots < 3 )) || [[ -z ${CONTROLLER_GATE_LOCK_DIR:-} || $CONTROLLER_GATE_LOCK_DIR == /* ]] || {', 'true || {'),
    ("lock-dir-unused-below-three", '(( slots < 3 )) || [[ -z ${CONTROLLER_GATE_LOCK_DIR:-}', '(( slots < 1 )) || [[ -z ${CONTROLLER_GATE_LOCK_DIR:-}'),
    ("distinct-detail", '(( slots == 2 )) || echo "gate-run: slots $slot and $other both use ${slot_lock[slot]}" >&2', ':'),
    ("two-slot-distinct-oneline", '(( slots == 2 )) || echo "gate-run: slots', '(( slots == 9 )) || echo "gate-run: slots'),
    ("first-pass-last-slot", 'for (( slot = 1; slot <= slots; slot++ )); do\n  run_slot', 'for (( slot = 1; slot < slots; slot++ )); do\n  run_slot'),
    ("poll-last-slot", 'for (( slot = 1; slot <= slots; slot++ )); do\n    poll_lock', 'for (( slot = 1; slot < slots; slot++ )); do\n    poll_lock'),
    ("poll-open-last-slot", 'for (( slot = 1; slot <= slots; slot++ )); do\n  # The message names', 'for (( slot = 1; slot < slots; slot++ )); do\n  # The message names'),
    ("fd-shared", '[7]=14 [8]=15)', '[7]=14 [8]=14)'),
    ("fd-first-slots", 'slot_fd=([1]=9 [2]=8 ', 'slot_fd=([1]=9 [2]=9 '),
    ("slot-label", 'slot_label[slot]=gate$slot.lock', 'slot_label[slot]=gate2.lock'),
    ("lock-held-while-running", '    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  eval', '    eval "exec ${fd}>&-"\n    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  eval'),
    ("wait-two", '  2) wait_text="both slots busy,', '  2) wait_text="all 2 slots busy,'),
    ("wait-many", '  *) wait_text="all $slots slots busy,', '  *) wait_text="both slots busy,'),
    ("wait-one", '  1) wait_text="the only slot is busy,', '  1) wait_text="both slots busy,'),
    ("progress-many", "busy_text='are all busy'", "busy_text='are both busy'"),
    ("progress-two", "busy_text='are both busy'", "busy_text='are all busy'"),
    ("progress-one", "busy_text='is busy'", "busy_text='are busy'"),
    ("labels-join", 'if (( slot == slots )); then labels_text+=" and ${slot_label[slot]}"; else labels_text+=", ${slot_label[slot]}"; fi',
     'labels_text+=" and ${slot_label[slot]}"'),
    ("exit-code", '    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  [[ $rc == 75 ]]', '    nice -n 10 run-gate "$@"\n    return 0\n  else\n    rc=$?\n  fi\n  [[ $rc == 75 ]]'),
    # CTL-57: the memory-PSI admission after a slot is held
    ("psi-threshold", 'BEGIN { exit !(m + 0 >= 10) }', 'BEGIN { exit !(m + 0 > 10) }'),
    ("psi-window", 'sub("avg60=", "", $3); print $3', 'sub("avg10=", "", $2); print $2'),
    ("psi-unreadable-quiet", "    ''|*[!0-9.]*|.*|*.|*.*.*) return 2 ;;", "    ''|*[!0-9.]*|.*|*.|*.*.*) return 1 ;;"),
    ("psi-unreadable-waits", '(( state != 2 )) || memory_refuse_unreadable\n  (( state == 0 )) || return 0',
     '(( state != 2 )) || state=0\n  (( state == 0 )) || return 0'),
    ("psi-unreadable-in-wait", '    (( state != 2 )) || memory_refuse_unreadable\n    (( state == 0 )) || return 0',
     '    (( state != 2 )) || state=0\n    (( state == 0 )) || return 0'),
    ("psi-timeout-rc", '      exit 75\n    fi\n    if (( waited >= next_log ))', '      exit 1\n    fi\n    if (( waited >= next_log ))'),
    ("psi-bound", 'if (( waited >= psi_wait_limit )); then', 'if (( waited > psi_wait_limit )); then'),
    ("psi-log-rate", 'next_log=$((next_log + 60))', 'next_log=$((next_log + 10))'),
    ("psi-first-pass-skip", '    admit_memory\n    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  eval',
     '    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  eval'),
    ("psi-poll-skip", '    admit_memory\n    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  [[ $rc == 75 ]] && return 75\n  echo "cannot lock gate slot $label (flock exit $rc; $lock)"',
     '    nice -n 10 run-gate "$@"\n    return $?\n  else\n    rc=$?\n  fi\n  [[ $rc == 75 ]] && return 75\n  echo "cannot lock gate slot $label (flock exit $rc; $lock)"'),
):
    mutant("scripts/controller/gate-run.sh", f"gate-run-{_name}.sh", _before, _after)


def gate_with_lib_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "gate-run.sh"
    variant.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "scripts/controller/gate-run.sh", variant / "gate-run.sh")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "gate-run.sh"


gate_with_lib_mutant("gate-lib-derive-default-dir",
                     '[[ -n $dir ]] || dir=$(dirname -- "${CONTROLLER_GATE_LOCK:-}")', 'dir=$(dirname -- "${CONTROLLER_GATE_LOCK:-}")')
gate_with_lib_mutant("gate-lib-derive-dir-slash",
                     "printf '%s/gate%s.lock\\n' \"${dir%/}\" \"$number\"", "printf '%s/gate%s.lock\\n' \"${dir}\" \"$number\"")
gate_with_lib_mutant("gate-lib-derive-name",
                     "printf '%s/gate%s.lock\\n' \"${dir%/}\" \"$number\"", "printf '%s/gate-%s.lock\\n' \"${dir%/}\" \"$number\"")
gate_with_lib_mutant("gate-lib-derive-range",
                     "[[ $number =~ ^[3-8]$ ]] || return 2", "[[ $number =~ ^[2-8]$ ]] || return 2")
mutant("scripts/controller/build-readback.py", "build-readback-budget-minimum.py",
       'if args.budget_chars < 512:', 'if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-since-marker.py",
       '    if marker:\n        command += ["--since", marker]',
       '    if False:\n        command += ["--since", marker]')
# The readback budgets must be DERIVATIONS of the typed controller configuration, not literals:
# a hook that went back to its own numbers would silently ignore the policy edit.
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-readback-budget-literal.py",
       'READBACK_BUDGET_TOKENS = _controller_value("readback_budget_tokens")',
       'READBACK_BUDGET_TOKENS = 30_000')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-unknown-tail-option.py",
       '    if tail is not None:', '    if True:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-error-uses-help-tail.py",
       'f"{diagnostic[:300] if diagnostic else \'no diagnostic output\'}"',
       'f"{detail[-1][:300] if detail else \'no output\'}"')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-number-next.py",
       '    return highest + 1', '    return highest')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-subagent-own.py",
       '    if agent_id:\n        own = Path(path).parent',
       '    if False:\n        own = Path(path).parent')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-failure-record.py",
       '    log(log_path, {"ev": "readback", **result, "rc": rc})\n    write_state(',
       '    log(log_path, {"ev": "readback", **result, "rc": rc})\n    return result\n    write_state(')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-pressure-rearm.py",
       '    if step < recorded:\n        # The context shrank',
       '    if False:\n        # The context shrank')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-hard-timeout.py",
       'HARD_TIMEOUT = 20.0', 'HARD_TIMEOUT = 600.0')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-kind-wording.py",
       '    controller = kind != "spawned"', '    controller = False')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-pattern-leak.py",
       'shown += ["--redact-pattern", "<REGEX>"]', 'shown += ["--redact-pattern", pattern]')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-spawned-goal.py",
       '        or kind == "spawned"\n', '        or False\n')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-subagent-skip.py",
       '        if (hook.get("agent_id") or role_env == "agent") and not explicit:', '        if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-role-env-skip.py",
       '(hook.get("agent_id") or role_env == "agent") and not explicit:', 'hook.get("agent_id") and not explicit:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-sid-state.py",
       'return state / "hooks" / f"readback-state-{session}.json"', 'return state / "hooks" / "readback-state-x.json"')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-pressure-dir.py",
       'else state / "hooks" / f"{prefix}-{safe}.json"', 'else state / f"{prefix}-{safe}.json"')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-force-at.py", 'FORCE_AT = _controller_value("force_tokens")', 'FORCE_AT = _controller_value("force_tokens") + 50_000')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-force-grace.py", 'if used <= grace:', 'if used < grace:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-force-below.py",
       '    if fill < force:\n        try:', '    if fill <= force:\n        try:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-force-agent.py",
       '        if session_kind(args, hook) == "spawned":\n            return 0\n        reason', '        reason')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-allow-chain.py", '    if CHAIN_RE.search(text):', '    if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-allow-root.py",
       'root in target.parents', 'root.parent in target.parents')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-prune-keep.py",
       'for _number, entry in found[:-KEEP_READBACKS] if KEEP_READBACKS > 0 else found:', 'for _number, entry in found:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-prune-age.py",
       'if entry.stat().st_mtime < cutoff:', 'if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-first-action.py",
       '        out.append(action[:600])', '        pass')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-legacy-state.py",
       'return stored or read_state(state / f"readback-state-{session}.json")', 'return stored')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-state-fallback.py",
       'return own if own.is_dir() else None', 'return own')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-crash-log.py",
       'log(ACTIVE_LOG, {"ev": "hook-error"', 'log(None, {"ev": "hook-error"')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-subagent-path.py",
       '/ "subagents" / (', '/ "subagent" / (')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-stale-check.py",
       'if age and age[1] >= STALE_MIN:', 'if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-stale-age.py",
       'if age and age[1] >= STALE_MIN:', 'if age:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-urge-wording.py",
       '        urgent = fill >= urge', '        urgent = False')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-handover-read.py",
       '        if tool == "Read":\n            # Read is read-only',
       '        if False:\n            # Read is read-only')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-allow-skill.py",
       '        return data.get("skill") in HANDOVER_SKILLS', '        return False')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-allow-scratch.py",
       '        scratch = target_of(hook.get("scratchpad_dir"))',
       '        scratch = None')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-amp-chain.py",
       '    if "&" in strip_safe_amps(text):', '    if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-script-path.py",
       '    if os.path.realpath(os.path.join(base, words[index])) not in allowed_scripts:',
       '    if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-compact-boundary.py",
       '            if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":\n                return None, None',
       '            if False:\n                return None, None')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-synthetic-fill.py",
       '            if fill <= 0 or (isinstance(model, str) and model.startswith("<synthetic")):',
       '            if False:')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-force-drop.py",
       '        # transcript, whose backward scan stops at the compact_boundary).\n'
       '        drop_force_files(state, safe_id(hook.get("session_id")))\n'
       '        # CTL-227: the launch path unsets CLAUDE_CODE_SESSION_ID, so this hook is where the',
       '        # transcript, whose backward scan stops at the compact_boundary).\n'
       '        pass\n'
       '        # CTL-227: the launch path unsets CLAUDE_CODE_SESSION_ID, so this hook is where the')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-precompact-force-drop.py",
       '        # The grace counter belongs to the fill band that is ending: drop it now, so a\n        # stale count is gone even if the SessionStart hook is skipped or arrives late\n        # (review M2).\n        drop_force_files(state, safe_id(hook.get("session_id")))',
       '        # (review M2)\n        pass')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-grace-left.py",
       '        None if fill < limits[2] else max(0, limits[3] - force_count(state, session, who)),',
       '        None,')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-limits-order.py",
       '    urge = max(inform, positive("CTX_URGE_AT", URGE_AT))',
       '    urge = positive("CTX_URGE_AT", URGE_AT)')
# CTL-190 RETIRED THESE TWO MUTANTS (2026-12-24, PROGRAM retirement follow-up). They restored
# the `## 1-3.` headings and the section 8 tail of `$state/$PROGRAM/PROGRAM.md`. That code path is
# GONE now: `$PROGRAM` no longer exists (`resume-read.sh` defines no such variable under `set -u`),
# so a mutant that put the slice back would inject an UNDEFINED variable and die on `set -u` crash,
# NOT on the `not_contains` witness -- a FALSE kill, the CTL-183 lesson inverted. Worse, they anchored
# on comment text that survived while the behaviour did not, so `mutant()` found its anchor and
# STAGED a mutant that proves nothing. A mutant whose defect class no longer exists is retired with
# its `expect_killed` lines (test-mutations.sh), not re-pointed at a code path that cannot recur
# without first reintroducing the variable the retirement removed. The `not_contains` arms they used
# to score (test-resume-read.sh CTL-190 section) STAY: they remain the live witness that no
# PROGRAM.md slice is served, now satisfied by the reader's own structure.
mutant("scripts/controller/resume-read.sh", "resume-read-no-budget.sh",
       'TOTAL=${RESUME_READ_TOTAL:?RESUME_READ_TOTAL is not set: it comes from scripts/controller/.env.controller (bytes, 28000 in the shipped default)}', 'TOTAL=0')
# CTL-105: a project role is DERIVED, so the derivation is what gets mutated -- both
# halves of it. Dropping the STATE.md requirement would turn a typo into a silent
# empty read (the fail-open this estate treats as a hazard), and dropping the
# PI_CTL_NAME suffix would make a managed pane unable to name its own role.
mutant("scripts/controller/resume-read.sh", "resume-read-project-role-unguarded.sh",
       '      state_file_is_readable "$state/$suffix/STATE.md"; then',
       '      [[ -d $state/$suffix ]]; then')
mutant("scripts/controller/resume-read.sh", "resume-read-project-role-nopidns.sh",
       'if [[ -n $name && $role == "$name" ]]; then',
       'if false; then')
# The newest RESUME block is the HIGHEST-numbered one, not the last line in the file:
# a newest-first handover is legitimate and its #N claim is what names the newest block.
mutant("scripts/controller/resume-read.sh", "resume-read-block-last-line.sh",
       'if (n+0 >= best) { best=n+0; line=$1 }', 'if (1) { line=$1 }')
# CTL-186: `main` reads its OWN PRIME and NOT a shared programme copy. The old two-mutant pair split
# PREFERENCE from FALLBACK, but PROGRAM retirement removed the fallback entirely: the else-branch now
# re-emits `$state/main/PRIME.md` with the MISSING header, so there is no second file to drop and the
# "no-fallback" mutant has no live defect to guard (it was retired with the retirement). This single
# mutant keeps the OTHER half: it REPLACES main's own-prime read with a glob of the shared
# `PROGRAM-*/PRIME-main-controller.md`. The fixture still carries `PRIME-MAIN-MARKER` in that file as
# a POSITIVE CONTROL, so "the shared copy is not what main reads" is a real assertion about a real
# file -- the mutant prints it, the CTL-186 arm (`not_contains PRIME-MAIN-MARKER`) kills it.
mutant("scripts/controller/resume-read.sh", "resume-read-main-prime-shared-only.sh",
       '''  if [[ -r $state/main/PRIME.md ]]; then
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"
  else
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"   # MISSING header: say where one lives
  fi''',
       '''  local shared
  shared=$(ls "$state"/PROGRAM-*/PRIME-main-controller.md 2>/dev/null | head -n 1)
  whole_file "${shared:-$state/main/PRIME.md}" "PRIME" "$CAP_PRIME"''')
# CTL-187: main's prime may only come from a directory REGISTERED for main. `session_dir` honours
# CTL_SESSION_DIR before the index and the pi launchers export it on EVERY pane, so trusting it handed
# main a foreign pane's PRIME.md (REPRODUCED with a rollback-shaped dir). This mutant restores exactly
# that, and the CTL-187 witness is what fails.
mutant("scripts/controller/resume-read.sh", "resume-read-main-prime-exported-dir.sh",
       '  if [[ -r $state/main/PRIME.md ]]; then',
       '''  if [[ -n ${CTL_SESSION_DIR:-} && -e $CTL_SESSION_DIR/PRIME.md ]]; then
    whole_file "${CTL_SESSION_DIR}/PRIME.md" "PRIME" "$CAP_PRIME"
  elif [[ -r $state/main/PRIME.md ]]; then''')
# CTL-188: a session directory must not supply main's PRIME AT ALL -- not merely when the export
# names a foreign role. `read_topic` has never served a session dir's prime for any of the twelve
# project roles, and main matching it is the fix, not the regression. This mutant restores the
# session-dir branch wholesale, and the CTL-188 PARITY witness is what fails (verified as the SOLE
# guard by neutralizing the CTL-187 arm's export first -- a mutant that dies on an earlier assertion
# proves nothing about a later one).
mutant("scripts/controller/resume-read.sh", "resume-read-main-prime-sessiondir.sh",
       '''  if [[ -r $state/main/PRIME.md ]]; then
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"
  else
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"   # MISSING header: say where one lives
  fi''',
       '''  local nd
  nd=$(session_dir main "$state")
  if [[ -n $nd && -e $nd/PRIME.md ]]; then
    whole_file "$nd/PRIME.md" "PRIME" "$CAP_PRIME"
  else
    whole_file "$state/main/PRIME.md" "PRIME" "$CAP_PRIME"   # MISSING header: say where one lives
  fi''')
# CTL-186's other half: the REPORT must resolve a main's prime the same way the reader does. Its
# mutant is a variant DIRECTORY, because `ctl-session.py` imports `ctl-compact.py` by path from its
# own directory -- a lone mutated file cannot run at all (measured: it died on FileNotFoundError
# before reaching any assertion), and a mutant that dies before its witness proves nothing.
ctl_session_dir = controller / "ctl-session-main-prime-shared-glob"
ctl_session_target = ctl_session_dir / "ctl-session.py"
_ctl_session_in_scope = claim_mutant("scripts/controller/ctl-session.py", ctl_session_target, directory=True)
if _ctl_session_in_scope:
    ctl_session_dir.mkdir(parents=True, exist_ok=True)
    for sibling in sorted((repo / "scripts/controller").glob("*.sh")):
        shutil.copy2(sibling, ctl_session_dir / sibling.name)
    for sibling in sorted((repo / "scripts/controller").glob("ctl-*.py")):
        shutil.copy2(sibling, ctl_session_dir / sibling.name)
    copy_config(ctl_session_dir)
# The mutant reverts ONLY main's route to the pre-CTL-188 shape (glob the shared file), leaving the
# other roles alone -- otherwise every project role loses its own prime and the mutant dies on an
# EARLIER, unrelated assertion (measured: "the own prime did not win in the report", case 5 on
# `alpha`), which proves nothing about the CTL-188 arm it is meant to guard.
ctl_session_before = '''    own_prime: list[Path] = [root / role / "PRIME.md"] if (root / role / "PRIME.md").is_file() else []'''
# THE GLOB NAME MUST BE THE REAL ONE (`PRIME-main-controller.md`, ctl-session.py's MAIN_PRIME), not
# `PRIME-{role}.md`. The pre-CTL-188 code was `shared_name = MAIN_PRIME if role == "main" else
# f"PRIME-{role}.md"`, so main's file is `PRIME-main-controller.md` and only the OTHER roles use
# `PRIME-{role}.md`. A glob of `PRIME-main.md` matches NO file in the fixture, so the mutant returned
# `[]` -- behaviourally IDENTICAL to the correct empty own-prime -- and SURVIVED against every arm
# (measured 2026-12-25, suite cd065c876: `ctl-session-main-prime-shared-glob: mutant survived`).
# Reverting to the REAL name makes the mutant pick up the fixture's programme file, so the CTL-188(b)
# arm sees the path the report must NOT print and kills it. A mutant whose change cannot fire is not a
# witness; it is a permanent green.
ctl_session_after = '''    own_prime = [root / role / "PRIME.md"] if (root / role / "PRIME.md").is_file() else sorted(root.glob("PROGRAM-*/PRIME-main-controller.md")) if role == "main" else [root / role / "PRIME.md"] if (root / role / "PRIME.md").is_file() else []'''
# The shared-prime half of CTL-188 is RETIRED WITH THE PROGRAM RETIREMENT (2026-12-24): `ctl-session.py`
# no longer has a `program_dir`/`shared_name` shared-prime route at all -- `shared_prime` is now a
# hard-coded empty list, so there is no live code for a glob-restoring mutant to revert. Anchoring
# on the deleted `shared_prime = [root / program_dir ...]` line (as this block did) made the
# `assert` below fail at STAGING time, which is a `SystemExit` that would abort the whole mutation
# suite before ANY mutant ran. The own-prime half keeps its own value: it still reverts main's route
# to the shared glob and is still killed by the CTL-188(b) report arm.
if _ctl_session_in_scope:
    ctl_session_original = (repo / "scripts/controller/ctl-session.py").read_text()
    assert ctl_session_before in ctl_session_original
    mutated = ctl_session_original.replace(ctl_session_before, ctl_session_after, 1)
    ctl_session_target.write_text(mutated, encoding="utf-8")
# CTL-106: an EXPLICITLY EMPTY caller PI_EXTRA_ARGS must survive controller.local.env.
# The loader preserves a NON-EMPTY caller value itself, so this line is the whole
# guarantee for the empty case -- and for a review launch a leak is a widening.
mutant("scripts/controller/pi-impl.sh", "pi-extra-args-not-restored.sh",
       'if (( caller_pi_extra_args_set == 1 )); then PI_EXTRA_ARGS=$caller_pi_extra_args; fi',
       ':')
# The PI_CTL_PIDNS typo refusal is fail-closed on purpose: `on` keeps the bwrap
# namespace, `off` drops it, and ANY other value refuses the launch. Accepting a
# typo would silently move the sandbox boundary in whichever direction the typo
# happened to resemble, which is the fail-open shape this estate treats as a hazard.
mutant("scripts/controller/pi-ctl-pane.sh", "pi-ctl-pidns-typo-accepted.sh",
       "  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\\n' \"${PI_CTL_PIDNS:-}\" >&2; exit 2 ;;",
       "  *) : ;;")
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-agent-soft.py",
       '        if fill < soft:\n            return marker', '        if True:\n            return marker')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-role-env.py",
       'role = (os.environ.get("CTX_HOOK_ROLE") or "").strip().lower()', 'role = ""')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-read-order-newest.py",
       'chosen = max(numbered)[1] if numbered else (heads[-1] if heads else None)',
       'chosen = heads[0] if heads else None')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-merges-window.py",
       'f"--since={minutes + 1} minutes ago"', 'f"--since={minutes + 10000} minutes ago"')
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-state-walkup.py",
       'if (parent / ".controller-state").is_dir():', 'if False:')
mutant("scripts/controller/release-from-wt.sh", "release-psi-validation.sh",
       "[[ $psi_limit =~ ^[0-9]+([.][0-9]+)?$ && $poll_seconds =~ ^[0-9]+$ ]] || {\n  echo 'RELEASE_PSI_LIMIT must be numeric and RELEASE_PSI_POLL_SECONDS must be integer seconds' >&2; exit 2;\n}",
       ': # removed PSI input validation')
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-pause-alias.sh",
       'controller_host_lanes "$host" >/dev/null || exit 2; touch "$BASE/host-sat-queue.disabled.$host"',
       ': "$(controller_host_lanes "$host")" || exit 2; touch "$BASE/host-sat-queue.disabled.$host"', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-resume-alias.sh",
       'controller_host_lanes "$host" >/dev/null || exit 2; rm -f -- "$BASE/host-sat-queue.disabled.$host"',
       ': "$(controller_host_lanes "$host")" || exit 2; rm -f -- "$BASE/host-sat-queue.disabled.$host"', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-status-results.sh",
       'if [[ -f $RESULTS ]]; then', 'if true; then', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-run-identity.sh",
       "  controller_host_api_check \"$HOST\" >/dev/null 2>&1 || {\n    log 'host API identity check failed; not launching'; LAST_VERDICT=SKIP; LAST_RESULT=SKIP; return;\n  }",
       '  : # removed provider identity check', runner)
mutant("scripts/netcup/runner/host-sat-queue.sh", "queue-numeric-probe.sh",
       "  local number\n  for number in \"$nproc\" \"$memavail\" \"$swapused\" \"$oomkill\" \"$rootfree\"; do\n    [[ $number =~ ^[0-9]+$ ]] || { echo 'probe contains non-numeric data'; return 1; }\n  done\n  for number in \"$load1\" \"$memsome\" \"$iofull\"; do\n    [[ $number =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo 'probe contains non-numeric data'; return 1; }\n  done\n  (( nproc > 0 )) || { echo 'probe reports zero processors'; return 1; }\n",
       '', runner)
mutant("scripts/controller/ctl-status.sh", "ctl-status-fresh-results.sh",
       'if [[ -f $CONTROLLER_HOME/logs/host-sat-results.tsv ]]; then', 'if true; then')
mutant("scripts/controller/ctl-status.sh", "ctl-status-pi-route.sh",
       'route=$(cat "$runs_dir/$name.route" 2>/dev/null || echo unknown)', 'route=unknown')
mutant("scripts/controller/ctl-status.sh", "ctl-status-pi-stall.sh",
       '(( now - mtime > 900 ))', '(( now - mtime > 2147483647 ))')
mutant("scripts/controller/job-check.sh", "job-check-pi-route.sh",
       'deepseek|deepseek-volker|deepseek-github2|deepseek-pi|deepseek-pi-volker|deepseek-pi-github2|opencode)',
       'deepseek|deepseek-volker|deepseek-github2|opencode)')
mutant("scripts/controller/job-check.sh", "job-check-pi-message-end.sh",
       'elif event_type == "message_end":', 'elif event_type == "pi_message_end":')
mutant("scripts/controller/job-check.sh", "job-check-pi-402-error-code.sh",
       'pi_usage_limited = pi_402_error(message.get("errorMessage"))', 'pi_usage_limited = False')
# A context-full run is a real end state with its own remedy, and a final
# message that is a tool call with no text ended mid-work: neither may read as
# an ordinary finished/unfinished job.
mutant("scripts/controller/job-check.sh", "job-check-context-full-class.sh",
       '    if pi_detected and pi_stop_reason == "length":', '    if False:')
mutant("scripts/controller/job-check.sh", "job-check-tool-call-no-text-class.sh",
       '    elif pi_detected and pi_stop_reason == "stop" and pi_has_tool_call and not text:',
       '    elif False:')
mutant("scripts/controller/job-check.sh", "job-check-tool-call-part-detection.sh",
       '                isinstance(part, dict) and part.get("type") == "toolCall" for part in content',
       '                isinstance(part, dict) and part.get("type") == "tool_call" for part in content')
mutant("scripts/controller/lib.sh", "usage-retry-pi-error-message.sh",
       'gateway_text_reset(event) or coding_plan_reset(event) or pi_error_reset(event)',
       'gateway_text_reset(event) or coding_plan_reset(event)')
mutant("scripts/controller/pi-impl.sh", "pi-prompt-absolute.sh",
       '[[ $2 == /* ]] || { echo \'prompt path must be absolute\' >&2; exit 2; }',
       ': # removed absolute prompt guard')
mutant("scripts/controller/pi-impl.sh", "pi-worktree-exists.sh",
       'worktree=$(realpath -e -- "$1") || usage', 'worktree=$1')
mutant("scripts/controller/pi-impl.sh", "pi-session-id-guard.sh",
       '  [[ $1 =~ ^[A-Za-z0-9._-]+$ && $1 != *..* && $1 != . && $1 != *.jsonl ]]',
       '  return 0')
mutant("scripts/controller/pi-impl.sh", "pi-mode-guard.sh",
       'elif [[ $mode != new || $# -gt 4 ]]; then', 'elif [[ $mode != new ]]; then')
mutant("scripts/controller/pi-impl.sh", "pi-run-name-guard.sh",
       '[[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && $name != *..* ]] || {',
       '[[ -n $name ]] || {')
mutant("scripts/controller/pi-impl.sh", "pi-run-collision-guard.sh",
       '    if [[ ${CONTROLLER_RUN_FORCE:?CONTROLLER_RUN_FORCE is not configured (see .env.controller)} != 1 ]]; then',
       '    if false; then')
# CTL-14: the run-name ownership guard. Three ways it can be lost: no claim at
# all (two wrappers interleave), a claim taken but never released (a killed
# wrapper strands the name), and a claim that can be bypassed by force (a live
# owner's records get overwritten under it).
mutant("scripts/controller/pi-impl.sh", "pi-run-name-claim.sh",
       'controller_run_claim "$name" || exit 2', ': # name ownership not claimed')
# The thinking default moved OUT of the wrapper into the centralised config set
# (`.env.controller`), so the mutant moves with it. Mutating the old inline literal
# would no longer find a target at all -- which is the change working, not a
# mutation gap. The guarantee is unchanged: flip the configured default and the
# focused `default-thinking` case must fail, so the wrapper is still proven to
# launch at the level the configuration names.
def pi_wrapper_with_config_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/.env.controller", variant, directory=True):
        return variant / "pi-impl.sh"
    variant.mkdir(parents=True, exist_ok=True)
    for sibling in ("pi-impl.sh", "lib.sh", "ctl-templates.py", "continue-empty-completion.md",
                    "opendesign-accounts.py", "pi-live.py",
                    "implementer-prompt-rules.md", "implementer-yield-block.md",
                    "review-prompt-rules.md", "pi-review-argv"):
        shutil.copy2(repo / "scripts/controller" / sibling, variant / sibling)
    mutant("scripts/controller/.env.controller", ".env.controller", before, after, variant, record=False)
    return variant / "pi-impl.sh"


pi_wrapper_with_config_mutant(
    "pi-default-thinking",
    "PI_THINKING=high",
    "PI_THINKING=max",
)
# The lock lives in lib.sh, and pi-impl.sh sources lib.sh from its own
# directory, so a lib mutant judged against test-pi-impl.sh needs its own wrapper
# copy beside the mutated library (otherwise the wrapper would load the real
# lib.sh and the mutation would never be exercised).
#
# child-close: the lock is held by the wrapper's open file description, which a
# child that forked from it inherits; the agent and its sidecar must close their
# copy, so a killed wrapper's name is free even while the agent it started still
# runs.
# live-owner-bypass: an exclusive lock that is not obtained reads as obtained,
# so a second invocation interleaves with a live owner.
# retire-deletes: a forced reuse deletes the previous owner's records instead of
# archiving them.
def pi_wrapper_with_lib_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "pi-impl.sh"
    variant.mkdir(parents=True, exist_ok=True)
    for sibling in ("pi-impl.sh", "lib.sh", "ctl-templates.py", "continue-empty-completion.md", "opendesign-accounts.py", "pi-live.py",
                    "implementer-prompt-rules.md", "implementer-yield-block.md", "review-prompt-rules.md",
                    "pi-review-argv"):
        shutil.copy2(repo / "scripts/controller" / sibling, variant / sibling)
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "pi-impl.sh"


pi_wrapper_with_lib_mutant(
    "pi-run-name-child-close",
    '  eval "exec $fd>&-" 2>/dev/null || :\n  return 0\n}\n\ncontroller_run_owner_pid',
    '  :\n  return 0\n}\n\ncontroller_run_owner_pid',
)
pi_wrapper_with_lib_mutant(
    "pi-run-name-live-owner-bypass",
    '  flock -n "$CONTROLLER_RUN_LOCK_FD"\n  rc=$?',
    '  flock -n "$CONTROLLER_RUN_LOCK_FD" || true\n  rc=0',
)
# The owner record is written after the caller's own preflight, so a REFUSED
# invocation cannot overwrite the identity of the owner it refused on.
mutant("scripts/controller/pi-impl.sh", "pi-run-name-refusal-overwrites.sh",
       'controller_run_claim "$name" || exit 2',
       'controller_run_claim "$name" || exit 2\ncontroller_run_record_owner')
# Keep the same owner-ordering defect under a distinct mutant name for the
# accepted-record oracle: the runner gives every check its own label, log and
# result path, so two focused checks of one weak source edge need two names.
mutant("scripts/controller/pi-impl.sh", "pi-run-name-refusal-overwrites-records.sh",
       'controller_run_claim "$name" || exit 2',
       'controller_run_claim "$name" || exit 2\ncontroller_run_record_owner')
# CTL-23: the owner record belongs to a launch that is REAL. One mutant per
# refusal the record must stay behind, so each clause is judged by its own case.
mutant("scripts/controller/pi-impl.sh", "pi-record-owner-before-accounts.sh",
       'if [[ -n $od_start_kind ]]; then\n  case $od_start_kind in',
       'controller_run_record_owner\nif [[ -n $od_start_kind ]]; then\n  case $od_start_kind in')
mutant("scripts/controller/pi-impl.sh", "pi-record-owner-before-credentials.sh",
       'if [[ ! -r $HOME/.env.ai ]]; then',
       'controller_run_record_owner\nif [[ ! -r $HOME/.env.ai ]]; then')
mutant("scripts/controller/pi-impl.sh", "pi-done-removed-before-credentials.sh",
       'if [[ ! -r $HOME/.env.ai ]]; then',
       'if [[ $mode == resume ]]; then rm -f -- "$out/$name.done"; fi\nif [[ ! -r $HOME/.env.ai ]]; then')
mutant("scripts/controller/pi-impl.sh", "pi-route-written-before-credentials.sh",
       'if [[ ! -r $HOME/.env.ai ]]; then',
       'printf \'%s\\n\' "$route_record" > "$out/$name.route"\nif [[ ! -r $HOME/.env.ai ]]; then')
# The block a real launch DOES run, flipped: an accepted RESUME must remove the
# previous marker and record its thread, and every accepted launch records its owner.
mutant("scripts/controller/pi-impl.sh", "pi-resume-block-inverted.sh",
       'if [[ $mode == resume ]]; then\n  rm -f -- "$out/$name.done"',
       'if [[ $mode != resume ]]; then\n  rm -f -- "$out/$name.done"')
mutant("scripts/controller/pi-impl.sh", "pi-record-owner-new-only.sh",
       'controller_run_record_owner\nprintf \'%s\\n\' "$worktree" > "$out/$name.wt"',
       '[[ $mode == new ]] && controller_run_record_owner\nprintf \'%s\\n\' "$worktree" > "$out/$name.wt"')
# A forced launch retires the previous records only once it is real: restoring
# the early retirement moves them aside on a refusal that follows.
mutant("scripts/controller/pi-impl.sh", "pi-force-retire-early.sh",
       'recheck_claimed_resume_mode || exit 2\nretire_existing=0',
       'recheck_claimed_resume_mode || exit 2\n'
       '[[ $mode != new || ${CONTROLLER_RUN_FORCE:-0} != 1 ]] || controller_run_retire_records "$name" >/dev/null\n'
       'retire_existing=0')
mutant("scripts/controller/pi-impl.sh", "pi-force-retire-before-credentials.sh",
       'if [[ ! -r $HOME/.env.ai ]]; then',
       'if [[ $retire_existing == 1 ]]; then controller_run_retire_records "$name" >/dev/null; fi\n'
       'if [[ ! -r $HOME/.env.ai ]]; then')
# P-plat-26c: the run mode (review/implementer), its sticky record and the rule
# paragraph. Each mutant turns one refusal or one record into its nearest
# neighbour; the mode checks in test-pi-impl.sh are the only ones that can see
# them, so each is judged by the focused name that covers the guard it weakened.
# AGC-10 moved the closed vocabulary into `agent_role` (lib.sh), so the mutant
# follows it there. The nearest neighbour is the same defect it always was: an
# unknown role silently accepted, which is a launch under the wrong paragraph.
mutant("scripts/controller/lib.sh", "pi-mode-value-guard.sh",
       "    *)\n"
       "      printf 'AGENT_ROLE must be implementer, reviewer or series-reviewer (controller is not a job role), got %s\\n' \\\n"
       "        \"$1\" >&2\n"
       "      return 2\n"
       "      ;;\n",
       "    *)\n"
       "      printf '%s' \"$1\" # unknown role accepted\n"
       "      ;;\n")
mutant("scripts/controller/pi-impl.sh", "pi-mode-jsonl-session-id-allowed.sh",
       " && $1 != *.jsonl ]]", " ]]")
mutant("scripts/controller/pi-impl.sh", "pi-mode-unknown-session-allowed.sh",
       "(( session_id_found == 1 )) || {", "true || {")
mutant("scripts/controller/pi-impl.sh", "pi-mode-stream-session-mismatch-allowed.sh",
       'if [[ $mode == resume && -n $stream_session && $stream_session != "$session_id" ]]; then',
       "if false; then")
mutant("scripts/controller/pi-impl.sh", "pi-mode-claimed-name-reread-dropped.sh",
       'recheck_claimed_resume_mode || exit 2', ': # claim-time mode is not re-read')
mutant("scripts/controller/pi-impl.sh", "pi-mode-argv-append-dropped.sh",
       '  base_pi_args+=("${review_argv[@]}")',
       '  : # review argv left out of the launch')
mutant("scripts/controller/pi-impl.sh", "pi-mode-argv-missing-guard.sh",
       '  if [[ ! -r $review_argv_file ]]; then\n'
       '    echo "the review argv file is missing or unreadable: $review_argv_file" >&2\n'
       "    echo '  the read-only tool set is defined once there; a review cannot launch without it' >&2\n"
       '    exit 2\n'
       '  fi\n'
       '  review_argv=()\n'
       '  mapfile -t review_argv < "$review_argv_file" || exit 2',
       '  if [[ -r $review_argv_file ]]; then\n'
       '    review_argv=()\n'
       '    mapfile -t review_argv < "$review_argv_file" || exit 2\n'
       '  else\n'
       "    review_argv=(--tools 'read,grep,find,ls' --exclude-tools 'mcp__*' --no-extensions --no-mcp)\n"
       '  fi')
mutant("scripts/controller/pi-impl.sh", "pi-mode-argv-empty-guard.sh",
       '  (( ${#review_argv[@]} > 0 )) || { echo "the review argv file is empty: $review_argv_file" >&2; exit 2; }',
       '  : # empty review argv accepted')
mutant("scripts/controller/pi-impl.sh", "pi-mode-record-not-written.sh",
       'printf \'%s\\n\' "$run_mode" > "$out/$name.mode"',
       ': # mode record not written')
mutant("scripts/controller/pi-impl.sh", "pi-mode-record-written-before-refusal.sh",
       'controller_run_claim "$name" || exit 2',
       'controller_run_claim "$name" || exit 2\n'
       'printf \'%s\\n\' "$run_mode" > "$out/$name.mode"')
# A resume of a review must refuse a CALLER that asks for implementer mode, and
# must otherwise take the record: dropping the refusal widens a review, dropping
# the record reading loses the stickiness.
mutant("scripts/controller/pi-impl.sh", "pi-mode-sticky-refusal-dropped.sh",
       '      if [[ $record_mode == review && $request_origin == caller && $requested_mode == implementer ]]; then',
       '      if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-record-ignored.sh",
       '      run_mode=$record_mode\n      mode_source=record',
       '      run_mode=$requested_mode\n      mode_source=record')
mutant("scripts/controller/pi-impl.sh", "pi-mode-narrow-dropped.sh",
       '      if [[ $record_mode == implementer && $request_origin == caller && $requested_mode == review ]]; then',
       '      if false; then')
# A record that says neither word is not a fact to guess from.
mutant("scripts/controller/pi-impl.sh", "pi-mode-invalid-record-guessed.sh",
       'mode_record_state=invalid; fi',
       'mode_record_state=absent; fi')
# Review EVIDENCE beside a name with no mode record: the session is known to be
# a review, so the missing record must not license the implementer tool set.
mutant("scripts/controller/lib.sh", "pi-mode-evidence-dropped.sh",
       '    review_material_present=1',
       '    review_material_present=0')
mutant("scripts/controller/pi-impl.sh", "pi-mode-thread-evidence-dropped.sh",
       '    if (( thread_has_review_material == 1 )); then',
       '      if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-stream-review-ignored.sh",
       '    if read_mode_record_if_present "$stream_mode_path"; then\n'
       '      if [[ $mode_record_value == review ]]; then',
       '    if read_mode_record_if_present "$stream_mode_path"; then\n'
       '      if false; then')
mutant("scripts/controller/lib.sh", "pi-mode-review-material-unreadable-allowed.sh",
       """    if [[ ! -r $path || ! -x $path ]]; then""",
       """    if false; then""")
mutant("scripts/controller/pi-impl.sh", "pi-mode-retired-session-not-preserved.sh",
       '  if ! persist_retired_run_session_mode "$name"; then',
       '  if false; then')
# A session sticks across caller-selected run names. These mutants each remove
# one source or consequence of that rule; their focused arms also verify that an
# implementer session is not broadened into a review by an unrelated match.
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-thread-ignored.sh",
       '      if [[ $mode_record_value == review ]]; then\n'
       '        session_review_found=1\n'
       '        session_review_source=thread-record',
       '      if false; then\n'
       '        session_review_found=1\n'
       '        session_review_source=thread-record')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-record-ignored.sh",
       '  if [[ $session_mode_state == valid && $session_mode_record_value == review ]]; then',
       '  if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-thread-invalid-record-guessed.sh",
       '    else\n'
       '      record_rc=$?\n'
       '      (( record_rc == 1 )) || exit 2\n'
       '    fi\n'
       '    if (( thread_has_review_material == 1 )); then',
       '    else\n'
       '      record_rc=$?\n'
       '      : # invalid matching-name mode record ignored\n'
       '    fi\n'
       '    if (( thread_has_review_material == 1 )); then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-write-dropped.sh",
       '  if ! printf \'%s\\n\' "$write_mode" > "$path"; then',
       '  if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-monotonic-dropped.sh",
       '  if [[ $stored_mode == review || $requested_mode == review ]]; then write_mode=review; fi',
       '  if [[ $requested_mode == review ]]; then write_mode=review; fi')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-implementer-as-review.sh",
       '  if [[ $session_mode_state == valid && $session_mode_record_value == review ]]; then',
       '  if [[ $session_mode_state == valid ]]; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-implementer-refusal-dropped.sh",
       '    if [[ $request_origin == caller && $requested_mode == implementer ]]; then\n'
       '      if [[ $session_review_source == review-material ]]; then',
       '    if false; then\n'
       '      if [[ $session_review_source == review-material ]]; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-session-invalid-record-guessed.sh",
       '  [[ $session_mode_state != invalid ]] || {',
       '  true || {')
# In review mode the seam adds nothing at all -- the general refusal is the one
# that holds for a spelling this wrapper never classified.
mutant("scripts/controller/pi-impl.sh", "pi-mode-extra-args-allowed.sh",
       'if [[ $run_mode == review ]] && (( ${#extra_pi_args[@]} > 0 )); then',
       'if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-mode-extra-args-list-dropped.sh",
       '    if [[ $run_mode == review ]]; then\n      # Review mode owns what the reviewer may DO',
       '    if false; then\n      # Review mode owns what the reviewer may DO')
# The rule paragraph is part of the contract: a launch that cannot read it is
# refused, and the paragraph is what pi actually receives.
mutant("scripts/controller/pi-impl.sh", "pi-mode-rules-file-refusal-dropped.sh",
       'if [[ ! -r $rules_file ]]; then\n'
       '  echo "pi $run_mode prompt rule file is missing or unreadable: $rules_file" >&2\n'
       "  echo '  every launch appends its fixed rule paragraph; a prompt without it is not the contract this wrapper promises' >&2\n"
       '  exit 2\n'
       'fi',
       'if false; then\n'
       '  echo "pi $run_mode prompt rule file is missing or unreadable: $rules_file" >&2\n'
       "  echo '  every launch appends its fixed rule paragraph; a prompt without it is not the contract this wrapper promises' >&2\n"
       '  exit 2\n'
       'fi')
mutant("scripts/controller/pi-impl.sh", "pi-mode-prompt-dropped.sh",
       "printf -v prompt_text '%s\\n%s' \"$prompt_text\" \"$rules_text\"",
       ': # the rule paragraph is not appended')
# P-plat-CTX item 1: the E-021 voluntary yield block is appended to every
# implementer prompt (both prompts of a launch), refused when unreadable or when
# its thresholds are unusable, never carried by a review, and not duplicated
# when the caller already rendered this run's block.
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-append-dropped.sh",
       "if (( yield_block_enabled == 1 )); then",
       'if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-review-mode.sh",
       'if [[ $run_mode == implementer ]]; then\n  yield_block_enabled=1',
       'if true; then\n  yield_block_enabled=1')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-continuation-dropped.sh",
       "  printf -v continue_prompt '%s\\n%s' \"$continue_prompt\" \"$yield_block_text\"",
       ': # the continuation prompt does not carry the yield block')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-file-refusal-dropped.sh",
       '  if [[ ! -r $yield_block_file ]]; then\n'
       '    echo "pi implementer yield block is missing or unreadable: $yield_block_file" >&2\n'
       "    echo '  every implementer prompt carries the voluntary yield rule; a prompt without it is not the contract this wrapper promises' >&2\n"
       '    exit 2\n'
       '  fi',
       '  : # the yield block file is assumed present')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-threshold-guard-dropped.sh",
       "    if [[ ! $e021_threshold =~ ^[0-9]{1,9}$ ]] || (( 10#$e021_threshold <= 0 )); then",
       '    if false; then')
# M4: the two thresholds the prompt renders come from the typed controller snapshot when
# E021_SOFT/E021_HARD are unset, so a launch must not fall back to a literal.
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-policy-ignored.sh",
       '      if ! e021_value=$(policy_threshold "$e021_key"); then',
       '      if ! e021_value=120000; then')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-soft-hard-order-dropped.sh",
       '  if (( 10#$e021_soft > 10#$e021_hard )); then',
       '  if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-own-run-dedupe-dropped.sh",
       '  [[ $prompt_text == *"Your run name is $name, your priming-brief path is $out/$name.prime.md"* ]]; then',
       '  false; then')
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-own-run-dedupe-wrong-run.sh",
       '  [[ $prompt_text == *"Your run name is $name, your priming-brief path is $out/$name.prime.md"* ]]; then',
       '  [[ $prompt_text == *"Your run name is"* ]]; then')
# A resume narrowed to REVIEW after the claim must not carry the block: the
# cached pre-claim decision is re-checked against the current run_mode.
mutant("scripts/controller/pi-impl.sh", "pi-yield-block-post-claim-mode-dropped.sh",
       'if (( yield_block_enabled == 1 )) && [[ $run_mode != implementer ]]; then',
       'if false; then')
# Step 7A: the rule paragraph and the yield block now compose through the packaged blocks
# (`ctl-templates.py`), with the flat md files as the no-agctl fallback. These mutants change the
# fallback mappings in lib.sh (judged through the same `test-pi-impl.sh` cases, which copy the
# helper and run in the fallback-less checkout, and through `test-ctl-templates.py`).
mutant("scripts/controller/lib.sh", "ctl-templates-rules-fallback-wrong.sh",
       '    implementer-prompt-rules.md) role=implementer workflow=implement ;;',
       '    implementer-prompt-rules.md) role=reviewer workflow=review ;;')
mutant("scripts/controller/lib.sh", "ctl-templates-yield-prime-dropped.sh",
       '  out=${out//@E021_PRIME@/"$prime"}',
       '  out=${out//@E021_PRIME@/""}')
mutant("scripts/controller/h-claude-job.sh", "claude-job-rules-text-dropped.sh",
       'controller_rules_text "$rule_file" rules_text',
       'rules_text=""')
# A host's controller.local.env may default a launch, never flip a caller's mode.
mutant("scripts/controller/pi-impl.sh", "pi-mode-local-env-flip.sh",
       'if (( caller_pi_run_mode_set == 1 )); then PI_RUN_MODE=$caller_pi_run_mode; fi',
       ': # the local environment file decides the mode')
# P-plat-26d: every implementer shell has the fixed pi extension, a successful
# preflight before the name is claimed, and no caller extension-control seam.
mutant("scripts/controller/pi-impl.sh", "pi-pidns-args-dropped.sh",
       '  if [[ $pidns_mode == on ]]; then\n    base_pi_args+=(-e "$pidns_extension")\n  fi',
       '  : # the implementer shell extension is omitted')
mutant("scripts/controller/pi-impl.sh", "pi-pidns-project-extensions-enabled.sh",
       '  base_pi_args+=(--no-extensions)',
       '  : # extension discovery stays enabled')
mutant("scripts/controller/pi-impl.sh", "pi-pidns-off-still-wraps.sh",
       '  if [[ $pidns_mode == on ]]; then\n    base_pi_args+=(-e "$pidns_extension")\n  fi',
       '  base_pi_args+=(-e "$pidns_extension")')
mutant("scripts/controller/pi-impl.sh", "pi-pidns-typo-accepted.sh",
       "  *) printf 'ERROR: PI_CTL_PIDNS=%s; use on or off\\n' \"$pidns_mode\" >&2; exit 2 ;;",
       "  *) : ;;")
mutant("scripts/controller/pi-impl.sh", "pi-pidns-preflight-dropped.sh",
       '  if pidns_probe_output=$(/usr/bin/env -u SHELLOPTS -u BASHOPTS "$pidns_wrapper" -c true 2>&1); then',
       '  if true; then')
mutant("scripts/controller/pi-impl.sh", "pi-pidns-extension-check-dropped.sh",
       '  if [[ ! -r $pidns_extension ]]; then\n'
       '    echo "pi PID namespace extension is missing or unreadable: $pidns_extension" >&2\n'
       '    exit 2\n'
       '  fi\n',
       '  : # the extension file is assumed present\n')
mutant("scripts/controller/pi-impl.sh", "pi-pidns-extension-args-allowed.sh",
       '    --extension | --extension=* | -e | --no-extensions | -ne) return 0 ;;',
       '    --extension | --extension=* | -e | --no-extensions | -ne) return 1 ;;')
mutant("scripts/controller/pi-impl.sh", "pi-session-scan-python-not-isolated.sh",
       '  python3 -I - "$1" <<\'PY\'',
       '  python3 - "$1" <<\'PY\'')
mutant("scripts/controller/pi-impl.sh", "pi-run-inspection-python-not-isolated.sh",
       '  python3 -I - "$out/$name.jsonl" "$out/$name.last.txt" <<\'PY\'',
       '  python3 - "$out/$name.jsonl" "$out/$name.last.txt" <<\'PY\'')

mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-user-namespace",
       '  --unshare-user\n  --unshare-pid',
       '  --unshare-pid')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-pid-namespace",
       '  --unshare-pid\n  --die-with-parent',
       '  --die-with-parent')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-die-with-parent",
       '  --die-with-parent\n  --dev-bind / /',
       '  --dev-bind / /')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-root-bind",
       '  --dev-bind / /\n  --perms 0700',
       '  --perms 0700')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-tmux-perms-not-private",
       '  --perms 0700 --tmpfs "$tmux_socket_dir"',
       '  --tmpfs "$tmux_socket_dir"')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-tmux-tmpfs",
       '  --perms 0700 --tmpfs "$tmux_socket_dir"\n',
       '')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-no-docker-api-tmpfs",
       '  --perms 0700 --tmpfs /run/docker-api\n',
       '')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-keeps-docker-host",
       'unset TMUX TMUX_PANE DOCKER_HOST',
       'unset TMUX TMUX_PANE')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-keeps-tmux",
       'unset TMUX TMUX_PANE DOCKER_HOST',
       'unset TMUX_PANE DOCKER_HOST')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-keeps-tmux-pane",
       'unset TMUX TMUX_PANE DOCKER_HOST',
       'unset TMUX DOCKER_HOST')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-keeps-route-keys",
       '    OPENDESIGN_API_KEY*) unset -v "$variable" ;;',
       '    OPENDESIGN_API_KEY*) : ;;')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-strips-one-key-name",
       '    OPENDESIGN_API_KEY*) unset -v "$variable" ;;',
       '    OPENDESIGN_API_KEY_VOLKER) unset -v "$variable" ;;')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-docker-socket-uncovered",
       '  bwrap_args+=(--bind /dev/null "$docker_socket")',
       '  : # Docker socket remains visible')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-fail-open",
       'if [[ $(<"$status_file") != *\'"child-pid"\'* ]]; then',
       'if false; then')
mutant("scripts/controller/pi-pidns-bash-worker.sh", "pi-pidns-command-status-zero",
       'exit "$command_rc"',
       'exit 0')
mutant("scripts/controller/pi-pidns-bash", "pi-pidns-python-startup-unisolated",
       '#!/usr/bin/python3 -IS',
       '#!/usr/bin/python3')
mutant("scripts/controller/pi-pidns-bash", "pi-pidns-signal-dispositions-dropped",
       'signal.signal(signal.SIGPIPE, signal.SIG_DFL)\n'
       'signal.signal(signal.SIGXFSZ, signal.SIG_DFL)',
       '')
# F4 (P-plat-PICTL-FIX): pi-ctl-send.sh writes one extension-shaped envelope.
mutant("scripts/controller/pi-ctl-send.sh", "pi-ctl-send-symlink-ignored.sh",
       '    [[ ! -L $current ]] || refuse "symlink in the state path: $current"',
       '    : # symlinked state path accepted')
mutant("scripts/controller/pi-ctl-send.sh", "pi-ctl-send-not-atomic.sh",
       'mv -- "$message_temp" "$target" || refuse "cannot publish the message to $target"',
       'cp -- "$message_temp" "$target" || refuse "cannot publish the message to $target"')
mutant("scripts/controller/pi-ctl-send.sh", "pi-ctl-send-size-ignored.sh",
       '((body_bytes <= max_send_bytes)) || refuse "message exceeds $max_send_bytes bytes"',
       ': # oversized bodies accepted')
mutant("scripts/controller/pi-ctl-send.sh", "pi-ctl-send-root-check-dropped.sh",
       '    "$repository" | "$repository"/*) refuse "PI_CTL_ROOT must be outside the repository: $root" ;;',
       '    "$repository" | "$repository"/*) : ;;')
mutant("scripts/controller/codex-impl.sh", "codex-force-retire-early.sh",
       'controller_run_claim "$name" || exit 2\nretire_existing=0',
       'controller_run_claim "$name" || exit 2\n'
       '[[ $mode != new || ${CONTROLLER_RUN_FORCE:-0} != 1 ]] || controller_run_retire_records "$name" >/dev/null\n'
       'retire_existing=0')
mutant("scripts/controller/codex-impl.sh", "codex-record-owner-early.sh",
       'controller_run_claim "$name" || exit 2\nretire_existing=0',
       'controller_run_claim "$name" || exit 2\ncontroller_run_record_owner\nretire_existing=0')
mutant("scripts/controller/codex-impl.sh", "codex-record-owner-before-count.sh",
       'auto_limit=${CODEX_AUTO_CONTINUE:-$auto_default}\n',
       'controller_run_record_owner\nauto_limit=${CODEX_AUTO_CONTINUE:-$auto_default}\n')
mutant("scripts/controller/codex-impl.sh", "codex-record-owner-before-accounts.sh",
       'if [[ -n $od_start_kind ]]; then\n  volker_home=',
       'controller_run_record_owner\nif [[ -n $od_start_kind ]]; then\n  volker_home=')
# CTL-23: a claimed name that never started is its own state, told from a
# preflighting wrapper by the kernel lock and from a started run by its stream.
mutant("scripts/controller/job-check.sh", "job-check-not-started-off.sh",
       'if [[ $lock_state == free ]]; then',
       'if [[ $lock_state == never ]]; then')
mutant("scripts/controller/job-check.sh", "job-check-not-started-held.sh",
       'if flock -n "$probe_fd"; then lock_state=free; else lock_state=held; fi',
       'if flock -n "$probe_fd"; then lock_state=free; else lock_state=free; fi')
# A held lock with a dead previous owner's record is a resume still preflighting.
mutant("scripts/controller/job-check.sh", "job-check-died-held-lock.sh",
       'if [[ -n $dead_reason && $lock_state == held ]]; then',
       'if [[ -n $dead_reason && $lock_state == never ]]; then')
mutant("scripts/controller/job-check.sh", "job-check-died-no-probe.sh",
       'if [[ -n $dead_reason ]]; then probe_run_lock "$owner_record"; fi',
       ': # the lock of a dead owner is not probed')
mutant("scripts/controller/job-check.sh", "job-check-not-started-stream.sh",
       '[[ -e $owner_record && ! -s $owner_record && ! -e $run_file ]]',
       '[[ -e $owner_record && ! -s $owner_record ]]')
mutant("scripts/controller/job-check.sh", "job-check-not-started-content.sh",
       '[[ -e $owner_record && ! -s $owner_record && ! -e $run_file ]]',
       '[[ -e $owner_record && ! -e $run_file ]]')
pi_wrapper_with_lib_mutant(
    "pi-run-name-retire-deletes",
    # Two retire lines are byte-identical (the preflight extension sweep and the
    # review-artifact sweep), so the anchor carries the `done < <(...)` that
    # closes the first loop: the mutant must delete the retired records rather
    # than archive them in EITHER sweep, and this keeps it one unique site.
    '    mv -- "$runs/$name.$extension" "$archive/" || return 2\n'
    '  done < <(controller_run_record_extensions)',
    '    rm -f -- "$runs/$name.$extension" || return 2\n'
    '  done < <(controller_run_record_extensions)',
)
mutant("scripts/controller/pi-impl.sh", "pi-prompt-preserve-newlines.sh",
       'IFS= read -r -d \'\' prompt_text < "$prompt" || :',
       'prompt_text=$(<"$prompt")')
mutant("scripts/controller/pi-impl.sh", "pi-unknown-route-guard.sh",
       '  *) echo "unknown PI_ROUTE=$route" >&2; exit 2 ;;',
       '  *) route=deepseek-pi; od_start_kind=auto ;;')
mutant("scripts/controller/pi-impl.sh", "pi-route-sidecar-pinned.sh",
       'volker|github2) route_record=deepseek-pi-$od_account ;;',
       'volker|github2) route_record=deepseek-pi ;;')
mutant("scripts/controller/pi-impl.sh", "pi-resume-recorded-account.sh",
       '        od_start_kind=resume', '        od_start_kind=auto-resume')
mutant("scripts/controller/pi-impl.sh", "pi-provider-account.sh",
       '    provider=opendesign_volker', '    provider=opendesign_github2')
mutant("scripts/controller/pi-impl.sh", "pi-source-auth-env.sh",
       '. "$HOME/.env.ai" >/dev/null 2>&1', 'true')
mutant("scripts/controller/pi-impl.sh", "pi-auth-file-guard.sh",
       'if [[ ! -r $HOME/.env.ai ]]; then', 'if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-auth-source-guard.sh",
       'if ! . "$HOME/.env.ai" >/dev/null 2>&1; then', 'if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-volker-key-guard.sh",
       '    [[ -v OPENDESIGN_API_KEY_VOLKER ]] && (( ${#OPENDESIGN_API_KEY_VOLKER} > 0 )) || {\n      echo "OPENDESIGN_API_KEY_VOLKER is not set by \\$HOME/.env.ai" >&2\n      exit 2\n    }',
       ': # removed selected Volker key guard')
mutant("scripts/controller/pi-impl.sh", "pi-volker-key-xtrace.sh",
       '[[ -v OPENDESIGN_API_KEY_VOLKER ]] && (( ${#OPENDESIGN_API_KEY_VOLKER} > 0 )) || {',
       '[[ -n ${OPENDESIGN_API_KEY_VOLKER:-} ]] || {')
mutant("scripts/controller/pi-impl.sh", "pi-github2-key-xtrace.sh",
       '[[ -v OPENDESIGN_API_KEY_GITHUB2 ]] && (( ${#OPENDESIGN_API_KEY_GITHUB2} > 0 )) || {',
       '[[ -n ${OPENDESIGN_API_KEY_GITHUB2:-} ]] || {')
mutant("scripts/controller/pi-impl.sh", "pi-github2-key-guard.sh",
       '    [[ -v OPENDESIGN_API_KEY_GITHUB2 ]] && (( ${#OPENDESIGN_API_KEY_GITHUB2} > 0 )) || {\n      echo "OPENDESIGN_API_KEY_GITHUB2 is not set by \\$HOME/.env.ai" >&2\n      exit 2\n    }',
       ': # removed selected github2 key guard')
mutant("scripts/controller/pi-impl.sh", "pi-session-sidecar.sh",
       '  printf \'%s\\n\' "$thread_id" > "$out/$name.thread"',
       '  : # omit the pi session sidecar')
# The print first-run branch is pinned by its EXEC line as well: the RPC
# branch of `invoke_pi` carries the same redirection shape, so the bare
# redirection is two mutation targets now, not one (P-plat-3B(a)).
mutant("scripts/controller/pi-impl.sh", "pi-stdin-closed.sh",
       'nice pi "${argv[@]}" -- "$prompt_text" \\\n      < /dev/null > "$stream" 2> "$out/$name.err")',
       'nice pi "${argv[@]}" -- "$prompt_text" \\\n      > "$stream" 2> "$out/$name.err")')
mutant("scripts/controller/pi-impl.sh", "pi-402-outcome.sh",
       'if [[ $stop_reason == error && $usage_limited == 1 ]]; then',
       'if false; then')
mutant("scripts/controller/pi-impl.sh", "pi-error-outcome.sh",
       'elif [[ $stop_reason == error ]]; then\n    echo ERROR',
       'elif false; then\n    echo ERROR')
mutant("scripts/controller/pi-impl.sh", "pi-nonzero-exit-outcome.sh",
       'elif [[ $rc != 0 ]]; then\n    echo ERROR',
       'elif false; then\n    echo ERROR')
# A settled stopReason that is not `stop` must not read as a success.
mutant("scripts/controller/pi-impl.sh", "pi-success-stop-only.sh",
       'elif [[ $stop_reason != stop ]]; then\n    echo INCOMPLETE',
       'elif false; then\n    echo INCOMPLETE')
# A full context window is its own class, decided BEFORE the generic
# not-a-stop branch: dropping the branch folds it back into INCOMPLETE, and
# moving it after the generic branch makes it unreachable.
mutant("scripts/controller/pi-impl.sh", "pi-context-full-missing.sh",
       'elif [[ $stop_reason == length ]]; then', 'elif false; then')
mutant("scripts/controller/pi-impl.sh", "pi-context-full-order.sh",
       '  elif [[ $stop_reason == length ]]; then\n'
       '    # The context window filled: a real end state of a long run, with a DIFFERENT\n'
       '    # remedy from an unattributable stream. Decided before the generic\n'
       '    # not-a-stop branch, and never continued.\n'
       '    echo CONTEXT-FULL\n', '')
# The retry loop must ignore every class but EMPTY-COMPLETION.
mutant("scripts/controller/pi-impl.sh", "pi-context-full-continued.sh",
       "while (( attempt < retry_limit )) && [[ $outcome == EMPTY-COMPLETION ]]; do",
       "while (( attempt < retry_limit )) && [[ $outcome == EMPTY-COMPLETION || $outcome == CONTEXT-FULL ]]; do")
# A final message with a tool call and no text is not a success.
mutant("scripts/controller/pi-impl.sh", "pi-tool-call-no-text-success.sh",
       'elif [[ $has_text != 1 && $has_tool_call == 1 ]]; then', 'elif false; then')
mutant("scripts/controller/pi-impl.sh", "pi-account-block-run.sh",
       'block-run "$od_account"', 'record-thread "$thread_id"')
mutant("scripts/controller/pi-impl.sh", "pi-key-selected-export.sh",
       '    export OPENDESIGN_API_KEY_GITHUB2', '    : # selected key not exported')
mutant("scripts/controller/pi-impl.sh", "pi-key-volker-export.sh",
       '    export OPENDESIGN_API_KEY_VOLKER', '    : # selected key not exported')
mutant("scripts/controller/pi-impl.sh", "pi-key-unselected-unset.sh",
       '    unset OPENDESIGN_API_KEY_VOLKER', '    : # unselected key not removed')
# pi-overwatch: the wrapper's outcome classification, the bounded
# continuation, the liveness sidecar and the read-only liveness report. Each
# mutation turns a state the code must distinguish into its nearest neighbour.

# Classification: an empty final message must not fall through to SUCCESS.
mutant("scripts/controller/pi-impl.sh", "pi-empty-completion-class.sh",
       'elif [[ $has_text != 1 ]]; then',
       'elif false; then')
# A thinking-only message is the same class as an empty one: the check must
# look for text, not for content at all.
mutant("scripts/controller/pi-impl.sh", "pi-thinking-only-class.sh",
       '    "1" if last_text.strip() else "0", "1" if has_tool_call else "0",',
       '    "1" if last_text else "0", "1" if has_tool_call else "0",')
# Uncommitted work must not read as SUCCESS.
mutant("scripts/controller/pi-impl.sh", "pi-uncommitted-class.sh",
       'elif [[ -n $worktree_state ]]; then',
       'elif false; then')
# An unreadable worktree status must fail closed, not read as a clean tree.
mutant("scripts/controller/pi-impl.sh", "pi-status-fail-closed.sh",
       'elif ! worktree_state=$(git -C "$worktree" --no-optional-locks status --porcelain 2>/dev/null); then',
       'elif worktree_state=$(git -C "$worktree" --no-optional-locks status --porcelain 2>/dev/null) && false; then')
# A continuation must write into the run's own stream while it runs.
mutant("scripts/controller/pi-impl.sh", "pi-continue-live-stream.sh",
       'if invoke_pi "$continue_prompt" "$out/$name.jsonl" 0; then',
       'if invoke_pi "$continue_prompt" "$out/.$name.continue.tmp" 0; then')
# A named report that is missing must not read as SUCCESS.
mutant("scripts/controller/pi-impl.sh", "pi-no-report-class.sh",
       'elif [[ -n $report_path && ! -f $report_path ]]; then',
       'elif false; then')
# An unset report path skips the check; it must not be treated as a report that
# exists (the reverse mistake: refusing every run without a report).
mutant("scripts/controller/pi-impl.sh", "pi-report-unset-skips.sh",
       'if [[ -n $report_path ]]; then\n  [[ $report_path == /* ]]',
       'if [[ -z $report_path ]]; then\n  [[ $report_path == /* ]]')
# A worktree that cannot answer git is refused; it must never be read as clean.
mutant("scripts/controller/pi-impl.sh", "pi-worktree-git-fact.sh",
       'if ! git -C "$worktree" rev-parse --is-inside-work-tree >/dev/null 2>&1; then',
       'if false; then')
# The continuation bound: one extra attempt survives a two-attempt bound.
mutant("scripts/controller/pi-impl.sh", "pi-continue-bound.sh",
       'while (( attempt < retry_limit )) && [[ $outcome == EMPTY-COMPLETION ]]; do',
       'while (( attempt <= retry_limit )) && [[ $outcome == EMPTY-COMPLETION ]]; do')
# The continuation is class-specific: no other outcome may be continued.
mutant("scripts/controller/pi-impl.sh", "pi-continue-class.sh",
       'while (( attempt < retry_limit )) && [[ $outcome == EMPTY-COMPLETION ]]; do',
       'while (( attempt < retry_limit )) && [[ $outcome != SUCCESS ]]; do')
# An unparsable bound must be refused, not used.
mutant("scripts/controller/pi-impl.sh", "pi-continue-bound-validation.sh",
       "[[ $retry_limit =~ ^[0-9]+$ ]] || {",
       "true || {")
# The canonical continuation prompt is one file the wrapper must read.
mutant("scripts/controller/pi-impl.sh", "pi-continue-prompt-file.sh",
       'if [[ ! -r $continue_prompt_file ]]; then',
       'if false; then')
# Exhaustion is a distinct word, not the silent intermediate one.
mutant("scripts/controller/pi-impl.sh", "pi-continue-exhausted.sh",
       'if (( attempt > 0 )) && [[ $outcome == EMPTY-COMPLETION ]]; then',
       'if false; then')
# The liveness sidecar must be replaced by rename, never rewritten in place.
mutant("scripts/controller/pi-live.py", "pi-live-atomic.py",
       '        os.replace(temporary, target)',
       '        with target.open("wb") as sink, open(temporary, "rb") as source:\n'
       '            sink.write(source.read())\n'
       '        os.unlink(temporary)')
# A tool call that never ends must still be visible in the snapshot.
mutant("scripts/controller/pi-live.py", "pi-live-tool-in-flight.py",
       '        elif event_type == "tool_execution_start":',
       '        elif event_type == "tool_execution_started":')
# A value that cannot be read stays null rather than being invented.
mutant("scripts/controller/pi-live.py", "pi-live-missing-fact.py",
       '        "uncommitted_files": None if porcelain is None else len(',
       '        "uncommitted_files": 0 if porcelain is None else len(')
# Usage reported before a message completes is the only live token figure.
mutant("scripts/controller/pi-live.py", "pi-live-usage-trend.py",
       '        elif event_type == "message_update":',
       '        elif event_type == "message_update_disabled":')
# CTL-15: a 0 usage report is a report, never a measurement. Publishing it as the
# context size is the defect (a 200k run reads as an empty context).
mutant("scripts/controller/pi-live.py", "pi-live-tokens-zero-as-measurement.py",
       '        if total > 0:', '        if True:')
# CTL-18: progress evidence is stream growth OR kernel counter growth. Without
# the counters a long tool that keeps working but prints nothing reads as hung.
mutant("scripts/controller/pi-live.py", "pi-live-progress-stream-only.py",
       '            if previous is not None and survivor_delta(previous, sample):',
       '            if False:')
# CTL-18 (blocker 1): the summed set is the in-flight TOOL's subtree. The agent
# (a direct child of the wrapper) and the sidecar grow on their own every tick,
# so counting them makes a blocked tool read as working forever.
mutant("scripts/controller/pi-live.py", "pi-live-progress-counts-agent.py",
       '        found, cut = descendants(root, children, limit - len(pids))',
       '        found, cut = descendants(root, children, limit - len(pids))\n        pids.append(root)')
mutant("scripts/controller/pi-live.py", "pi-live-progress-counts-sidecar.py",
       '    pids: list[int] = []\n    truncated = False',
       '    pids: list[int] = [self_pid] if self_pid in table else []\n    truncated = False')
# Any difference is not progress: a decrease and a changed process set are
# baselines. Deciding on "it differs" reintroduces exactly the wrong direction.
mutant("scripts/controller/pi-live.py", "pi-live-progress-any-change.py",
       '        if new_cpu > old_cpu or new_io > old_io:',
       '        if new_cpu != old_cpu or new_io != old_io:')
# CTL-20: an epoch the sidecar could not re-read is NOT a measurement. Lifting
# an epoch older than the in-flight tool up to the tool's own start publishes the
# tool's AGE as its progress age, and HUNG-TOOL is then decided on wall-clock
# alone - the CTL-18 defect in its third form (the fixture's stream grew BEFORE
# the tool started, and the tool's subtree could not be located).
mutant("scripts/controller/pi-live.py", "pi-live-progress-lift-unmeasured.py",
       '    if (\n'
       '        tool_started is not None\n'
       '        and progress_epoch is not None\n'
       '        and progress_epoch < tool_started\n'
       '    ):\n'
       '        progress_epoch = None',
       '    if tool_started is not None and progress_epoch is not None:\n'
       '        if progress_epoch < tool_started:\n'
       '            progress_epoch = tool_started')
# An unreadable /proc must not license the stronger word either: clamping a null
# progress fact up to the tool's start is the same wall-clock rule where nothing
# could be read at all.
mutant("scripts/controller/pi-live.py", "pi-live-progress-null-clamped.py",
       '    if (\n'
       '        tool_started is not None\n'
       '        and progress_epoch is not None\n'
       '        and progress_epoch < tool_started\n'
       '    ):\n'
       '        progress_epoch = None',
       '    if tool_started is not None:\n'
       '        if progress_epoch is None or progress_epoch < tool_started:\n'
       '            progress_epoch = tool_started')
# The MEASURED flag is the reader's licence: a tick that could not read the
# tool's subtree carries the previous epoch forward, so it must say so or the
# carried leftover is read as a measurement.
mutant("scripts/controller/pi-live.py", "pi-live-progress-measured-kept.py",
       '            self.reason = "unread"\n            self.measured = False',
       '            self.reason = "unread"\n            self.measured = self.measured')
# A survivor's growth is progress; the SUM over a changed set is not.
mutant("scripts/controller/pi-live.py", "pi-live-progress-sum-delta.py",
       '    for member in previous.identity & sample.identity:',
       '    for member in sample.identity:')
# A set change must not reset the quiet clock either: resetting the baseline on
# every tick keeps a silently churning tool at LONG-TOOL forever.
mutant("scripts/controller/pi-live.py", "pi-live-progress-churn-resets-baseline.py",
       '            if self.baseline is None:\n'
       '                self.baseline = now',
       '            self.baseline = now')
# A recycled pid number is a different process, so its counters say nothing
# about the one measured before.
mutant("scripts/controller/pi-live.py", "pi-live-progress-pid-recycle.py",
       '        members[(pid, table.get(pid, (0, None))[1])] = (cpu, io)',
       '        members[(pid, None)] = (cpu, io)')
# A tool call's own announcement is a boundary, not evidence.
mutant("scripts/controller/pi-live.py", "pi-live-progress-tool-start.py",
       '        if tool_started:\n            # A tool call',
       '        if False:\n            # A tool call')
# The node cap must be stated, not silent.
mutant("scripts/controller/pi-live.py", "pi-live-progress-silent-cap.py",
       '        truncated = truncated or cut',
       '        truncated = False')
# A tool's own partial output is progress evidence.
mutant("scripts/controller/pi-live.py", "pi-live-tool-output-progress.py",
       '        elif event_type == "tool_execution_update":',
       '        elif event_type == "tool_execution_update_disabled":')
# The wrapper and this sidecar are never steering targets.
mutant("scripts/controller/pi-live.py", "pi-live-steering-includes-wrapper.py",
       '    steering_pids = [] if located is None else located[0]',
       '    steering_pids = [pid for pid in process_table() if pid > 0]')
# A quiet run must read as STALLED at the configured threshold.
mutant("scripts/controller/job-status.sh", "job-status-stall-threshold.sh",
       '    elif since_event is not None and since_event > stall_limit:',
       '    elif since_event is not None and since_event > stall_limit * 10:')
# A long tool call must read as HUNG-TOOL, and before STALLED.
mutant("scripts/controller/job-status.sh", "job-status-hung-tool.sh",
       '    elif tool_seconds is not None and tool_seconds > hung_limit:',
       '    elif False:')
# CTL-18: HUNG-TOOL is age AND absence of progress evidence. Deciding it on the
# tool age alone is exactly the defect (a heavy-but-working tool reads as hung).
mutant("scripts/controller/job-status.sh", "job-status-hung-without-progress.sh",
       '        if progress_age is not None and progress_age > hung_limit:',
       '        if True:')
# An unknown progress fact must not license the stronger word either.
mutant("scripts/controller/job-status.sh", "job-status-progress-unknown-as-hung.sh",
       '        if progress_age is not None and progress_age > hung_limit:',
       '        if progress_age is None or progress_age > hung_limit:')
# CTL-20: the reader must take the producer's MEASURED flag, not the epoch it
# carried: an unmeasured leftover printed as a progress age licenses HUNG-TOOL
# on the tool's age alone.
mutant("scripts/controller/job-status.sh", "job-status-progress-unmeasured-as-measured.sh",
       '    progress_unknown = progress_flag is not True',
       '    progress_unknown = False')
# Absence of the flag is not a measurement: a payload that predates it must not
# be read as if it had certified the epoch.
mutant("scripts/controller/job-status.sh", "job-status-progress-absent-flag-as-measured.sh",
       '    progress_unknown = progress_flag is not True',
       '    progress_unknown = progress_flag is False')
# The row must name the tool's command and the exact child pid to steer.
mutant("scripts/controller/job-status.sh", "job-status-hung-tool-command.sh",
       '        tool_text += f" cmd={tool_command[:80]}"',
       '        tool_text += ""')
mutant("scripts/controller/job-status.sh", "job-status-steer-target.sh",
       '        tool_text += f" steer={steer}"',
       '        tool_text += ""')
# CTL-16: before the run's own first commit the age belongs to the base commit,
# so it must not be printed as this run's.
mutant("scripts/controller/job-status.sh", "job-status-since-commit-unqualified.sh",
       '    elif ahead == 0:\n        commit_text = "no-commits-yet"',
       '    elif ahead == 0:\n        commit_text = f"{show(age(payload.get(\'last_commit_epoch\')))}s"')
# CTL-15: the last zero usage report must never stand in for the context size.
mutant("scripts/controller/job-status.sh", "job-status-tokens-last-report.sh",
       "        f\"tokens-last-report={show(payload.get('latest_total_tokens_last_report'))} \"",
       "        f\"tokens-last-report={show(payload.get('latest_total_tokens'))} \"")
# A dead wrapper with no .done must not read as ACTIVE.
mutant("scripts/controller/job-status.sh", "job-status-wrapper-dead.sh",
       '    wrapper_dead = verdict == "dead"',
       '    wrapper_dead = False')
# A finished run must be read from its marker, never from a live snapshot.
mutant("scripts/controller/job-status.sh", "job-status-finished.sh",
       '    if (runs_dir / f"{name}.done").is_file():',
       '    if False:')
# L3' (r2): the three .done readers share ONE rule -- the verdict is any line
# of the marker that CONTAINS it. job-status used to scan lines 2+ only, so a
# marker whose line 1 carries the verdict (the launcher's no-marker fallback,
# `EXIT=5 OUTCOME=REVIEW-BUDGET`) was named only because line 1 was printed
# verbatim; the class word was never put in front of it the way ctl-status does.
mutant("scripts/controller/job-status.sh", "job-status-verdict-scan-line1.sh",
       '        if any(verdict in line for line in marker):',
       '        if any(verdict in line for line in marker[1:]):')
# A run without a snapshot must say so instead of reading as healthy.
mutant("scripts/controller/job-status.sh", "job-status-no-live.sh",
       '    if not live_path.is_file():',
       '    if False:')
# The documented defaults (600 s quiet, 1800 s in one tool call) must hold when
# no environment override is given.
mutant("scripts/controller/.env.controller", "job-status-default-stall.sh",
       'JOB_STATUS_STALL_SECONDS=600', 'JOB_STATUS_STALL_SECONDS=6000')
mutant("scripts/controller/.env.controller", "job-status-default-hung.sh",
       'JOB_STATUS_HUNG_TOOL_SECONDS=1800', 'JOB_STATUS_HUNG_TOOL_SECONDS=18000')
# Liveness is the OWNER RECORD's verdict, not `kill -0` on the payload's pid:
# a recycled pid answers "alive" for a stranger.
mutant("scripts/controller/job-status.sh", "job-status-owner-record-ignored.sh",
       '    verdict, detail = owner_verdict(owner, wrapper_pid)', 
       '    verdict, detail = ("alive", None) if pid_alive(wrapper_pid) else ("dead", "gone")')
# A dead wrapper with a LIVE agent is its own state and must be named.
mutant("scripts/controller/job-status.sh", "job-status-orphan-agent-unnamed.sh",
       '        pid_text += " wrapper-dead-agent-alive"',
       '        pid_text += ""')
mutant("scripts/controller/job-status.sh", "job-status-orphan-agent-scan.sh",
       '        ancestors = agent_processes(worktree_of(name))',
       '        ancestors = []')
# The stale dead sidecar must not be the newest event: the stream's mtime is.
mutant("scripts/controller/job-status.sh", "job-status-dead-sidecar-event.sh",
       '            since_event = stream_age',
       '            since_event = since_event')
mutant("scripts/controller/job-check.sh", "job-check-thread-recovery.sh",
       '      thread_id=$(recover_thread_from_stream "$CONTROLLER_RUNS_DIR/$run.jsonl") || thread_id=\'\'',
       '      thread_id=\'\'')

# The states list and the steering action are user-facing facts, so a document
# that lost them must fail its own content check.
mutant("scripts/controller/README.md", "README-long-tool-state.md",
       '**`LONG-TOOL` and `HUNG-TOOL` are different words on purpose**',
       '**One age threshold covers every slow tool call**')
mutant("scripts/controller/README.md", "README-steering-action.md",
       'prints as `steer=` — never the wrapper',
       'prints as `steer=` — and the wrapper once it also looks idle')
mutant("scripts/controller/README.md", "README-died-state.md",
       '`DIED (wrapper pid <pid> gone, no .done)` as a red flag',
       '`RUNNING (no .done)` as a red flag')
mutant("scripts/controller/README.md", "README-pi-route-table.md",
       '| `deepseek-pi` | `pi-impl.sh` | Favored Open Design route; alternates available accounts. |',
       '| `deepseek-pi` | `pi-impl.sh` | Route. |')
mutant("scripts/controller/docs/DESIGN-GUIDE.md", "DESIGN-long-tool-rationale.md",
       '**Why `LONG-TOOL` exists as its own word.**',
       '**Why one word covers every slow tool call.**')
mutant("scripts/controller/docs/DESIGN-GUIDE.md", "DESIGN-pi-402-classification.md",
       'Pi 1.5.0 can report a provider 402 in the final assistant `message_end` event',
       'Pi 1.5.0 reports provider errors outside the final assistant `message_end` event')
mutant("scripts/controller/docs/CONSUMERS.md", "CONSUMER-steering-target.md",
       'Kill `8451`, not `8123`.',
       'Kill the wrapper `8123` to stop the tool.')
mutant("scripts/controller/docs/CONSUMERS.md", "CONSUMER-codex-marker-shape.md",
       '`EXIT=<n> OUTCOME=CODE-EXIT AUTORESUME=<k> EFFORT=<value>`',
       '`EXIT=<n> AUTORESUME=<k>`')
mutant("scripts/controller/docs/CONSUMERS.md", "CONSUMER-pi-thinking-not-recorded.md",
       'Pi records no thinking level in its `.done` marker.',
       'Pi records its thinking level in its `.done` marker.')
mutant("scripts/controller/docs/CONSUMERS.md", "CONSUMER-pi-launch-route.md",
       '`deepseek-pi` is the favored Pi route',
       '`deepseek-pi` is unavailable in the Pi route selector.')
account_helper_mutant(
    'od-pi-402-reset-detection',
    'return coding_plan_reset(error)',
    'return False, None',
)
account_helper_mutant(
    'od-pi-session-event-id',
    'if isinstance(event, dict) and event.get("type") == "session":',
    'if False:',
)
account_helper_mutant(
    'od-pi-route-thread-map',
    '"deepseek-pi-volker": "volker",',
    '"deepseek-pi-volker": "github2",',
)
account_helper_mutant(
    'od-pi-blocked-account-selection',
    'return [account for account in ACCOUNTS if state[account]["blocked_until_epoch"] <= now]',
    'return list(ACCOUNTS)',
)
account_helper_mutant(
    'od-pi-resume-blocked-fallback',
    '    return other',
    '    return account',
)
account_helper_mutant(
    'od-pi-resume-both-blocked-exit',
    '        raise SystemExit(3)\n    return other',
    '        return account\n    return other',
)
account_helper_mutant(
    'od-pi-unknown-reset-default',
    'observed_until = time.time() + block_seconds',
    'observed_until = time.time()',
)

account_helper_mutant(
    "od-blocked-account-selection",
    'return [account for account in ACCOUNTS if state[account]["blocked_until_epoch"] <= now]',
    'return list(ACCOUNTS)',
)
account_helper_mutant(
    "od-prefer-expiring-window",
    'if prefer_expiring == "1":',
    'if False:',
)
account_helper_mutant(
    "od-preference-value-guard",
    'if prefer_expiring not in ("0", "1"):',
    'if False:',
)
account_helper_mutant(
    "od-insufficient-balance-detection",
    'if current.get("code") == "insufficient_balance":',
    'if False:',
)
account_helper_mutant(
    "od-unknown-reset-default-block",
    'if reset is None:\n            block_seconds = unknown_block_seconds()',
    'if False:\n            block_seconds = unknown_block_seconds()',
)
account_helper_mutant(
    "od-unknown-reset-knob",
    'raw = os.environ.get(\n        "CONTROLLER_OD_UNKNOWN_BLOCK_SECONDS", str(DEFAULT_UNKNOWN_BLOCK_SECONDS)\n    )',
    'raw = str(DEFAULT_UNKNOWN_BLOCK_SECONDS)',
)
account_helper_mutant(
    "od-unknown-block-invalid-value-fallback",
    'seconds = DEFAULT_UNKNOWN_BLOCK_SECONDS',
    'seconds = 0',
)
account_helper_mutant(
    "od-preserve-later-block",
    '        previous_until = state[account]["blocked_until_epoch"]\n        blocked_until = max(previous_until, observed_until)',
    '        previous_until = state[account]["blocked_until_epoch"]\n        blocked_until = observed_until',
)
account_helper_mutant(
    "od-manual-resume-blocked-fallback",
    '    if state[account]["blocked_until_epoch"] <= now:\n        return account',
    '    if True:\n        return account',
)
account_helper_mutant(
    "od-catalog-guard-before-start-record",
    '            ensure_catalog_safe(catalogs[selected])\n            record_start(state, selected)\n            if thread_id:\n                state["threads"][thread_id] = selected',
    '            record_start(state, selected)\n            if thread_id:\n                state["threads"][thread_id] = selected',
)
account_helper_mutant(
    "od-resume-blocked-fallback",
    '    return other',
    '    return account',
)
account_helper_mutant(
    "od-reject-unknown-state-fields",
    'if not isinstance(entry, dict) or set(entry) - FIELDS:',
    'if not isinstance(entry, dict):',
)
account_helper_mutant(
    "od-numeric-state-fields",
    'if isinstance(value, bool) or not isinstance(value, (int, float)):',
    'if False:',
)
account_helper_mutant(
    "od-both-blocked-exit-code",
    '    if not candidates:\n        earliest = min(state[account]["blocked_until_epoch"] for account in ACCOUNTS)\n        print(\n            "both Open Design accounts are blocked; earliest reset is " + format_epoch(earliest),\n            file=sys.stderr,\n        )\n        raise SystemExit(3)',
    '    if not candidates:\n        earliest = min(state[account]["blocked_until_epoch"] for account in ACCOUNTS)\n        print(\n            "both Open Design accounts are blocked; earliest reset is " + format_epoch(earliest),\n            file=sys.stderr,\n        )\n        raise SystemExit(2)',
)
account_helper_mutant(
    "od-state-path-absolute-guard",
    'if not path.is_absolute():',
    'if False:',
)
account_helper_mutant(
    "od-gateway-text-detection",
    'match = GATEWAY_402.match(message)',
    'match = None',
)
account_helper_mutant(
    "od-gateway-text-anchor",
    'GATEWAY_402_PREFIX.match(message) is None',
    'GATEWAY_402.search(message) is None',
)
account_helper_mutant(
    "od-gateway-text-event-type",
    'if not isinstance(event, dict) or event.get("type") not in ("error", "turn.failed"):',
    'if not isinstance(event, dict):',
)
mutant("scripts/controller/lib.sh", "usage-retry-gateway-text.sh",
       'match = gateway_402.match(message) if isinstance(message, str) else None',
       'match = None')
mutant("scripts/controller/lib.sh", "usage-retry-gateway-anchor.sh",
       'match = gateway_402.match(message) if isinstance(message, str) else None',
       'match = gateway_402.search(message) if isinstance(message, str) else None')
mutant("scripts/controller/lib.sh", "usage-retry-gateway-event-type.sh",
       'if not isinstance(event, dict) or event.get("type") not in ("error", "turn.failed"):',
       'if not isinstance(event, dict):')
account_helper_mutant(
    "od-exclusive-state-flock",
    'fcntl.flock(stream.fileno(), fcntl.LOCK_EX)',
    'fcntl.flock(stream.fileno(), fcntl.LOCK_SH)',
)

queue_source = repo / "scripts/netcup/runner/host-sat-queue.sh"


def queue_with_lib_variant(name: str, before: str, after: str) -> Path:
    variant = root / f"mutants-{name}"
    controller_dir = variant / "scripts/controller"
    runner_dir = variant / "scripts/netcup/runner"
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return runner_dir / "host-sat-queue.sh"
    controller_dir.mkdir(parents=True)
    runner_dir.mkdir(parents=True)
    queue = runner_dir / "host-sat-queue.sh"
    shutil.copy2(queue_source, queue)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, controller_dir, record=False)
    return queue


queue_with_lib_variant(
    "host-alias",
    'if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):',
    'if not isinstance(name, str):',
)
queue_with_lib_variant(
    "queue-lane-shape",
    'isinstance(x, str) and x.count("|") == 1 and "\\n" not in x and "\\r" not in x\n        and all(part.strip() for part in x.split("|", 1))',
    'isinstance(x, str) and "|" in x',
)
mutant("scripts/controller/lib.sh", "gate-run-profile-default.sh",
       "controller_run_gate_profile_default() {\n  printf 'off\\n'", "controller_run_gate_profile_default() {\n  printf 'on\\n'")
mutant("scripts/controller/gate-run.sh", "gate-run-profile-override.sh",
       'export RUN_GATE_PROFILE=${RUN_GATE_PROFILE:-$(controller_run_gate_profile_default)}', 'export RUN_GATE_PROFILE=off')
mutant("scripts/controller/remote-gate.sh", "remote-gate-identity.sh",
       'api_check >/dev/null 2>&1 || die "provider identity', 'true || die "provider identity')
mutant("scripts/controller/remote-gate.sh", "remote-gate-allow-list.sh",
       '  *" $host "*) ;;', '  *) ;;')
mutant("scripts/controller/remote-gate.sh", "remote-gate-project-dir-guard.sh",
       '[[ $pdir != /* && $pdir != *..* ]] ||', 'true ||')
# AGC-55: the round-up is now TWO round-ups (memory MiB and measured CPU cores into whole slots), and both
# live in the weight heredoc's `emit`. This pins the MEMORY one: flooring it loses the slot a measured peak
# expects (the witness is a measured 1073 MiB lane, whose 1234 MiB needs two slots and gets one when floored).
mutant("scripts/controller/remote-gate.sh", "remote-gate-slot-roundup.sh",
       '    mem_need = max(1, math.ceil(round(mem / unit, 6)))',
       '    mem_need = max(1, math.floor(round(mem / unit, 6)))')
mutant("scripts/controller/remote-gate.sh", "remote-gate-weight-min.sh",
       '    mem = min(cands)', '    mem = max(cands)')
# A10/CTL-62: the lane-local cgroup oom_kill line is the ONLY OOM attribution; a shared
# slice delta is a warning. n = the mutant restores the slice-delta attribution o = the
# lane-local signal is ignored p = any cgroup event (pids.max too) counts as an OOM.
mutant("scripts/controller/remote-gate.sh", "remote-gate-oom-delta.sh",
       '(( oomd > 0 ))', '(( oomd > 5 ))')
mutant("scripts/controller/remote-gate.sh", "remote-gate-oom-slice-attribution.sh",
       'if (( run_created && rc != 0 )) && (( lane_oom )); then',
       'if (( run_created && rc != 0 )); then')
mutant("scripts/controller/remote-gate.sh", "remote-gate-oom-lane-local-ignored.sh",
       "  lane_oom=1", "  lane_oom=0  # lane-local OOM line ignored")
mutant("scripts/controller/remote-gate.sh", "remote-gate-oom-any-cgroup-event.sh",
       "   && grep -q 'memory.events oom_kill +' <<< \"$rg_line\"; then",
       "   && grep -q 'cgroup resource event during execution' <<< \"$rg_line\"; then")
# A6: without the seam, the helper reaches WHATEVER tmux server the caller's environment
# selected, so ctl-compact.py's preflight covers a different pane than the one that gets keys.
# compact-resume.sh sources resume-lib.sh from ITS OWN directory, so the mutant is a
# variant directory carrying both (the queue_with_lib_variant pattern), not a lone file.
def pane_exit_script_mutant(name: str, before: str, after: str) -> Path:
    """A `lib.sh` mutant judged through a variant DIRECTORY holding ctl-pane.sh + the mutated lib.

    CTL-239: `controller_pane_exit_shell_hook` and `controller_pane_harness_exited` live in lib.sh,
    which ctl-pane.sh sources from its own directory; test-pane-exit-shell.sh addresses a
    `CTL_PANE_SCRIPT` copy and sources the lib beside it, so the mutation is exercised there.
    """
    variant = controller / f"pane-exit-shell-{name}"
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "ctl-pane.sh"
    variant.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "scripts/controller/ctl-pane.sh", variant / "ctl-pane.sh")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "ctl-pane.sh"


def resume_socket_variant() -> Path:
    variant = root / "mutants-resume-socket-ignored" / "scripts/controller"
    if not claim_mutant("scripts/controller/resume-lib.sh", variant, directory=True):
        return variant / "compact-resume.sh"
    variant.mkdir(parents=True)
    shutil.copy2(repo / "scripts/controller/compact-resume.sh", variant / "compact-resume.sh")
    shutil.copy2(repo / "scripts/controller/lib.sh", variant / "lib.sh")
    copy_config(variant)
    mutant("scripts/controller/resume-lib.sh", "resume-lib.sh",
           '    command tmux -S "$socket" "$@"',
           '    command tmux "$@"; : ignored -S seam', variant, record=False)
    return variant / "compact-resume.sh"


resume_socket_variant()
# A10 (2026-12-14): the old `remote-gate-budget-verdict` mutant guarded the OOM branch with
# `[[ $rg_verdict != BUDGET_EXCEEDED ]]`, which became UNREACHABLE once lane_oom required
# `$rg_verdict == ERROR`. It survived by equivalence, not by a surviving defect, so the guard
# was removed and the mutant with it. A budget verdict now keeps its code through the
# `rg_verdict == ERROR` condition itself; `test-remote-gate.sh` still witnesses that
# (`budget`, `budgetoom`, `shard-budget` cases).
mutant("scripts/controller/remote-gate.sh", "remote-gate-verdict-anchor.sh",
       'if (accepted && index($0, prefix) == 1) line = $0',
       'if (accepted && index($0, prefix) >= 1) line = $0')
mutant("scripts/controller/remote-gate.sh", "remote-gate-verdict-shard.sh",
       '      if (!accepted && index(candidate, shard_prefix) == 1) {',
       '      if (0) {')
mutant("scripts/controller/remote-gate.sh", "remote-gate-commit-binding.sh",
       'if [[ ${checked:-0} -ge 1 ]]; then', 'if false; then')
mutant("scripts/controller/remote-gate.sh", "remote-gate-commit-binding-unanchored.sh",
       '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z checkout',
       'checkout')
mutant("scripts/controller/remote-gate.sh", "remote-gate-slot-descriptors.sh",
       '( close_slots; cd "$wt" &&', '( cd "$wt" &&')
mutant("scripts/controller/remote-gate.sh", "remote-gate-base-forward.sh",
       '[[ -z $base ]] || run_args+=(--base "$base")', ': # base dropped')
mutant("scripts/controller/remote-gate.sh", "remote-gate-api-override.sh",
       'if [[ -n ${CONTROLLER_REMOTE_API_CHECK:-} ]]; then', 'if false; then')
# The switch, as remote-gate.sh reads it: ignoring the value (always off) and accepting any
# non-boolean value (the `maybe` refusal is what pins the vocabulary).
mutant("scripts/controller/remote-gate.sh", "remote-gate-api-switch-ignored.sh",
       'provider_api_check=$(controller_flag_state CONTROLLER_HOST_API_CHECK_REQUIRED) || exit 2',
       'provider_api_check=off')
mutant("scripts/controller/remote-gate.sh", "remote-gate-api-switch-lax.sh",
       'provider_api_check=$(controller_flag_state CONTROLLER_HOST_API_CHECK_REQUIRED) || exit 2',
       "case ${CONTROLLER_HOST_API_CHECK_REQUIRED:-} in ''|*[!0a-zA-Z]*) provider_api_check=off ;; *) provider_api_check=on ;; esac")
mutant("scripts/controller/remote-gate.sh", "remote-gate-runner-ref.sh",
       '    die "cannot read scripts/netcup/runner/remote-gate.py from $runner_ref" 3', '    : # unreadable runner ignored')
mutant("scripts/controller/remote-gate.sh", "remote-gate-base-passthrough.sh",
       '    --base|--base=*)', '    --base-never|--base-never=*)')
mutant("scripts/controller/remote-gate.sh", "remote-gate-base-twice.sh",
       "      [[ -z $base ]] || die '--base given twice (option and pass-through)'", '      : # a second base is accepted')
mutant("scripts/controller/remote-gate.sh", "remote-gate-name-truncates-pid.sh",
       'name="rgw-${ts}-p$$-${safe}-${host}"; name=${name:0:60}',
       'name="rgw-${safe}-${ts}-${host}-p$$"; name=${name:0:60}')
mutant("scripts/controller/remote-gate.sh", "remote-gate-private-out-dir.sh",
       'run_args=(--hosts-file "$hosts_file" --out-dir "$out" run',
       'run_args=(--hosts-file "$hosts_file" --out-dir "$workroot/private" run')
for _name, _before, _after in (
    ("old-env-silent", '[[ -z ${!old_name:-} ]] || echo', 'true || echo'),
    ("old-env-one-dropped", " REMOTE_GATE_DRYRUN:CONTROLLER_REMOTE_DRYRUN \\\n", " \\\n"),
    ("old-env-py-name", "REMOTE_GATE_PY:CONTROLLER_REMOTE_PYTHON ", "REMOTE_GATE_PY:CONTROLLER_REMOTE_GATE_PY "),
    ("old-env-dry-hold", " REMOTE_GATE_DRY_HOLD:CONTROLLER_REMOTE_DRY_HOLD; do", "; do"),
    ("weights-unreadable-silent", "except FileNotFoundError:\n    pass", "except OSError:\n    pass"),
    ("weights-missing-warns", "except FileNotFoundError:\n    pass", "except KeyError:\n    pass"),
    ("repo-name-default", '--repo "${CONTROLLER_REMOTE_REPO_NAME:?CONTROLLER_REMOTE_REPO_NAME is not set: it comes from scripts/controller/.env.controller (vbpub in the shipped default)}"', '--repo "not-vbpub"'),
    ("snapshot-fixed-name", 'rg_tmp=$(mktemp "$rg.XXXXXX") || die "cannot create a temporary runner snapshot beside $rg" 3', 'rg_tmp=$rg.new'),
    ("snapshot-leftover", '    rm -f -- "$rg_tmp"\n    die "cannot read scripts', '    die "cannot read scripts'),
):
    mutant("scripts/controller/remote-gate.sh", f"remote-gate-{_name}.sh", _before, _after)
mutant("scripts/netcup/runner/remote-gate.py", "remote-gate-base-after-pass-through.py",
       'args=("$LANE")\n[[ -n $BASE_SHA ]] && args+=(--base "$BASE_SHA")\nif (( ${#EXTRA[@]} )); then args+=(-- "${EXTRA[@]}"); fi',
       'args=("$LANE")\nif (( ${#EXTRA[@]} )); then args+=(-- "${EXTRA[@]}"); fi\n[[ -n $BASE_SHA ]] && args+=(--base "$BASE_SHA")',
       runner)
mutant("scripts/netcup/runner/remote-gate.py", "remote-gate-collect-unbound-pass.py",
       'if verdict == "PASS" and not job_binds_sha(job_log, meta["sha"]):',
       'if False:',
       runner)
# chain-run.sh: the generic chain wrapper that replaces the per-package chain-*.sh files.
chain_gate_run = 'gate_run=${CONTROLLER_GATE_RUN_SCRIPT:-$SCRIPT_DIR/gate-run.sh}'
mutant("scripts/controller/chain-run.sh", "chain-run-log-name.sh",
       'log=$CONTROLLER_LOGS_DIR/$prefix-$lane.log', 'log=$CONTROLLER_LOGS_DIR/$lane.log')
mutant("scripts/controller/chain-run.sh", "chain-run-remote-log-name.sh",
       'log=$CONTROLLER_LOGS_DIR/$prefix-remote-$lane.log', 'log=$CONTROLLER_LOGS_DIR/$prefix-$lane.log')
mutant("scripts/controller/chain-run.sh", "chain-run-marker-text.sh",
       'write_marker CHAIN-DONE', 'write_marker DONE')
mutant("scripts/controller/chain-run.sh", "chain-run-stale-marker.sh",
       'rm -f -- "$marker"', ': # stale marker kept')
mutant("scripts/controller/chain-run.sh", "chain-run-head-pin.sh",
       '[[ -n $want && $want == "$head" ]] ||', 'true ||')
mutant("scripts/controller/chain-run.sh", "chain-run-dirty-tree.sh",
       "[[ -z $dirty ]] ||", "true ||")
mutant("scripts/controller/chain-run.sh", "chain-run-stop-on-fail.sh",
       'if (( lane_rc != 0 && stop_on_fail )); then', 'if false; then')
mutant("scripts/controller/chain-run.sh", "chain-run-stop-without-flag.sh",
       'if (( lane_rc != 0 && stop_on_fail )); then', 'if (( lane_rc != 0 )); then')
mutant("scripts/controller/chain-run.sh", "chain-run-remote-base.sh",
       '[[ -z $base ]] || cmd+=(--base "$base")', ': # base dropped')
mutant("scripts/controller/chain-run.sh", "chain-run-remote-commit.sh",
       '"$subdir" "$lane" "$head")', '"$subdir" "$lane" HEAD)')
mutant("scripts/controller/chain-run.sh", "chain-run-remote-head-lookup.sh",
       'if [[ -n $head_pin ]] || (( want_remote )); then', 'if [[ -n $head_pin ]]; then')
mutant("scripts/controller/chain-run.sh", "chain-run-remote-host-ambiguity.sh",
       '(( ${#allowed[@]} == 1 )) ||', 'true ||')
mutant("scripts/controller/chain-run.sh", "chain-run-launcher-check.sh",
       '(( ! want_local )) || [[ -x $gate_run ]] || refuse', 'true || refuse')
mutant("scripts/controller/chain-run.sh", "chain-run-subdir-guard.sh",
       '[[ $subdir != /* && $subdir != *..* ]] ||', 'true ||')
mutant("scripts/controller/chain-run.sh", "chain-run-lane-name-guard.sh",
       '[[ $spec =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || refuse', 'true || refuse')
mutant("scripts/controller/chain-run.sh", "chain-run-lane-cwd.sh",
       '(cd -- "$worktree/$subdir" && "$gate_run" "$lane")', '(cd -- "$worktree" && "$gate_run" "$lane")')
mutant("scripts/controller/chain-run.sh", "chain-run-default-launcher.sh",
       chain_gate_run, 'gate_run=${CONTROLLER_GATE_RUN_SCRIPT:-$SCRIPT_DIR/gate-run-missing.sh}')
mutant("scripts/controller/chain-run.sh", "chain-run-export-image.sh",
       chain_gate_run, 'export RUN_GATE_TESTER_UNIFIED_IMAGE=pinned-tag\n' + chain_gate_run)
mutant("scripts/controller/chain-run.sh", "chain-run-export-socket.sh",
       chain_gate_run, 'export CGPROFILE_CONTROL_SOCKET=/run/profiler.sock\n' + chain_gate_run)
mutant("scripts/controller/chain-run.sh", "chain-run-profile-default.sh",
       chain_gate_run, 'export RUN_GATE_PROFILE=off\n' + chain_gate_run)
mutant("scripts/controller/chain-run.sh", "chain-run-unset-env.sh",
       'for name in ${unset_names[@]+"${unset_names[@]}"}; do unset "$name"; done', ':')
mutant("scripts/controller/chain-run.sh", "chain-run-unset-env-name.sh",
       '--unset-env) [[ $# -ge 2 && $2 =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || usage;', '--unset-env) [[ $# -ge 2 ]] || usage;')


# ctl-doctor.sh: one hand mutant per check; the lib.sh read-only/configured-path mutants ship beside their own doctor copy.
def doctor_with_lib_mutant(name: str, before: str, after: str) -> Path:
    variant = controller / name
    if not claim_mutant("scripts/controller/lib.sh", variant, directory=True):
        return variant / "ctl-doctor.sh"
    variant.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "scripts/controller/ctl-doctor.sh", variant / "ctl-doctor.sh")
    shutil.copy2(repo / "scripts/controller/ctl-hygiene.sh", variant / "ctl-hygiene.sh")
    copy_config(variant)
    mutant("scripts/controller/lib.sh", "lib.sh", before, after, variant, record=False)
    return variant / "ctl-doctor.sh"


for _name, _before, _after in (
    ("tool-flock-severity", "tool_check flock FAIL util-linux", "tool_check flock WARN util-linux"),
    ("tool-docker-severity", "tool_check docker WARN 'a docker CLI'", "tool_check docker FAIL 'a docker CLI'"),
    ("home-missing", "if [[ ! -d $home_in ]]; then", "if false; then"),
    ("env-missing", "if [[ ! -f $env_file ]]; then", "if false; then"),
    ("env-syntax", 'if ! bash -n "$env_file" 2>/dev/null; then', "if false; then"),
    ("env-stray", "if [[ -n $stray ]]; then", "if false; then"),
    ("hosts-missing", "if [[ ! -f $file ]]; then", "if false; then"),
    ("hosts-ssh-shape", "if not strings(row.get(key)):", "if False:"),
    ("hosts-guard", 'if not isinstance(row.get("guard"), str) or not row["guard"].strip():', "if False:"),
    ("hosts-lanes-shape", 'or not all(isinstance(x, str) and x.count("|") == 1 and', "or not all(isinstance(x, str) and"),
    ("hosts-lanes-warn", "if lanes is None:", "if False:"),
    ("hosts-api-exec", "if not full or not os.path.isfile(full) or not os.access(full, os.X_OK):", "if False:"),
    ("hosts-key-missing", 'if not os.path.isfile(full):\n                out("FAIL", f"{where}:key"', 'if False:\n                out("FAIL", f"{where}:key"'),
    ("hosts-key-mode", "elif os.stat(full).st_mode & 0o077:", "elif False:"),
    ("hosts-pin", "elif not os.path.isfile(full):\n                out(\"FAIL\", f\"{where}:pin\"", "elif False:\n                out(\"FAIL\", f\"{where}:pin\""),
    ("hosts-pin-devnull", "if os.path.normpath(full) == os.devnull:", "if False:"),
    ("hosts-pin-devnull-ok", "                bad = True   # no OK line: the pin is not in place\n", ""),
    ("hosts-strict", "if not strict:", "if False:"),
    ("hosts-nopin", "if not pins:", "if False:"),
    ("hosts-leak", '"ssh does not set StrictHostKeyChecking=yes"', 'f"ssh does not set StrictHostKeyChecking=yes {argv}"'),
    ("allow-unknown", "if name not in hosts:", "if False:"),
    ("allow-unset", "if not names:", "if False:"),
    ("remote-file-split", 'if [[ $remote_file == "$hosts_file" ]]; then', "if true; then"),
    ("image-absent", "elif [[ $inspect_err == *'No such image'* ]]; then", "elif false; then"),
    ("image-exact-name", """docker image inspect --format '{{.Id}}' "$image" 2>&1""", """docker image inspect --format '{{.Id}}' "${image%%:*}" 2>&1"""),
    ("image-unreachable", 'record WARN image "docker is unreachable', 'record FAIL image "docker is unreachable'),
    ("image-no-docker", "elif ! command -v docker >/dev/null 2>&1; then", "elif false; then"),
    ("image-toml", "if [[ -z $image ]]; then", "if false; then"),
    ("pinned-warn", "if [[ -n $pinned_files ]]; then", "if false; then"),
    ("pinned-logs", "--exclude-dir=logs ", ""),
    ("pinned-scan", '[[ ${#scan_dirs[@]} -eq 0 ]] || scan_roots+=("${scan_dirs[@]}")', ":"),
    ("pinned-home", 'scan_roots=("$CONTROLLER_HOME")', "scan_roots=()"),
    ("profile-default", 'run_gate_profile=${RUN_GATE_PROFILE:-$(controller_run_gate_profile_default)}', 'run_gate_profile=off'),
    ("gate-lock-unset", "another directory'; fi\n  if [[ -z $path ]]; then", "another directory'; fi\n  if false; then"),
    ("gate-lock-absolute", "elif [[ $path != /* ]]; then", "elif false; then"),
    ("gate-lock-parent", "if [[ -d $parent && -w $parent ]]; then record OK", "if true; then record OK"),
    ("gate-lock-distinct", '[[ -n ${slot_paths[slot]:-} && ${slot_paths[slot]:-} == "${slot_paths[other]:-}" ]] || continue', "continue"),
    ("gate-slots-invalid", 'if [[ $gate_slots =~ ^[1-8]$ ]]; then', "if true; then"),
    ("gate-slots-print", 'record INFO gate-slots "effective local gate slots: $gate_slots (CONTROLLER_GATE_SLOTS)"',
     'record INFO gate-slots "effective local gate slots: 2 (CONTROLLER_GATE_SLOTS)"'),
    ("gate-slots-default-print", "if [[ -z ${CONTROLLER_GATE_SLOTS:-} ]]; then record INFO gate-slots", "if false; then record INFO gate-slots"),
    ("gate-slots-leak", "'CONTROLLER_GATE_SLOTS is not an integer from 1 to 8: gate-run.sh exits 2 for every local lane'",
     '"CONTROLLER_GATE_SLOTS=${CONTROLLER_GATE_SLOTS} is not an integer from 1 to 8: gate-run.sh exits 2 for every local lane"'),
    ("gate-slots-fallback", "gate_slots=2\n  record FAIL gate-slots", "gate_slots=1\n  record FAIL gate-slots"),
    ("gate-slot2-one-slot", "(( gate_slots < 2 )) || gate_lock_check CONTROLLER_GATE2_LOCK", "gate_lock_check CONTROLLER_GATE2_LOCK"),
    ("gate-derived-check", 'gate_lock_check "gate${slot}.lock" "${slot_paths[slot]}"', ":"),
    ("gate-derived-range", "for (( slot = 3; slot <= gate_slots; slot++ )); do", "for (( slot = 3; slot < gate_slots; slot++ )); do"),
    ("gate-lock-dir-absolute", 'if [[ -n ${CONTROLLER_GATE_LOCK_DIR:-} && $CONTROLLER_GATE_LOCK_DIR != /* ]]; then', "if false; then"),
    ("gate-lock-dir-unused", "if (( gate_slots > 2 )); then", "if true; then"),
    ("gate-collide-pair-text", "if (( slot == 1 && other == 2 )); then", "if false; then"),
    ("gate-derived-fix", "else move='set CONTROLLER_GATE_LOCK_DIR to another directory'; fi", 'else move="point $1 at another path"; fi'),
    ("dir-missing", "if [[ ! -d $2 ]]; then", "if false; then"),
    ("dir-writable", "elif [[ ! -w $2 ]]; then", "elif false; then"),
    ("symlink-detect", "[[ -L $p ]] && return 0", "false && return 0"),
    ("residency-ignore", 'git -C "$top" check-ignore -q -- "$real" 2>/dev/null && ignored=1', "ignored=1"),
    ("residency-outside", "if [[ -z $top ]]; then", "if true; then"),
    ("residency-runs", 'if [[ $CONTROLLER_RUNS_DIR != "$CONTROLLER_HOME"/* ]]; then', "if false; then"),
    ("json", "if (( json )); then", "if false; then"),
    ("exit-code", "(( fails == 0 )) || exit 1", ":"),
    ("usage-exit", """unknown argument '$1'" >&2; echo 'usage: ctl-doctor.sh [--json] [--scan <dir>]...' >&2; exit 2 ;;""",
     """unknown argument '$1'" >&2; echo 'usage: ctl-doctor.sh [--json] [--scan <dir>]...' >&2; exit 0 ;;"""),
):
    mutant("scripts/controller/ctl-doctor.sh", f"ctl-doctor-{_name}.sh", _before, _after)
# The doctor's default path to ctl-hygiene.sh: a broken default silently drops every hygiene line from production doctor runs.
mutant("scripts/controller/ctl-doctor.sh", "ctl-doctor-hygiene-default.sh",
       '"$BASH" "${CTL_HYGIENE_SCRIPT:-$SCRIPT_DIR/ctl-hygiene.sh}" > "$hygiene"',
       '"$BASH" "${CTL_HYGIENE_SCRIPT:-/dev/null}" > "$hygiene"')
# ctl-hygiene.sh: the state directory default (main checkout from a linked worktree) and the heading-parenthesis scoping.
mutant("scripts/controller/ctl-hygiene.sh", "ctl-hygiene-state-default.sh",
       'if [[ $common == */.git ]]; then state_dir=${common%/.git}/.controller-state; else state_dir=$repo/.controller-state; fi',
       'state_dir=$repo/.controller-state')
mutant("scripts/controller/ctl-hygiene.sh", "ctl-hygiene-heading-paren.sh",
       r'in_heading = {w for inner in re.findall(r"\(([^)]*)\)", line) for w in re.findall(r"[A-Z-]+", inner)}',
       'in_heading = set(re.findall(r"[A-Z-]+", line))')
mutant("scripts/controller/ctl-hygiene.sh", "ctl-hygiene-d3-declares-anywhere.sh",
       '        DECLARES = authority.DECISION_HEADING',
       r'        DECLARES = re.compile(r"^#{2,4}\s*(?:.*\b)?(DECIDED|DECISION|DECISIONS|BINDING)\b", re.I)')
doctor_with_lib_mutant("doctor-lib-readonly-mkdir",
                       '  [[ -n ${CONTROLLER_INIT_READONLY:-} ]] || mkdir -p -- "$CONTROLLER_LOGS_DIR"',
                       '  mkdir -p -- "$CONTROLLER_LOGS_DIR"')
doctor_with_lib_mutant("doctor-lib-readonly-resolve",
                       "if [[ -n ${CONTROLLER_INIT_READONLY:-} && ! -d $target ]]; then return 0; fi",
                       "if false; then return 0; fi")
doctor_with_lib_mutant("doctor-lib-configured-home",
                       "  CONTROLLER_HOME_CONFIGURED=$CONTROLLER_HOME\n  controller_init_resolve CONTROLLER_HOME\n",
                       "  controller_init_resolve CONTROLLER_HOME\n  CONTROLLER_HOME_CONFIGURED=$CONTROLLER_HOME\n")
doctor_with_lib_mutant("doctor-lib-configured-runs",
                       "  CONTROLLER_RUNS_DIR_CONFIGURED=$CONTROLLER_RUNS_DIR\n",
                       "  CONTROLLER_RUNS_DIR_CONFIGURED=\n")

# ctl-state-backup.sh: one hand mutant per guard and per selection rule.
for _name, _before, _after in (
    ("cap", "(( size > cap && ! include_large ))", "(( size > cap && include_large ))"),
    ("jsonl", " ! -name '*.jsonl'", ""),
    ("git-dir", " ! -path '*/.git/*'", ""),
    ("work-tree", 'if git -C "$anchor" rev-parse --is-inside-work-tree', "if false && git -C \"$anchor\" rev-parse --is-inside-work-tree"),
    ("unset", "[[ -n $backup_dir ]] || die", "true || die"),
    ("relative", "[[ $backup_dir == /* ]] || die", "true || die"),
    ("list-only", "if (( list_only )); then", "if false; then"),
    ("mode", 'chmod 600 -- "$tmp"', 'chmod 644 -- "$tmp"'),
    ("follow-links", "tar -${mode}f", "tar -${mode}hf"),
    ("sidecar", "printf '%s  %s\\n' \"$sum\"", "printf '%s  %s\\n' \"0$sum\""),
    ("verify-compare", '[[ $(cut -d\' \' -f1 "$verify.sha256") == "$actual" ]] || die', "true || die"),
    ("runs-state", " -o -name '*.state.md'", ""),
    ("remote-summaries", "-o -name meta.json \\)", "-o -name '*' \\)"),
    ("empty", "(( ${#files[@]} > 0 )) || die", ": || die"),
    ("overwrite", "while [[ -e $final ]]; do", "while false; do"),
    ("link-targets", '"flags=rh;s,^\\./,,;s,^,$label/,"', '"s,^\\./,,;s,^,$label/,"'),
    ("chmod-existing", "(( ! created_dir )) || chmod 700", "(( created_dir )) || chmod 700"),
    ("chmod-never", "(( ! created_dir )) || chmod 700", ": || chmod 700"),
    ("verify-empty", "(( count > 0 )) || die", ": || die"),
    ("verify-no-sidecar", '[[ -f $verify.sha256 ]] || die', ': || die'),
    ("linked-detect", 'if [[ -n $git_dir && $git_dir != "$common_dir" ]]; then', 'if [[ -n $git_dir && $git_dir == "$common_dir" ]]; then'),
    ("linked-members", '[[ -e $repo_root/$member ]] || absent+=" $member"', 'absent+=" $member"'),
    ("hardlink-targets",'"flags=rh;s,^\\./,,;s,^,$label/,"', '"flags=r;s,^\\./,,;s,^,$label/,"'),
):
    mutant("scripts/controller/ctl-state-backup.sh", f"ctl-state-backup-{_name}.sh", _before, _after)

# the generic remote dev tool (tests/test_dev.py reads DEV_SCRIPT): one hand mutant per guard
for name, before, after in (
    ("ticket-hold", "( exec 9>&-; sleep 20 ) >/dev/null 2>&1 </dev/null &", ":"),
    ("psi-threshold", "exit !(m + 0 >= 3)", "exit !(m + 0 > 3)"),
    ("psi-file", '"$PSI_DIR/memory" 2>/dev/null', '"$PSI_DIR/io" 2>/dev/null'),
    ("psi-full-line", "/^full/ { sub", "/^some/ { sub"),
    ("image-id", 'elif [[ $lid != "$hid" ]]; then', "elif false; then"),
    ("quoting", "printf '%q' \"$a\"; done; }", "printf '%s' \"$a\"; done; }"),
    # not a TERM-trap mutant: bash runs the EXIT trap on an untrapped SIGTERM too (that mutant survived suite gate 2: equivalent)
    ("cleanup-by-cid", 'docker rm -f "$(cat "$D/cid")" >/dev/null 2>&1 7>&- 8>&- 9>&-', 'docker rm -f "$NAME" >/dev/null 2>&1 7>&- 8>&- 9>&-'),
    ("banner-dirty", "mark=''; if (( dirty )); then mark=+dirty; fi", "mark=+dirty"),
    ("tty-env", "printf 'export D W\\nSHELL=/bin/bash script", "printf 'SHELL=/bin/bash script"),
    ("git-ro", """mnt+=' -v "$W/.git:/work/.git:ro"'""", """mnt+=' -v "$W/.git:/work/.git"'"""),
):
    mutant("scripts/controller/dev", f"dev-{name}", before, after)
# the profile resolver is the host-injection gate (tests/test_dev.py reads DEV_PROFILE_SCRIPT)
mutant("scripts/controller/dev_profile.py", "dev-profile-image-regex", 'IMAGE = re.compile(r"^[a-z0-9][a-z0-9._/:@-]*$")', 'IMAGE = re.compile(r"(?s).*")')
mutant("scripts/controller/dev_profile.py", "dev-profile-work-mount", 'if mount.startswith("{work}:") and dest != "/work":', 'if False:')

# pi controller harness: behavioral mutants for delivery, lifecycle and state-path safety.
pi_ctl_mutant(
    "claim-before-inject",
    "\t\t\t\t\tfs.renameSync(source, claimPath);\n\t\t\t\t\tclaimed++;\n\t\t\t\t\tif (await processClaim(claimPath, ctx)) delivered++;",
    "\t\t\t\t\tclaimed++;\n\t\t\t\t\tif (await processClaim(source, ctx)) delivered++;",
)
pi_ctl_mutant("name-validation", '\t\trequireName(to, "to");', "\t\t// mutant: recipient name validation omitted")
pi_ctl_mutant('agent-end-only', '\tpi.on("agent_end", (_event, ctx) => {', '\tpi.on("turn_end", (_event, ctx) => {')
pi_ctl_mutant("wrapper-required", "\t\tverifyWrapper();", "\t\t// mutant: PID namespace wrapper is not required")
pi_ctl_mutant(
    "root-symlink-components",
    "\tassertNoSymlinkPathComponents(fs, path, rootInput);",
    "\t// mutant: configured root symlink components are not checked",
)
pi_ctl_mutant(
    "inherited-flock-required",
    "\tconst sessionLockFd = typeof injected.verifySessionLock === \"function\"\n"
    "\t\t? injected.verifySessionLock(root, name)\n"
    "\t\t: verifySessionLockDescriptor(fs, path, root, name, env);",
    "\tconst sessionLockFd = typeof injected.verifySessionLock === \"function\"\n"
    "\t\t? injected.verifySessionLock(root, name)\n"
    "\t\t: 12;",
)
# F1 (P-plat-PICTL-FIX): a message pi already accepted must not be injected again.
pi_ctl_mutant(
    "queued-claim-reinjected",
    "\t\tif (acceptedCopyPending(state)) {",
    "\t\tif (false) {",
)
pi_ctl_mutant(
    "queued-wakeup-reinjected",
    "\t\tif (entry.queued === true) {",
    "\t\tif (false) {",
)
pi_ctl_mutant(
    "async-rejection-report-too-late",
    "if (time - state.unconfirmedSince < 30_000) return;",
    "if (time - state.unconfirmedSince < 30_001) return;",
)
pi_ctl_mutant(
    "queued-reset-skipped",
    "\t\t\ttry { resetQueuedForFreshSession(); } catch { log(\"delivery_queue_reset_error\", { reason: startReason }); }",
    "\t\t\t// mutant: a fresh session runtime does not re-deliver accepted copies",
)
pi_ctl_mutant(
    "claimed-notice-suppressed",
    "\t\tif (count === 0) return;",
    "\t\tif (count >= 0) return;",
)
pi_ctl_mutant(
    "prime-context-omitted",
    '\t\treturn { message: { customType: "pi-ctl-prime-goal", content: initialContextBlock(ctx), display: false } };',
    "\t\treturn undefined;",
)
pi_ctl_mutant(
    "original-goal-not-persisted",
    '\t\tpi.appendEntry?.("pi-ctl-original-goal", { text });',
    "\t\t// mutant: original goal is not persisted",
)
pi_ctl_mutant(
    "monitor-notice-captured-as-goal",
    '\t\tif (event?.messageType === "custom" && ["pi-ctl-monitor", "pi-ctl-job"].includes(event.message?.customType)) return;',
    '\t\t// mutant: monitor/job controller notice consumes the original-goal slot',
)
pi_ctl_mutant(
    "prime-repeats-on-resume",
    '\t\treturn sessionEntries(ctx).some((entry) => entry?.type === "custom_message" && entry.customType === "pi-ctl-prime-goal");',
    "\t\treturn false;",
)
pi_ctl_mutant(
    "original-goal-cache-not-reset",
    "\t\tcachedOriginalGoal = null;",
    "\t\t// mutant: new session inherits the previous goal cache",
)
pi_ctl_mutant(
    "monitor-keeps-route-keys",
    '\t\t\tif (key.startsWith("OPENDESIGN_API_KEY")) delete childEnv[key];',
    "\t\t\tif (false) delete childEnv[key];",
)
pi_ctl_mutant(
    "reload-treated-as-fresh",
    '\t\treturn startReason !== null && startReason !== "reload";',
    "\t\treturn true;",
)
# F2 (P-plat-PICTL-FIX): the bridge delivers a message once and reports a real
# timeout once.
pi_ctl_bridge_mutant(
    "bridge-prints-repeatedly",
    "\t\tif (state.printedBy !== instance) {",
    "\t\tif (true) {",
)
pi_ctl_bridge_mutant(
    "bridge-ack-report-not-persisted",
    "{ printedBy: state.printedBy, printedAt: state.printedAt, ackTimeoutReported: true }",
    "{ printedBy: state.printedBy, printedAt: state.printedAt, ackTimeoutReported: false }",
)
pi_ctl_bridge_mutant(
    "bridge-ack-timeout-ignored",
    "\treturn envInteger(env, ACK_TIMEOUT_ENV, ACK_TIMEOUT_DEFAULT_SECONDS, { min: 1, max: 604_800 }) * 1000;",
    "\treturn ACK_TIMEOUT_DEFAULT_SECONDS * 1000;",
)

# ---------------------------------------------------------------- topic-contract production files
# Brief C2 (2026-12-28): the ten production files the ctl start/resume topic contract changed had
# ZERO mutants. Each test addresses its subject through a test-side seam (see test-mutations.sh),
# so a plain `mutant()` in `controller/` is enough for the Python verbs and the standalone shell
# verbs. The `ctl` dispatcher and `claude-window.sh` ARE needed beside their siblings, so each gets
# a variant DIRECTORY carrying the controller's real sibling set, exactly as the pi-review wrappers
# do (`wrapper_mutant`). A `.py` mutant must LOAD: `--help` is executed on every staged Python
# mutant below, and a load failure aborts the staging (a mutant that dies at import is killed by
# every test for the wrong reason).
def topic_sibling_dir(variant: Path) -> None:
    variant.mkdir(parents=True, exist_ok=True)
    for entry in sorted((repo / "scripts/controller").iterdir()):
        if entry.name in ("tests", "docs", "reports", "__pycache__", "hosts.local.json.example",
                          "doctrine-manifest.yaml"):
            continue
        if entry.is_dir():
            if entry.name in ("pi-ctl", "pi-shims", "hooks"):
                shutil.copytree(entry, variant / entry.name,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            continue
        if entry.name.endswith((".sh", ".py", ".md", ".json", ".toml")) or entry.name in (
                "ctl", "dev", "pi-pidns-bash", "pi-review-argv", ".env.controller",
                "remote-gate-weights.tsv.example"):
            shutil.copy2(entry, variant / entry.name)
    # The Python verbs resolve their packaged templates/agctl through `parents[2] / "agctl/src"`;
    # a variant at `<root>/mutants/scripts/controller` has `<root>/mutants` as parents[2], so the
    # AGCTL source package travels beside scripts/ and the template lookup resolves (mutants tree
    # is disposable; this is not a repository change).
    agctl_src = root / "mutants/agctl/src"
    if not agctl_src.exists():
        shutil.copytree(repo / "agctl/src", agctl_src)
    # A variant directory one level DEEPER (`.../controller/topic-<name>/`) has parents[2] ==
    # `<root>/mutants/scripts`, so the controller verbs resolve `agctl/src` beside `scripts/` too.
    nested_agctl_src = root / "mutants/scripts/agctl/src"
    if not nested_agctl_src.exists():
        nested_agctl_src.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(repo / "agctl/src", nested_agctl_src)
    os.chmod(variant, 0o755)


def topic_python_mutant(source: str, name: str, before: str, after: str) -> Path:
    target = mutant(source, name, before, after)
    if not target.exists():
        return target  # out of scope: mutant() recorded the skipped row and staged nothing
    loaded = subprocess.run([sys.executable, str(target), "--help"], capture_output=True, text=True)
    if loaded.returncode != 0:
        raise SystemExit(f"{name}: the staged mutant cannot load: "
                         f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}")
    return target


def topic_persistence_mutant(name: str, before: str, after: str) -> Path:
    """A mutant of a function that MOVED into `agctl/src/agctl/controller/persistence.py`.

    `ctl-compact.py` keeps every moved function as an alias (`register_session = _persist.register_session`),
    so the witness still drives it through `CTL_COMPACT_SCRIPT`. The staged tree is a variant
    `<root>/mutants-persist-<slug>/` carrying the controller sibling set AND its own `agctl/src`
    (the layout `ctl-compact.py` loads persistence from: `SCRIPT_DIR.parents[1] / "agctl/src"`).
    Each persistence mutant gets its own tree (the `resume_socket_variant` layout): the shared
    `mutants/agctl/src` copy is one tree for every mutant and cannot carry per-mutant mutations.
    """
    source = "agctl/src/agctl/controller/persistence.py"
    slug = name.removesuffix(".py")
    tree = root / f"mutants-persist-{slug}"
    variant = tree / "scripts" / "controller"
    if not claim_mutant(source, variant, directory=True):
        return variant / "ctl-compact.py"
    variant.mkdir(parents=True)
    for entry in sorted((repo / "scripts/controller").iterdir()):
        if entry.is_dir():
            continue
        if entry.name.endswith((".sh", ".py", ".md", ".json", ".toml")) or entry.name in (
                "ctl", "dev", "pi-pidns-bash", "pi-review-argv", ".env.controller",
                "remote-gate-weights.tsv.example"):
            shutil.copy2(entry, variant / entry.name)
    copy_config(variant)
    agctl_tree = tree / "agctl" / "src"
    shutil.copytree(repo / "agctl/src", agctl_tree)
    target = agctl_tree / "agctl/controller/persistence.py"
    original = target.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    loaded = subprocess.run([sys.executable, str(variant / "ctl-compact.py"), "--help"],
                            capture_output=True, text=True)
    if loaded.returncode != 0:
        raise SystemExit(f"{name}: the staged mutant cannot load: "
                         f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}")
    return variant / "ctl-compact.py"


def topic_transcripts_mutant(name: str, before: str, after: str) -> Path:
    """A mutant of a function that MOVED from `ctl-resume-prose.py` into
    `agctl/src/agctl/controller/transcripts.py` (AGC-84, review row 4).

    The witness still drives `ctl-resume-prose.py` through `CTL_RESUME_PROSE_SCRIPT`, so the
    staged tree is the `topic_persistence_mutant` layout: `<root>/mutants-transcripts-<slug>/`
    carrying a copy of `scripts/controller` AND its own `agctl/src` (`ctl-resume-prose.py` loads
    `transcripts.py` from `SCRIPT_DIR.parents[1] / "agctl/src"`).
    """
    source = "agctl/src/agctl/controller/transcripts.py"
    slug = name.removesuffix(".py")
    tree = root / f"mutants-transcripts-{slug}"
    variant = tree / "scripts" / "controller"
    if not claim_mutant(source, variant, directory=True):
        return variant / "ctl-resume-prose.py"
    variant.mkdir(parents=True)
    for entry in sorted((repo / "scripts/controller").iterdir()):
        if entry.is_dir():
            continue
        if entry.name.endswith((".sh", ".py", ".md", ".json", ".toml")) or entry.name in (
                "ctl", "dev", "pi-pidns-bash", "pi-review-argv", ".env.controller",
                "remote-gate-weights.tsv.example"):
            shutil.copy2(entry, variant / entry.name)
    copy_config(variant)
    agctl_tree = tree / "agctl" / "src"
    shutil.copytree(repo / "agctl/src", agctl_tree)
    target = agctl_tree / "agctl/controller/transcripts.py"
    original = target.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    loaded = subprocess.run([sys.executable, str(variant / "ctl-resume-prose.py"), "--help"],
                            capture_output=True, text=True)
    if loaded.returncode != 0:
        raise SystemExit(f"{name}: the staged mutant cannot load: "
                         f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}")
    return variant / "ctl-resume-prose.py"


def _agctl_tree(name: str) -> Path:
    """A disposable tree `mutants-agctl-<slug>/agctl/src` carrying a mutated agctl package.

    Controller verbs resolving `agctl/src` beside `scripts/controller` or an absolute
    `AGCTL_SRC` env seam (test-ctx-hooks.sh) can judge it without touching the repo's tree.
    """
    slug = name.removesuffix(".py")
    tree = root / f"mutants-agctl-{slug}"
    agctl_tree = tree / "agctl" / "src"
    if not agctl_tree.exists():
        agctl_tree.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(repo / "agctl/src", agctl_tree,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return tree


def _mutate_agctl_file(source: str, name: str, before: str, after: str, tree: Path) -> Path:
    target = tree / "agctl" / "src" / source.removeprefix("agctl/src/")
    original = target.read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    module = source.removeprefix("agctl/src/").removesuffix(".py").replace("/", ".")
    loaded = subprocess.run(
        [sys.executable, "-I", "-c",
         "import importlib, sys; sys.path.insert(0, sys.argv[1]); importlib.import_module(sys.argv[2])",
         str(tree / "agctl" / "src"), module],
        capture_output=True, text=True,
    )
    if loaded.returncode != 0:
        raise SystemExit(f"{name}: the staged agctl mutant cannot import: "
                         f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}")
    return target


def agctl_env_mutant(source: str, name: str, before: str, after: str) -> Path:
    """An agctl package mutant judged through a witness that honours `AGCTL_SRC`.

    Staged as `mutants-agctl-<slug>/agctl/src`; the manifest row names that directory so
    `mutation-runner.sh` can skip it out of scope. Returns the tree root.
    """
    tree = _agctl_tree(name)
    if not claim_mutant(source, tree / "agctl", directory=True):
        return tree
    _mutate_agctl_file(source, name, before, after, tree)
    return tree


def agctl_controller_variant_mutant(
    source: str, name: str, before: str, after: str, probe: str
) -> Path:
    """An agctl package mutant staged beside a copy of `scripts/controller` and `agctl/src`.

    A controller verb that resolves `agctl/src` from its own SCRIPT_DIR (`parents[1]`) runs
    from `mutants-agctl-<slug>/scripts/controller/<probe>`; the witness points its seam env
    at that path. The mutated package is the one that script imports.
    """
    tree = _agctl_tree(name)
    variant = tree / "scripts" / "controller"
    if not claim_mutant(source, variant, directory=True):
        return variant / probe
    variant.mkdir(parents=True, exist_ok=True)
    for entry in sorted((repo / "scripts/controller").iterdir()):
        if entry.is_dir():
            continue
        if entry.name.endswith((".sh", ".py", ".md", ".json", ".toml")) or entry.name in (
                "ctl", "dev", "pi-pidns-bash", "pi-review-argv", ".env.controller",
                "remote-gate-weights.tsv.example"):
            shutil.copy2(entry, variant / entry.name)
    copy_config(variant)
    _mutate_agctl_file(source, name, before, after, tree)
    loaded = subprocess.run([sys.executable, str(variant / probe), "--help"],
                            capture_output=True, text=True)
    if loaded.returncode != 0:
        raise SystemExit(f"{name}: the staged mutant cannot load: "
                         f"exit {loaded.returncode}: {loaded.stderr.strip()[:400]}")
    return variant / probe


def topic_shell_mutant(source: str, name: str, before: str, after: str) -> Path:
    target = mutant(source, name, before, after)
    if not target.exists():
        return target  # out of scope: mutant() recorded the skipped row and staged nothing
    checked = subprocess.run(["bash", "-n", str(target)], capture_output=True, text=True)
    if checked.returncode != 0:
        raise SystemExit(f"{name}: the staged shell mutant has a syntax error: "
                         f"{checked.stderr.strip()[:400]}")
    return target


def topic_variant_mutant(source: str, name: str, before: str, after: str) -> Path:
    variant = controller / f"topic-{name}"
    if not claim_mutant(source, variant, directory=True):
        return variant
    topic_sibling_dir(variant)
    original = (repo / source).read_text(encoding="utf-8")
    count = original.count(before)
    if count != 1:
        raise SystemExit(f"{source}: expected one mutation target, found {count}: {before!r}")
    basename = source.rsplit("/", 1)[-1]
    target = variant / basename
    target.write_text(original.replace(before, after, 1), encoding="utf-8")
    target.chmod(0o755)
    return variant


# Step 7A: the wrapper template bridge helper (ctl-templates.py) must map the role/workflow
# it is asked for to that role's packaged blocks (witnessed by test-ctl-templates.py).
topic_python_mutant("scripts/controller/ctl-templates.py", "ctl-templates-rules-wrong-role.py",
    '            text = templates.compose(argv[1], argv[2]).text()',
    '            text = templates.compose("implementer", "implement").text()')

# ctl-start.py: fence length, never overwrite an existing STATE, the commit registers the session.
topic_python_mutant("scripts/controller/ctl-start.py", "ctl-start-fence-short.py",
    '    return "`" * max(3, longest + 1)',
    '    return "`" * max(3, longest)')
topic_python_mutant("scripts/controller/ctl-start.py", "ctl-start-state-overwrite.py",
    '    if not state_file.exists():',
    '    if True:')
topic_python_mutant("scripts/controller/ctl-start.py", "ctl-start-commit-no-register.py",
    '    module = load_compact()\n    result = module.register_session(root, topic, session_dir, operation_id=normalized_operation_id)',
    '    module = load_compact()\n    result = {"ok": True}')

# claude-window.sh is a top-level launcher `ctl start -H claude` execs by SCRIPT_DIR: variant dir.
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-live-pane-replaced",
    "    if (( ! replaceable )); then\n      printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\\n' \"$target_pane\" \"$pane\" \"${cmd:-unknown}\" >&2",
    "    if false; then\n      printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\\n' \"$target_pane\" \"$pane\" \"${cmd:-unknown}\" >&2")
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-busy-frame-ready",
    "    if grep -q 'esc to interrupt' <<<\"$frame\"; then :",
    "    if false; then :")
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-ignore-tmux-prose-ok",
    "if (( ignore_tmux )) && [[ -n $prose_from ]]; then",
    "if false && [[ -n $prose_from ]]; then")
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-commit-skipped",
    'if (( need_commit )); then\n  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {\n    if [[ $target_mode == new-window ]]; then',
    'if false; then\n  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {\n    if [[ $target_mode == new-window ]]; then')

# CTL-236: codex-window.sh is the codex controller launcher `ctl -H codex start` execs by SCRIPT_DIR.
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-busy-frame-ready",
    "    if grep -qE 'Waiting for startup|esc cancel|esc to interrupt|tab to queue message|Queued follow-up inputs' <<<\"$frame\"; then",
    "    if false; then")
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-commit-skipped",
    'if (( need_commit )); then\n  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {\n    if [[ $target_mode == new-window ]]; then',
    'if false; then\n  commit_registration "$topic_use" "$session_id_use" "$state_root_out" "$prep_repo" || {\n    if [[ $target_mode == new-window ]]; then')
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-live-pane-replaced",
    "    if (( ! replaceable )); then\n      printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\\n' \"$target_pane\" \"$pane\" \"${cmd:-unknown}\" >&2",
    "    if false; then\n      printf 'ERROR: pane %s (%s) is still running a process (%s); refusing to replace a live pane\\n' \"$target_pane\" \"$pane\" \"${cmd:-unknown}\" >&2")
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-ignore-tmux-prose-ok",
    "if (( ignore_tmux )) && [[ -n $prose_from ]]; then",
    "if false && [[ -n $prose_from ]]; then")
# CTL-239 (S4): codex-window.sh registers the pane-died exit hook and reads the durable marker.
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-exit-hook-dropped",
    "  controller_pane_exit_shell_hook \"$pane\" \"$cwd\" \"$exit_shell\" || {\n    tmux kill-pane -t \"$pane\" 2>/dev/null || true\n    exit 2; }",
    "  true || {\n    tmux kill-pane -t \"$pane\" 2>/dev/null || true\n    exit 2; }")
topic_variant_mutant("scripts/controller/codex-window.sh", "codex-window-exit-marker-ignored",
    "    if [[ $(tmux display-message -p -t \"$pane\" '#{@vbpub_harness_exited}' 2>/dev/null) == 1 ]]; then dead=1; break; fi",
    "    if false; then dead=1; break; fi")

# ctl dispatcher: variant dir (its backends resolve from SELF_DIR).
topic_variant_mutant("scripts/controller/ctl", "ctl-review-not-canonical",
    "  [[ $role != review ]] || role=reviewer",
    "  [[ $role == review ]] || role=reviewer")
topic_variant_mutant("scripts/controller/ctl", "ctl-py-backend-via-bash",
    '    *.py) exec python3 "$SELF_DIR/$script" "$@" ;;',
    '    *.py) exec bash "$SELF_DIR/$script" "$@" ;;')
topic_variant_mutant("scripts/controller/ctl", "ctl-harness-row-codex-resume",
    "    printf 'codex     yes    no       yes   yes      -\\n'",
    "    printf 'codex     yes    yes      yes   yes      -\\n'")
topic_variant_mutant("scripts/controller/ctl", "ctl-role-vocab-drops-series",
    "    implementer | reviewer | review | series-reviewer) ;;",
    "    implementer | reviewer | review) ;;")

# ctl-compact.py: seq continues past the existing max, newest never rotates,
# declared-descending refuses rotation.
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-seq-restarts.py",
    '        next_seq = highest_state_seq(current) + 1',
    '        next_seq = highest_state_seq(current)')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-rotates-newest.py",
    '        newest = newest_section_start(section_seq_list(merged_body), order)',
    '        newest = len(merged_body) - 1')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-rotates-descending.py",
    '    if rotate and order == "descending" and len(merged.encode()) > rotation_cap:',
    '    if False and order == "descending" and len(merged.encode()) > rotation_cap:')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-decision-heading-anywhere.py",
    r'r"(?:[^ \t\n—–]+[ \t]+){0,4}"',
    r'r"(?:[^ \t\n—–]+[ \t]+)*"')

# ctl-persistence.py: pointer left on a move, provable body required for release, front-matter kept.
topic_python_mutant("scripts/controller/ctl-persistence.py", "ctl-persistence-plan-pointer-dropped.py",
    '    return text[:start] + pointer_replacement(pointer, rest) + rest, moved, pointer',
    '    return text[:start] + rest, moved, pointer')
topic_python_mutant("scripts/controller/ctl-persistence.py", "ctl-persistence-state-pointer-dropped.py",
    '    new_body = body[:start] + pointer_replacement(pointer, rest) + rest',
    '    new_body = body[:start] + rest')
topic_python_mutant("scripts/controller/ctl-persistence.py", "ctl-persistence-release-unprovable.py",
    '        if heading in bodies:',
    '        if True:')
topic_python_mutant("scripts/controller/ctl-persistence.py", "ctl-persistence-state-fm-dropped.py",
    '    return block + "\\n" + new_body, moved, pointer',
    '    return new_body, moved, pointer')

# ctl-resume-prose.py: newest-by-mtime, namespaced pi fallback, missing extract key refusal,
# --format mismatch refusal on an explicit id. AGC-84: the first two moved into
# agctl/src/agctl/controller/transcripts.py and are staged through topic_transcripts_mutant.
topic_transcripts_mutant("ctl-resume-prose-oldest-wins.py",
    '    return max(hits, key=lambda path: path.stat().st_mtime) if hits else None',
    '    return min(hits, key=lambda path: path.stat().st_mtime) if hits else None')
topic_transcripts_mutant("ctl-resume-prose-pi-fallback-empty.py",
    '    uuid = uuid_match.group(0).lower() if uuid_match else session_id.strip()',
    '    uuid = uuid_match.group(0).lower() if uuid_match else ""')
topic_python_mutant("scripts/controller/ctl-resume-prose.py", "ctl-resume-prose-extract-key-invented.py",
    '    raise Refusal(f"{DEFAULTS} does not define {EXTRACT_KEY}; it is not guessed here "\n                  "(no controller script invents a config default)")',
    '    return "nyxloom-harness"')
topic_python_mutant("scripts/controller/ctl-resume-prose.py", "ctl-resume-prose-format-mismatch-allowed.py",
    '            if fmt and fmt != resolved_fmt:\n                return _fail(\n                    f"session {session_id!r} resolves to {resolved_fmt}, not {fmt}",',
    '            if False and fmt and fmt != resolved_fmt:\n                return _fail(\n                    f"session {session_id!r} resolves to {resolved_fmt}, not {fmt}",')

# ctl-state-edit.py: stale plan refused, never remove newest, archive before STATE, ambiguity
# refused, seq bumped on an inserted section.
topic_python_mutant("scripts/controller/ctl-state-edit.py", "ctl-state-edit-stale-plan-applied.py",
    '        if apply_id != plan["plan_id"]:',
    '        if False:')
topic_python_mutant("scripts/controller/ctl-state-edit.py", "ctl-state-edit-removes-newest.py",
    '        if newest_start is not None and span["start"] == newest_start:',
    '        if False:')
topic_python_mutant("scripts/controller/ctl-state-edit.py", "ctl-state-edit-archive-skipped.py",
    '                write_atomic(plan["archive_path"], plan["archive_text"])',
    '                pass')
topic_python_mutant("scripts/controller/ctl-state-edit.py", "ctl-state-edit-ambiguous-first-wins.py",
    '        if len(hits) != 1:\n            raise Refusal(f"--update {selector} --match {match!r} matched {len(hits)} line(s) inside "',
    '        if len(hits) == 0:\n            raise Refusal(f"--update {selector} --match {match!r} matched {len(hits)} line(s) inside "')
topic_python_mutant("scripts/controller/ctl-state-edit.py", "ctl-state-edit-seq-not-bumped.py",
    '                next_seq_value[0] += 1',
    '                next_seq_value[0] += 0')

# ctl-state-rotate.py: keeps the caller order (no re-sort), never empty, backup+archive before
# STATE, preamble carried by default.
topic_python_mutant("scripts/controller/ctl-state-rotate.py", "ctl-state-rotate-resorts-order.py",
    '    ordered = kept_spans',
    '    ordered = sorted(kept_spans, key=lambda part: part["start"])')
topic_python_mutant("scripts/controller/ctl-state-rotate.py", "ctl-state-rotate-empty-allowed.py",
    '    if not keep:\n        raise Refusal("at least one --keep selector is required',
    '    if False:\n        raise Refusal("at least one --keep selector is required')
topic_python_mutant("scripts/controller/ctl-state-rotate.py", "ctl-state-rotate-no-preamble.py",
    '        live_preamble = "" if drop_preamble else preamble',
    '        live_preamble = ""')
# Step 7F: the previous rotation pointer is replaceable, not preamble; neutering the strip makes
# the two-rotation witness (and the interleaved-pointer recovery witness) red.
topic_python_mutant("scripts/controller/ctl-state-rotate.py", "ctl-state-rotate-pointer-stack.py",
    '        preamble, pointer_hits = PREAMBLE_POINTER_RE.subn("", preamble)',
    '        preamble, pointer_hits = preamble, 0')
# CTL-243: the compact write path strips BOTH pointer wordings (rotate+compact) unconditionally;
# neutering the shared strip leaves the stacked rotate pointers in the live file.
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-pointer-strip-skipped.py",
    '        preamble, _old_pointers = _strip_preamble_pointers(preamble)',
    '        preamble, _old_pointers = preamble, []')
# CTL-243: the no-rotation append keeps only the FIRST pointer (collapse); disabling the collapse
# re-stacks every pointer on the `--self` append path.
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-pointer-collapse-skipped.py",
    '            body_preamble = _collapse_preamble_pointers(merged_body[:first_section.start()])',
    '            body_preamble = merged_body[:first_section.start()]')
# CTL-243: the no-op fold must not report no_op when it collapses stacked pointers.
topic_python_mutant("scripts/controller/ctl-state-rotate.py", "ctl-state-rotate-noop-collapse-skipped.py",
    '    collapse = nothing_to_rotate and len(pointer_lines) >= 2',
    '    collapse = False')

# CTL-241: `ctl decisions fold` must archive the exact original entry text (archive first) and the
# folded entry classifies `folded` (the fold pointer is recognised), never fold-candidate again.
topic_python_mutant("scripts/controller/ctl-decisions.py", "ctl-decisions-fold-archive-skipped.py",
    '    write_atomic(archive, plan["archive_text"])\n    write_atomic(state, plan["decisions_text"])',
    '    pass\n    write_atomic(state, plan["decisions_text"])')
topic_python_mutant("scripts/controller/ctl-decisions.py", "ctl-decisions-fold-pointer-unrecognised.py",
    '    if FOLD_POINTER_RE.search(entry.text):',
    '    if False:')
topic_shell_mutant("scripts/controller/ctl-session-dir.sh", "ctl-session-dir-containment-dropped.sh",
    'case $resolved in "$root_resolved"/?*) ;; *)',
    'case $resolved in *) ;; *)')
topic_shell_mutant("scripts/controller/ctl-session-dir.sh", "ctl-session-dir-slash-id-accepted.sh",
    '  if (( ! id_escapes )); then',
    '  if false; then')
topic_shell_mutant("scripts/controller/ctl-session-dir.sh", "ctl-session-dir-old-row-kept.sh",
    '      keep=$(awk -F \'\\t\' -v r="$role" \'NF && $1!=r\' "$index")',
    '      keep=$(awk -F \'\\t\' -v r="$role" \'NF\' "$index")')
topic_shell_mutant("scripts/controller/ctl-session-dir.sh", "ctl-session-dir-no-seed.sh",
    '      if [[ ! -e $dir/$f && -f $src ]] && [[ $(realpath -m -- "$src") != $(realpath -m -- "$dir/$f") ]]; then',
    '      if false; then')

# pi-ctl-wait.sh: token must match, pane_alive on pane_dead, session file moved, paste failure
# checked before the success line, commit runs only when asked.
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-any-token.sh",
    '    if [[ $observed_token == "$ready_token" ]]; then ready=1; break; fi',
    '    if [[ -n $observed_token ]]; then ready=1; break; fi')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-dead-pane-alive.sh",
    'pane_alive() {\n  # CTL-239: a pane whose harness exited respawns a live shell through the pane-died hook, so\n  # pane_dead=1 is only transient; @vbpub_harness_exited=1 is the durable exit evidence.\n  local dead marker\n  dead=$(tmux display-message -p -t "$pane" \'#{pane_dead}\' 2>/dev/null) || return 1\n  [[ $dead == 0 ]] || return 1\n  marker=$(tmux display-message -p -t "$pane" \'#{@vbpub_harness_exited}\' 2>/dev/null) || return 1\n  [[ $marker != 1 ]]\n}',
    'pane_alive() {\n  # CTL-239: a pane whose harness exited respawns a live shell through the pane-died hook, so\n  # pane_dead=1 is only transient; @vbpub_harness_exited=1 is the durable exit evidence.\n  local dead marker\n  dead=$(tmux display-message -p -t "$pane" \'#{pane_dead}\' 2>/dev/null) || return 1\n  [[ $dead == 0 || $dead == 1 ]] || return 1\n  marker=$(tmux display-message -p -t "$pane" \'#{@vbpub_harness_exited}\' 2>/dev/null) || return 1\n  [[ $marker != 1 ]]\n}')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-session-not-moved.sh",
    'mv -f -- "$session_tmp" "$session_file"',
    'rm -f -- "$session_tmp"')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-paste-success-before-check.sh",
    '  if ! tmux load-buffer -b "vbpub-seed-$$" "$prose_path" || ! tmux paste-buffer -p -d -b "vbpub-seed-$$" -t "$pane"; then',
    '  printf \'seed prose pasted UNSENT into %s (Enter NOT sent; saved artifact: %s)\\n\' "$pane" "$prose_path" >&2\n  if ! tmux load-buffer -b "vbpub-seed-$$" "$prose_path" || ! tmux paste-buffer -p -d -b "vbpub-seed-$$" -t "$pane"; then')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-commit-skipped.sh",
    'if [[ -n $commit_state_root ]]; then',
    'if false; then')

# Brief I (Step 0/1 follow-ups, review #2 findings 3-6): mutants for the register_session guards,
# the prepared publication receipt, the pi-ctl validation/confirmation/emergency/threshold
# derivations, the CTL_REGISTER_DEFERRED guard/export and the launcher/waiter receipt surfaces.
# AGC-84: these register_session anchors MOVED into agctl/controller/persistence.py (ctl-compact.py
# keeps the name as an alias); staged through topic_persistence_mutant so the witness still drives
# them through `ctl-compact.py` against a mutated persistence.py.
topic_persistence_mutant("ctl-compact-register-keeps-old-row.py",
    '                if sep and row_role.strip() == role:',
    '                if sep and row_role.strip() == role and False:')
topic_persistence_mutant("ctl-compact-expected-prior-ignored.py",
    '            if expected_prior is not None and prior_row != expected_prior:',
    '            if False:')
topic_persistence_mutant("ctl-compact-unreadable-index-as-empty.py",
    '            lines, read_error = _index_rows(root)\n'
    '            if lines is None:\n'
    '                return {"ok": False, "reason": read_error}',
    '            lines, read_error = _index_rows(root)\n'
    '            if lines is None:\n'
    '                lines = []')
topic_persistence_mutant("ctl-compact-prior-bases-pre-lock.py",
    '            old_state, old_handoff = _prior_bases_from_rows(root, role, lines, leaf)',
    '            old_state, old_handoff = _prior_bases_from_rows(root, role, [], leaf)')
# AGC-84 persistence.py own mutants (the module is outside the suite-coverage auto scope, which only
# inspects scripts/controller/*, so these are staged explicitly): write_binding symlink refusal,
# write_binding schema, contiguity_gaps duplicates, resolve_session conflict class.
topic_persistence_mutant("ctl-persistence-write-binding-symlink-allowed.py",
    '    if directory.is_symlink():\n        raise Refusal(f"session dir is a symlink: {directory}")',
    '    if False:\n        raise Refusal(f"session dir is a symlink: {directory}")')
topic_persistence_mutant("ctl-persistence-binding-schema-drift.py",
    '        "schema": BINDING_SCHEMA,',
    '        "schema": "agctl-session-binding/0",')
topic_persistence_mutant("ctl-persistence-contiguity-duplicates-ignored.py",
    '    duplicates = sorted(n for n, count in seen.items() if count > 1)',
    '    duplicates = []')
topic_persistence_mutant("ctl-persistence-resolve-conflict-not-reported.py",
    '    if len(topics) > 1:\n        result["evidence"] = "conflict"',
    '    if False:\n        result["evidence"] = "conflict"')
# AGC-84 read-side helper (scripts/controller/ctl-read-geometry.py): the export gate that keeps an
# UNREGISTERED CTL_SESSION_DIR out of the served STATE base, and the conflict refusal that stops a
# guessed topic. Witnessed by test-ctl-read-geometry.py via CTL_READ_GEOMETRY_SCRIPT.
topic_python_mutant("scripts/controller/ctl-read-geometry.py", "ctl-read-geometry-conflict-guessed.py",
    '    if result["evidence"] == "conflict":\n        return None',
    '    if False:\n        return None')
topic_persistence_mutant("ctl-persistence-state-base-export-unowned.py",
    '        if (directory / "STATE.md").exists() and _owns(root, directory, role):\n            return directory, var.lower()',
    '        if (directory / "STATE.md").exists():\n            return directory, var.lower()')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-prepared-receipt-schema.py",
    '                "schema": "agctl-compact-prepared/1",\n'
    '                "operation_id": operation_id or None,',
    '                "schema": "agctl-compact-prepared/0",\n'
    '                "operation_id": operation_id or None,')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-prepared-receipt-no-opid.py",
    '                "operation_id": operation_id or None,',
    '                "operation_id": None,')
# Step 7B: the compaction executor gate, the deterministic operation id and the detached launch.
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-executor-gate-ignored.py",
    '    if compact_executor() == LEGACY_EXECUTOR:\n        return _compact_legacy(args)',
    '    if False:\n        return _compact_legacy(args)')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-operation-id-not-derived.py",
    '    return f"random-hex-{sid}-{digest}"',
    '    return "op"')
topic_python_mutant("scripts/controller/ctl-compact.py", "ctl-compact-detached-not-set.py",
    '        start_new_session=True, env=env,',
    '        start_new_session=False, env=env,')

# pi-ctl/core.mjs: no-receipt refusal, session bind, emergency flag, confirmation, one force line.
pi_ctl_mutant(
    "no-receipt-compaction-allowed",
    '\t\treturn { ok: false, reason: "no prepared publication receipt for this session" };',
    '\t\treturn { ok: true, path: "", operationId: "unguarded", handoverNumber: 1 };',
)
pi_ctl_mutant(
    "prepared-session-bind-ignored",
    '\t\t\tif (record.session_id !== sid) return { ok: false, reason: `prepared receipt ${candidate} is bound to another session` };',
    '\t\t\tif (false) return { ok: false, reason: `prepared receipt ${candidate} is bound to another session` };',
)
pi_ctl_mutant(
    "emergency-flag-ignored",
    '\t\t} else if (config.emergencyCompaction) {',
    '\t\t} else if (false) {',
)
pi_ctl_mutant(
    "confirmation-without-threshold",
    '\t\t\t\t\tconst confirmed = afterTokens !== null && afterTokens < config.compactAt;',
    '\t\t\t\t\tconst confirmed = afterTokens !== null;',
)
pi_ctl_mutant(
    "force-line-ignores-override",
    '\t\tforceAt: envInteger(env, "PI_CTL_COMPACT_AT", controllerPolicyValue("force_tokens"), { min: 1, max: 2_000_000 }),',
    '\t\tforceAt: controllerPolicyValue("force_tokens"),',
)

# ctx-hooks.py: the deferred-ownership guard (CTL_REGISTER_DEFERRED=1).
mutant("scripts/controller/hooks/ctx-hooks.py", "ctx-hooks-deferred-guard-ignored.py",
    '        deferred = (os.environ.get("CTL_REGISTER_DEFERRED") or "").strip() == "1"',
    '        deferred = False')

# claude-window.sh (variant dir): exports the deferred flag, and the ready probe requires an
# EMPTY prompt row.
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-deferred-export-dropped",
    '(( need_commit )) && pane_env+=("CTL_REGISTER_DEFERRED=1")',
    ': # mutant: deferred flag not exported')
topic_variant_mutant("scripts/controller/claude-window.sh", "claude-window-empty-row-gate-dropped",
    "    elif grep -qE '^(❯|>|│)[[:space:]]*$' <<<\"$frame\" && grep -qE '^[─━]{10,}' <<<\"$frame\"; then ready=1; break",
    "    elif grep -qE '^(❯|>|│)' <<<\"$frame\" && grep -qE '^[─━]{10,}' <<<\"$frame\"; then ready=1; break")

# pi-ctl-launch.sh (variant dir): exports CTL_REGISTER_DEFERRED=1 into the pane env.
topic_variant_mutant("scripts/controller/pi-ctl-launch.sh", "pi-ctl-launch-deferred-export-dropped",
    'controller_env+=("CTL_SESSION_DIR=$ctl_session_dir" "CTL_SESSION_ID=$session_id" "CTX_TOPIC=$role" "CTL_STATE_ROOT=$ctl_state_root" "CTL_REGISTER_DEFERRED=1")',
    'controller_env+=("CTL_SESSION_DIR=$ctl_session_dir" "CTL_SESSION_ID=$session_id" "CTX_TOPIC=$role" "CTL_STATE_ROOT=$ctl_state_root")')

# pi-ctl-wait.sh: composer probe enforced before paste; receipt file renamed atomically.
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-composer-probe-skipped.sh",
    '  pi_wait_composer_empty "$ready_timeout"; probe_rc=$?',
    '  probe_rc=0')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-receipt-not-published.sh",
    '  chmod 0600 -- "$tmp"\n  mv -f -- "$tmp" "$receipt_file" || { rm -f -- "$tmp"; return 1; }',
    '  chmod 0600 -- "$tmp"')
topic_shell_mutant("scripts/controller/pi-ctl-wait.sh", "pi-ctl-wait-failed-final-ok.sh",
    '  if (( $1 != 0 )); then final_status=failed final_rc=$1 final_reason=$2; fi',
    '  :')

# CTL-239 (S3): the pane-died exit hook and its harness-exited predicate in lib.sh.
pane_exit_script_mutant("pane-exit-hook-respawn-dropped",
    "set-option -p -t $pane @vbpub_harness_exited 1 ; set-hook -p -u -t $pane pane-died ; set-option -w -t $pane remain-on-exit off ; respawn-pane -t $pane -c $(controller_shell_quote \"$cwd\") -- $shell_command",
    "set-option -p -t $pane @vbpub_harness_exited 1 ; set-hook -p -u -t $pane pane-died ; set-option -w -t $pane remain-on-exit off ; true")
pane_exit_script_mutant("pane-exit-hook-marker-dropped",
    "set-option -p -t $pane @vbpub_harness_exited 1 ; set-hook -p -u -t $pane pane-died ; set-option -w -t $pane remain-on-exit off ; respawn-pane",
    "set-option -p -t $pane -u @vbpub_harness_exited ; set-hook -p -u -t $pane pane-died ; set-option -w -t $pane remain-on-exit off ; respawn-pane")
pane_exit_script_mutant("pane-exit-harness-exited-marker-ignored",
    "  marker=$(tmux display-message -p -t \"$pane\" '#{@vbpub_harness_exited}' 2>/dev/null) || return 1\n  [[ $marker == 1 ]]",
    "  marker=$(tmux display-message -p -t \"$pane\" '#{@vbpub_harness_exited}' 2>/dev/null) || return 1\n  [[ $marker == 0 ]]")

# context-policy.mjs (Step 6 slice 3b): the Node mirror of agctl.controller.context_policy.
# One mutant row for the new production module; test-context-adapter-parity.mjs kills it.
mutant("scripts/controller/context-policy.mjs", "context-policy-grace-one-short.mjs",
       "const allowed = used <= grace;",
       "const allowed = used < grace;")

# Step 7G: the agctl controller modules wired into controller verbs. Each staged through a
# variant tree that carries the mutated agctl/src; the witness reaches the changed anchor.
agctl_controller_variant_mutant("agctl/src/agctl/controller/templates.py",
    "templates-mismatched-pair-allowed.py",
    "    if role != expected:",
    "    if False:", "ctl-templates.py")
agctl_controller_variant_mutant("agctl/src/agctl/controller/compaction.py",
    "compaction-duplicate-decision-allowed.py",
    "            if candidate in decision_ids:",
    "            if False:", "ctl-compact.py")
agctl_env_mutant("agctl/src/agctl/controller/context_policy.py",
    "context-policy-urge-boundary-off-by-one.py",
    '    if tokens >= controller["urge_tokens"]:',
    '    if tokens > controller["urge_tokens"]:')
agctl_env_mutant("agctl/src/agctl/controller/context_policy.py",
    "context-policy-grace-off-by-one.py",
    "        allowed = used <= grace",
    "        allowed = used < grace")
agctl_env_mutant("agctl/src/agctl/controller/orientation.py",
    "orientation-growth-marker-dropped.py",
    '    if not previous:\n        return f"[ctx {k}k]"',
    '    if not previous:\n        return "[ctx]"')
agctl_env_mutant("agctl/src/agctl/controller_config.py",
    "controller-config-host-layer-dropped.py",
    "    if host_leaves:\n        _merge_into(merged, host_leaves, LAYER_HOST, str(host_source.path), origin)",
    "    if False:\n        _merge_into(merged, host_leaves, LAYER_HOST, str(host_source.path), origin)")

write_manifest()
