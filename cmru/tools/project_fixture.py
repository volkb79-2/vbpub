"""Materialise the complete disposable source closure used by CMRU gates."""

from __future__ import annotations

import re
import shutil
import os
import subprocess
from pathlib import Path


ROOT_CMRU_ARTIFACTS = (
    Path("cmru.orchestration.sample.toml"),
    Path("cmru.orchestration.toml"),
    Path("cmru.project.sample.toml"),
    Path("scripts/controller/hx.sh"),
    Path("mdt-cockpit/scripts/rollout-cockpit-tools.sh"),
)
# cli-extended is deliberately absent: it is a real wheel dependency installed in
# the gate environment, so a fixture must never carry (and tests never import) a
# vendored copy of its source.
# test-policy is the other half of the same story: cmru's `tests/conftest.py` does
# not import it as a wheel but locates `libraries/test-policy/src` from the copied
# suite and puts it on `sys.path` before `import estate_test_policy`, so a fixture
# without that tree fails collection (`RuntimeError: cannot locate
# libraries/test-policy/src from cmru tests`) before a single mutant is judged.
SHARED_LIBRARIES = (
    Path("libraries/worktree"),
    # Only the import tree: conftest reads `.../src` and nothing else from the
    # library, and a whole-project pathspec would put the library's own released
    # outputs (`artifacts/`, `evidence/`, `logs/`) inside the campaign's
    # dirty-check pathspecs, refusing a checkout that is committed and clean
    # (`mutation_campaign._is_generated_ignored_path` excuses caches only, by
    # design). A tree pathspec still selects every tracked file below `src`.
    Path("libraries/test-policy/src"),
)
# Tracked repository-root inputs the full suite reads in this fixture. The tests
# that judge tester-unified, nyxloom and the whole estate skip here ("isolated
# canary tree"): their full mode needs a Git checkout, cli-extended source or
# every project. Their skip keys must therefore stay absent:
# tester-unified/gen-requirements.py, tester-unified/build-image.sh,
# libraries/cli-extended, run-gate-project/tools/release_candidate.py, and the
# full set of registered project configs. The suite still reads:
# - tester-unified/Dockerfile: test_tester_image_cli_extended_identity module
#   constants, and test_bootstrap_from_zero_sequence's real-pin check;
# - .gitignore: test_release_gate's clean-source check uses the estate rules;
# - run-gate-project/cmru.toml: test_release_gate's provider-prefix check;
# - assay/src: run_release_gate's isolated component loader imports Assay there;
# - tester-base/Dockerfile: test_installed_wheel_subprocess's _bootstrap_tree
#   copies it into the throw-away tree it bootstraps (the script hashes it);
# - tester-base/ksm-optin.c: the same bootstrap script hashes and copies it;
# - docs/BOOTSTRAP-FROM-ZERO.md: linked from CMRU's README, DESIGN-GUIDE and
#   CONSUMERS (test_docs_config_examples' cross-document link oracle).
# - wings-patchstack/stack.conf: test_tester_image_cli_extended_identity reads
#   it at module import, before its module-level skip marker is applied.
SUITE_COLLECTION_INPUTS = (
    Path("tester-unified/Dockerfile"),
    Path(".gitignore"),
    Path("run-gate-project/cmru.toml"),
    Path("assay/src"),
    Path("docs/BOOTSTRAP-FROM-ZERO.md"),
    Path("tester-base/Dockerfile"),
    Path("tester-base/ksm-optin.c"),
    Path("wings-patchstack/stack.conf"),
    Path("scripts/hooks/hook-install-artifact.sh"),
    Path("scripts/hooks/hook-install-artifact.py"),
    Path("scripts/hooks/hook-install-artifact.toml"),
)
# mutation_campaign fingerprints and dirty-checks exactly the pathspecs of the
# four fixture constants, so the collection inputs join this one rather than
# forming a fifth constant that its manifest would not see.
EXTERNAL_DOC_ARTIFACTS = (
    Path("wheel-builder/Dockerfile"),
    Path("docs/ciu-vs-cmru.md"),
    Path("docs/RELEASE-TOOLING.md"),
    Path("docs/plan-cmru-release-modes.md"),
    Path("run-gate-project/CONSUMERS.md"),
    *SUITE_COLLECTION_INPUTS,
)
ESTATE_CONFIG_FIXTURES = (
    Path("topos/cmru.toml"),
    Path("nyxloom/cmru.toml"),
)


