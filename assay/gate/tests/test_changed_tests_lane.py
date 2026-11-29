"""B573: the `changed-tests` non-host lane and its selection script.

`tooling-tests` runs a hand-maintained file list plus ``"$@"``; a test file the
branch ADDS is in no `tooling-tests` selection, so no short pre-merge lane runs
it, although the whole-suite lanes do (B573: `tests/core/test_mutation_carry_forward.py`
passed every tooling-tests run and failed 8 tests on its first
self-qualification). `changed-tests` closes that gap by asking git which test
files this branch added or changed and running exactly those.

These tests drive the REAL script (``tools/changed-tests-select.sh``) against a
throwaway git repository materialised under ``tmp_path`` — a real ``git`` binary
is the only honest oracle for a git-derived selection, and a committed nested
repository is the worse alternative (assay/tests/conftest.py states the same
rule for its own GitRepo fixture).
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / "tools" / "changed-tests-select.sh"

#: Child-environment keys that would redirect git away from the fixture
#: repository (the same isolation assay/tests/conftest.py applies).
GIT_INJECTION_KEYS = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_CONFIG", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
    "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM",
}

TEST_ROOTS = ("assay/tests/core", "assay/gate/tests", "assay/analysis/tests")


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in GIT_INJECTION_KEYS}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo),
         "-c", "user.name=assay tests", "-c", "user.email=assay-tests@example.com",
         *args],
        capture_output=True, text=True, env=_git_env(), check=False,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed ({proc.returncode}): {proc.stderr}"
    )
    return proc.stdout


def _write(repo: Path, rel: str, text: str = "x = 1\n") -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def _run_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True, text=True, env=_git_env(), check=False,
    )


def _selected(repo_top: Path | str, base: str) -> list[str]:
    proc = _run_script(str(repo_top), base)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.splitlines()


def _fork(tmp_path: Path) -> tuple[Path, str]:
    """A repository with a ``base`` branch holding a seed commit.

    Returns the repository path and the base ref. The fixture carries one
    pre-existing changed-able test file plus a fixture file, so a test can tell
    "unchanged" from "changed" without inventing a second repository.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for root in TEST_ROOTS:
        _write(repo, f"{root}/test_existing.py")
    _write(repo, "assay/tests/core/helper.py")
    _write(repo, "assay/tests/fixtures/test_fixture_input.py")
    _write(repo, "assay/src/module.py")
    _commit(repo, "seed")
    _git(repo, "checkout", "-q", "-b", "topic")
    return repo, "main"


def test_added_modified_renamed_and_deleted_files(tmp_path: Path) -> None:
    """The whole diff vocabulary at once: what is in, and what is out."""
    repo, base = _fork(tmp_path)

    # added, in each of the three test roots
    for root in TEST_ROOTS:
        _write(repo, f"{root}/test_added.py")
    # modified (already on the base branch)
    _write(repo, "assay/tests/core/test_existing.py", "y = 2\n")
    # renamed: old path deleted, new path added, listed under the NEW path only
    (repo / "assay/gate/tests/test_existing.py").rename(
        repo / "assay/gate/tests/test_renamed.py"
    )
    # deleted: never listed
    (repo / "assay/analysis/tests/test_existing.py").unlink()
    # not a test file by name
    _write(repo, "assay/tests/core/conftest.py")
    # fixture input, which lives under the test tree but is not a test
    _write(repo, "assay/tests/fixtures/test_fixture_added.py")
    # outside the three test roots
    _write(repo, "assay/src/test_outside.py")
    _commit(repo, "change everything")

    assert _selected(repo, base) == [
        "analysis/tests/test_added.py",
        "gate/tests/test_added.py",
        "gate/tests/test_renamed.py",
        "tests/core/test_added.py",
        "tests/core/test_existing.py",
    ]


def test_the_three_test_roots_are_covered(tmp_path: Path) -> None:
    repo, base = _fork(tmp_path)
    _write(repo, "assay/tests/test_root_tests.py")
    _write(repo, "assay/gate/tests/test_root_gate.py")
    _write(repo, "assay/analysis/tests/test_root_analysis.py")
    _commit(repo, "one file per root")

    assert _selected(repo, base) == [
        "analysis/tests/test_root_analysis.py",
        "gate/tests/test_root_gate.py",
        "tests/test_root_tests.py",
    ]