_SECTION_HEADER = re.compile(r"^={3,} (?:FAILURES|ERRORS) ={3,}$", re.MULTILINE)
# pytest pads a long test name down to one underscore a side, but a frame separator
# ("_ _ _ _") has no name in the middle: require a non-underscore, non-space character.
_BLOCK_HEADER = re.compile(r"^_+ (?=.*[^_ ]).+ _+$")
_SUMMARY_HEADER = re.compile(r"^={3,} ")
_EXCEPTION_LINE = re.compile(r"^E(?: |$)")
_LOCATION_LINE = re.compile(r"^\S+:\d+: \S")


def failure_excerpt(output: str, limit: int) -> str:
    """Return the cause of the first failure in pytest ``output``, within ``limit``.

    A pytest ``-q`` run ends with a short summary of bare ``FAILED node-id``
    lines, and each failure block puts its ``E ...`` cause lines at the bottom,
    after the test source. So the excerpt leads with the first failing block's
    header, its ``E`` lines and its ``file:line: Error`` location, then adds the
    rest of that block (the part nearest the cause) as space allows. The cause
    always fits: the header and location are capped, the ``E`` lines take the
    remaining budget. Without a FAILURES/ERRORS section the tail is returned,
    labelled as such.
    """
    if not output:
        return "[no output]"
    section = _SECTION_HEADER.search(output)
    if section is None:
        return f"[no FAILURES/ERRORS section; last {min(limit, len(output))} characters of output] {output[-limit:]}"
    lines = output[section.end():].lstrip("\n").split("\n")
    block: list[str] = []
    for index, line in enumerate(lines):
        if index and (_BLOCK_HEADER.match(line) or _SUMMARY_HEADER.match(line)):
            break
        block.append(line)
    header = block[0][:200]
    cause = [line for line in block[1:] if _EXCEPTION_LINE.match(line)]
    location = next((line for line in reversed(block[1:]) if _LOCATION_LINE.match(line)), "")[:300]
    fixed = len(header) + len(location) + 2
    cause_text = "\n".join(cause)[: max(limit - fixed, 0)]
    parts = [header, cause_text]
    if location:
        parts.append(location)
    result = "\n".join(parts)
    context = [line for line in block[1:] if line not in cause and line != location]
    room = limit - len(result) - len("\n[context]\n")
    if room > 0 and context:
        tail = "\n".join(context).strip("\n")[-room:]
        if tail:
            result = f"{result}\n[context]\n{tail}"
    return result[:limit]


def tracked_paths(repo_root: Path, pathspecs: tuple[str, ...] | list[str]) -> list[str]:
    """List committed inputs with Git configuration and index paths sanitized."""
    git_executable = shutil.which("git")
    if not git_executable:
        raise RuntimeError("Git is required to assemble the CMRU test fixture")
    repo_root = repo_root.resolve(strict=True)
    env = {
        "PATH": os.path.dirname(git_executable),
        "HOME": "/nonexistent",
        "XDG_CONFIG_HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
        "LANG": "C",
    }
    common = [
        git_executable,
        "-c", "core.fsmonitor=false",
        "-c", "core.excludesFile=/dev/null",
        "-c", "maintenance.auto=false",
        "-c", "gc.auto=0",
        "-c", "gc.autoDetach=false",
    ]
    try:
        top = subprocess.run(
            [*common, "-C", str(repo_root), "rev-parse", "--show-toplevel"],
            check=False, capture_output=True, env=env, timeout=10,
        )
        git_dir_result = subprocess.run(
            [*common, "-C", str(repo_root), "rev-parse", "--absolute-git-dir"],
            check=False, capture_output=True, env=env, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not resolve the fixture Git worktree: {repo_root}") from exc
    if top.returncode or git_dir_result.returncode:
        detail = (top.stderr or git_dir_result.stderr).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"could not resolve the fixture Git worktree: {detail}")
    resolved_top = Path(os.fsdecode(top.stdout.rstrip(b"\n"))).resolve(strict=True)
    git_dir = Path(os.fsdecode(git_dir_result.stdout.rstrip(b"\n"))).resolve(strict=True)
    if resolved_top != repo_root:
        raise RuntimeError(f"fixture root is not the Git worktree root: {repo_root}")
    try:
        listed = subprocess.run(
            [
                *common, f"--git-dir={git_dir}", f"--work-tree={resolved_top}",
                "ls-files", "-z", "--", *pathspecs,
            ],
            cwd=resolved_top, check=False, capture_output=True, env=env, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("could not list committed mutation fixture inputs") from exc
    if listed.returncode:
        detail = listed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"could not list committed mutation fixture inputs: {detail}")
    return [os.fsdecode(raw) for raw in listed.stdout.split(b"\0") if raw]


def fixture_pathspecs(project_prefix: str) -> list[str]:
    """Return the exact tracked pathspecs copied into each CMRU fixture."""
    return [
        project_prefix,
        *(path.as_posix() for path in ROOT_CMRU_ARTIFACTS),
        *(path.as_posix() for path in EXTERNAL_DOC_ARTIFACTS),
        *(path.as_posix() for path in SHARED_LIBRARIES),
        *(path.as_posix() for path in ESTATE_CONFIG_FIXTURES),
    ]


def copy_project_fixture(*, repo_root: Path, project_root: Path, workspace: Path) -> Path:
    """Copy CMRU and the external files its full test suite reads.

    The project tests exercise source-checkout imports for CMRU's shared
    libraries. Estate configs are also read by adoption contract tests, and
    SUITE_COLLECTION_INPUTS by the tests named beside it, so all must be present
    in the known-good control and every mutated candidate.
    """
    repo_root = repo_root.resolve(strict=True)
    project_root = project_root.resolve(strict=True)
    workspace.mkdir(parents=True, exist_ok=True)
    try:
        project_prefix = project_root.relative_to(repo_root).as_posix()
    except ValueError as exc:
        raise ValueError("CMRU fixture project must be inside the selected Git worktree") from exc
    pathspecs = fixture_pathspecs(project_prefix)
    files = tracked_paths(repo_root, pathspecs)
    if not any(path == project_prefix or path.startswith(project_prefix + "/") for path in files):
        raise ValueError(f"CMRU fixture has no tracked project files: {project_root}")

    required = {
        *(path.as_posix() for path in ROOT_CMRU_ARTIFACTS),
        *(path.as_posix() for path in EXTERNAL_DOC_ARTIFACTS),
        *(path.as_posix() for path in ESTATE_CONFIG_FIXTURES),
    }
    # A file pathspec must be tracked itself; a tree pathspec must select a file.
    missing = sorted(
        spec for spec in required
        if not any(path == spec or path.startswith(spec + "/") for path in files)
    )
    if missing:
        raise ValueError(f"required tracked CMRU fixture inputs are missing: {', '.join(missing)}")
    for relative in SHARED_LIBRARIES:
        if not any(path == relative.as_posix() or path.startswith(relative.as_posix() + "/") for path in files):
            raise ValueError(f"required shared CMRU library has no tracked files: {relative}")

    for relative in files:
        source = repo_root / relative
        destination = workspace / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            destination.symlink_to(os.readlink(source))
        elif source.is_file():
            shutil.copy2(source, destination)
        else:
            raise ValueError(f"tracked CMRU fixture input is not a file or symlink: {source}")
    return workspace / project_prefix