def test_base_branch_change_after_the_fork_is_not_selected(tmp_path: Path) -> None:
    """``...`` semantics: ``<base>`` itself moving does not widen the selection."""
    repo, base = _fork(tmp_path)
    _write(repo, "assay/tests/core/test_on_topic.py")
    _commit(repo, "topic work")

    _git(repo, "checkout", "-q", "main")
    _write(repo, "assay/tests/core/test_on_base.py")
    _commit(repo, "main work after the fork")
    _git(repo, "checkout", "-q", "topic")

    assert _selected(repo, base) == ["tests/core/test_on_topic.py"]


def test_no_change_is_an_empty_selection_at_exit_zero(tmp_path: Path) -> None:
    repo, base = _fork(tmp_path)

    proc = _run_script(str(repo), base)
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_unknown_base_fails_closed_with_no_list(tmp_path: Path) -> None:
    repo, base = _fork(tmp_path)
    _write(repo, "assay/tests/core/test_added.py")
    _commit(repo, "work")

    proc = _run_script(str(repo), "no-such-ref")
    assert proc.returncode != 0
    assert proc.stdout == ""
    assert "merge-base" in proc.stderr


def test_not_a_repository_fails_closed_with_no_list(tmp_path: Path) -> None:
    not_a_repo = tmp_path / "plain"
    not_a_repo.mkdir()

    proc = _run_script(str(not_a_repo), "HEAD")
    assert proc.returncode != 0
    assert proc.stdout == ""


def test_wrong_argument_count_is_a_usage_error(tmp_path: Path) -> None:
    repo, base = _fork(tmp_path)
    for args in ((), (str(repo),), (str(repo), base, "extra"), ("", base), (str(repo), "")):
        proc = _run_script(*args)
        assert proc.returncode == 2, args
        assert proc.stdout == ""
        assert "usage" in proc.stderr


# --- the lane registration ---------------------------------------------------

def _lane() -> dict:
    config = tomllib.loads(
        (PROJECT_ROOT / "run-gate.toml").read_text(encoding="utf-8")
    )
    return config["lanes"]["changed-tests"]


def test_the_lane_is_registered_with_the_selection_script() -> None:
    lane = _lane()
    script = "\n".join(lane["argv"])

    assert lane["kind"] == "command"
    assert lane["environment"] == "tester-unified"
    assert lane["accepts_args"] is True
    # The default requires a clean tree, and the selection is read from
    # COMMITTED state (HEAD vs the merge base): an uncommitted edit would be
    # invisible beside the bytes pytest runs.
    assert "clean_tree" not in lane
    assert lane["budget"] == "30m"
    assert lane["stall_timeout"] == "30m"
    assert lane["resources"]["memory"] == "2g"

    assert "tools/changed-tests-select.sh" in script
    assert "{worktree}" in script
    assert "{base}" in script
    # The selectors after `--` must reach pytest as arguments, not be swallowed
    # by bash's `$0`: the lane script forwards "$@" to the pytest command.
    assert '"$@"' in script

    # The FOURTH element is bash's `$0` for the appended caller arguments. A
    # three-element argv loses the first selector: `bash -c script -k name`
    # binds `-k` to `$0` and runs `$@` as just `name`.
    argv = lane["argv"]
    assert len(argv) == 4
    assert argv[:2] == ["bash", "-c"]
    assert argv[3] == "changed-tests"


def test_the_first_selector_after_the_double_dash_survives() -> None:
    """Behaviour, not shape: run the lane's own argv with a selector appended.

    The lane's real argv supplies the `bash`, `-c` and `$0` elements; only the
    SCRIPT body (element 2) is replaced with a printer, so this exercises
    exactly what run-gate appends. Without element 3, bash binds `-k` to `$0`
    and stdout would be `name` alone; with it, both arguments reach `$@`.
    """
    argv = _lane()["argv"]
    assert len(argv) == 4, "the lane argv must carry its `$0` element"
    runner = [argv[0], argv[1], 'printf \'%s\\n\' "$@"', argv[3]]
    proc = subprocess.run(
        [*runner, "-k", "name"], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["-k", "name"]


def test_the_lane_runs_no_fixed_test_file_list() -> None:
    """A literal list would rot exactly the way tooling-tests' does (B573)."""
    script = "\n".join(_lane()["argv"])
    assert ".py" not in script


def test_the_lane_selects_before_pytest_and_has_the_empty_selection_branch() -> None:
    script = "\n".join(_lane()["argv"])

    assert script.index("changed-tests-select.sh") < script.index("-m pytest")
    # Captured into a variable, never into an array through a process
    # substitution: the redirection reports its READER's status, so a failed
    # selection would read as an empty one.
    assert 'selected="$(bash' in script
    assert "mapfile" not in script
    assert "no test file added or changed since" in script
