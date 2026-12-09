"""B601: every ``gate/tests`` file is in the `tooling-tests` lane or excluded by name.

The lane names its files one at a time, so a new ``gate/tests`` test file was in
no short pre-merge lane and a `tooling-tests` PASS said nothing about it. This
check fails when a file pytest would collect (``test_*.py`` or ``*_test.py``) is
in neither the lane's pytest arguments nor the exclusion table below, when an
exclusion names a file that no longer exists, or when an exclusion is also in
the lane.

Only a positional argument of a ``<python> -m pytest`` line counts as run. A
comment, another command and a node id do not. Any pytest option other than
``-q`` and ``-p`` fails the check, ``--ignore`` and ``--deselect`` included,
because they remove tests that the argument list appears to run; so does a shell
operator on a pytest line. The check reads only a plain script: a here-document,
a shell block or function, ``PYTEST_ADDOPTS``, another form of pytest invocation,
pytest ``addopts`` or an extra configuration file, and a collection hook in a
gate conftest all fail it.

Every exclusion carries a reason kind from a closed set and a one-line reason.
A file that nobody has evaluated yet also names the open backlog entry that owns
the evaluation.
"""

from __future__ import annotations

import shlex
import tomllib
from pathlib import Path
from typing import NamedTuple

import pytest

from gate.tests.support import PROJECT_ROOT

RUN_GATE_FILE = PROJECT_ROOT / "run-gate.toml"
BACKLOG_FILE = PROJECT_ROOT / "nyxloom-trove" / "4-backlog.md"
LANE = "tooling-tests"
GATE_TESTS = PROJECT_ROOT / "gate" / "tests"

TEST_FILE_PATTERNS = ("test_*.py", "*_test.py")
PLAIN_OPTIONS = frozenset({"-q"})
VALUE_OPTIONS = frozenset({"-p"})
SHELL_OPERATOR_CHARACTERS = frozenset("();<>|&")

# Tokens after which a line may be skipped, repeated or be data, not a command.
SHELL_BLOCK_TOKENS = frozenset(
    {"if", "then", "elif", "else", "fi", "for", "while", "until", "case", "esac"}
    | {"function", "{", "}", "()"}
)
PYTEST_CONFIG_FILES = ("pytest.ini", ".pytest.ini", "tox.ini", "setup.cfg")
COLLECTION_HOOKS = ("collect_ignore", "pytest_ignore_collect")

NOT_YET_EVALUATED = "not-yet-evaluated"
REASON_KINDS = frozenset(
    {
        NOT_YET_EVALUATED,
        "needs-host-resources",
        "needs-run-artifacts",
        "needs-toolchain",
    }
)


class Exclusion(NamedTuple):
    kind: str
    reason: str
    backlog_id: str | None = None


_UNEVALUATED = Exclusion(
    NOT_YET_EVALUATED,
    "not yet evaluated for this lane; collected by tester-unified",
    "B639",
)

# path -> why this lane does not run it
EXCLUSIONS: dict[str, Exclusion] = {
    "gate/tests/test_analysis_r2_pilot.py": _UNEVALUATED,
    "gate/tests/test_analysis_r2_pilot_host_check.py": Exclusion(
        "needs-run-artifacts",
        "host-side checks of a real B131 pilot's evidence after the judge "
        "container exits; needs that run's artifacts, not a lane-only checkout",
    ),
    "gate/tests/test_b105_report_check_real_plan.py": _UNEVALUATED,
    "gate/tests/test_b110_pilot_report_check.py": _UNEVALUATED,
    "gate/tests/test_b110_screen_report_check.py": _UNEVALUATED,
    "gate/tests/test_dependency_purity.py": _UNEVALUATED,
    "gate/tests/test_distribution_build_release.py": _UNEVALUATED,
    "gate/tests/test_distribution_release_wheel.py": _UNEVALUATED,
    "gate/tests/test_gate_failure_diagnostics.py": _UNEVALUATED,
    "gate/tests/test_go_helper_is_packaged.py": _UNEVALUATED,
    "gate/tests/test_javascript_qualification_node_version.py": Exclusion(
        "needs-toolchain",
        "needs a Node toolchain on PATH (gate/tests/node_toolchain.py); the "
        "tester-unified image ships none",
    ),
    "gate/tests/test_qualify_sql.py": _UNEVALUATED,
    "gate/tests/test_resource_limit_cgroup.py": Exclusion(
        "needs-host-resources",
        "needs the tester-unified outer runner's resource-observer socket and "
        "live cgroup v2 ancestor counters (ASSAY_RESOURCE_OBSERVER_SOCKET)",
    ),
    "gate/tests/test_self_hosting.py": _UNEVALUATED,
    "gate/tests/test_standalone.py": _UNEVALUATED,
    "gate/tests/test_verdict_schema_wheel.py": _UNEVALUATED,
    "gate/tests/qualification/test_go_r1_real.py": _UNEVALUATED,
    "gate/tests/qualification/test_javascript_real_vitest.py": _UNEVALUATED,
}


def _line_tokens(line: str) -> list[str]:
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def _pytest_argument_lists(script: str) -> list[list[str]]:
    assert "PYTEST_ADDOPTS" not in script, (
        f"the {LANE} lane script mentions PYTEST_ADDOPTS; it can drop tests "
        "that the pytest arguments appear to run"
    )
    commands = []
    for line in script.replace("\\\n", " ").split("\n"):
        tokens = _line_tokens(line)
        blocks = [
            token
            for token in tokens
            if token in SHELL_BLOCK_TOKENS or token.startswith("<<")
        ]
        assert not blocks, (
            f"shell construct {blocks[0]!r} in the {LANE} lane script; "
            "this check cannot tell whether the pytest line runs"
        )
        if not any(token.rsplit("/", 1)[-1] == "pytest" for token in tokens):
            continue
        assert tokens[1:3] == ["-m", "pytest"], (
            f"unrecognised pytest invocation in the {LANE} lane: "
            f"{line.strip()!r}; this check reads only `<python> -m pytest ...`"
        )
        commands.append(tokens[3:])
    assert commands, f"no `<python> -m pytest` line in the {LANE} lane script"
    return commands


def _run_test_paths(script: str) -> set[str]:
    """The ``gate/tests`` files the script gives pytest as positional arguments."""
    paths: set[str] = set()
    for arguments in _pytest_argument_lists(script):
        remaining = iter(arguments)
        for token in remaining:
            assert not set(token) <= SHELL_OPERATOR_CHARACTERS, (
                f"shell operator {token!r} on a pytest line of the {LANE} lane; "
                "this check cannot tell what runs"
            )
            if token in VALUE_OPTIONS:
                next(remaining, None)
            elif token.startswith("-"):
                assert token in PLAIN_OPTIONS, (
                    f"pytest option {token!r} in the {LANE} lane is not "
                    "understood by this check (--ignore and --deselect are "
                    "refused: they remove tests the arguments appear to run)"
                )
            elif token.startswith("gate/tests/") and token.endswith(".py"):
                paths.add(token)
    return paths


def _lane_test_paths() -> set[str]:
    config = tomllib.loads(RUN_GATE_FILE.read_text(encoding="utf-8"))
    argv = config["lanes"][LANE]["argv"]
    assert argv[:2] == ["bash", "-c"], (
        f"the {LANE} lane is no longer `bash -c <script>`"
    )
    return _run_test_paths(argv[2])


def _collected_test_files(directory: Path, root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for pattern in TEST_FILE_PATTERNS
        for path in directory.rglob(pattern)
    }


def _backlog_entry_is_open(backlog: str, backlog_id: str) -> bool:
    _, found, tail = backlog.partition(f"\n## {backlog_id} ")
    return bool(found) and "\n**Status: OPEN" in tail.split("\n## ", 1)[0]


def _exclusion_problem(path: str, exclusion: Exclusion, backlog: str) -> str | None:
    if exclusion.kind not in REASON_KINDS:
        return f"{path}: unknown reason kind {exclusion.kind!r}"
    if not exclusion.reason.strip() or "\n" in exclusion.reason:
        return f"{path}: the reason must be one non-empty line"
    if exclusion.kind != NOT_YET_EVALUATED:
        return None
    if exclusion.backlog_id is None:
        return f"{path}: a not-yet-evaluated exclusion needs a backlog id"
    if not _backlog_entry_is_open(backlog, exclusion.backlog_id):
        return f"{path}: {exclusion.backlog_id} is not an open backlog entry"
    return None


def _configuration_problems(root: Path) -> list[str]:
    """Pytest configuration that could drop files the lane's arguments name."""
    problems = []
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    options = pyproject.get("tool", {}).get("pytest", {}).get("ini_options", {})
    if "addopts" in options:
        problems.append("pyproject.toml sets pytest addopts")
    problems.extend(
        f"{name} can configure pytest and is not read by this check"
        for name in PYTEST_CONFIG_FILES
        if (root / name).exists()
    )
    conftests = [
        root / "conftest.py",
        root / "gate" / "conftest.py",
        *sorted((root / "gate" / "tests").rglob("conftest.py")),
    ]
    for conftest in conftests:
        if not conftest.is_file():
            continue
        text = conftest.read_text(encoding="utf-8")
        problems.extend(
            f"{conftest.relative_to(root).as_posix()} uses {hook}"
            for hook in COLLECTION_HOOKS
            if hook in text
        )
    return problems


def test_pytest_configuration_cannot_drop_the_lane_files() -> None:
    assert _configuration_problems(PROJECT_ROOT) == []


def test_configuration_that_could_drop_tests_is_reported(tmp_path: Path) -> None:
    tests = tmp_path / "gate" / "tests"
    tests.mkdir(parents=True)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    assert _configuration_problems(tmp_path) == []

    pyproject.write_text(
        '[tool.pytest.ini_options]\naddopts = "-q"\n', encoding="utf-8"
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests / "conftest.py").write_text(
        'collect_ignore = ["test_a.py"]\n', encoding="utf-8"
    )

    assert _configuration_problems(tmp_path) == [
        "pyproject.toml sets pytest addopts",
        "pytest.ini can configure pytest and is not read by this check",
        "gate/tests/conftest.py uses collect_ignore",
    ]


def test_every_gate_test_file_is_in_the_tooling_lane_or_excluded() -> None:
    lane_paths = _lane_test_paths()
    collected = _collected_test_files(GATE_TESTS, PROJECT_ROOT)

    assert collected, "no gate/tests files found; the check would be vacuous"
    unreported = sorted(collected - lane_paths - set(EXCLUSIONS))
    assert not unreported, (
        "these gate/tests files run in neither the tooling-tests lane nor an "
        "exclusion; add them to run-gate.toml or to EXCLUSIONS with a reason: "
        + ", ".join(unreported)
    )

    duplicated = sorted(set(EXCLUSIONS) & lane_paths)
    assert not duplicated, (
        "these files are both excluded and listed in the tooling-tests lane: "
        + ", ".join(duplicated)
    )

    backlog = BACKLOG_FILE.read_text(encoding="utf-8")
    for path, exclusion in EXCLUSIONS.items():
        assert (PROJECT_ROOT / path).is_file(), (
            f"stale exclusion: {path} does not exist"
        )
        assert _exclusion_problem(path, exclusion, backlog) is None


def test_both_pytest_file_name_patterns_are_collected(tmp_path: Path) -> None:
    directory = tmp_path / "gate" / "tests" / "sub"
    directory.mkdir(parents=True)
    for name in ("test_first.py", "second_test.py", "helper.py"):
        (directory / name).write_text("", encoding="utf-8")

    assert _collected_test_files(tmp_path / "gate" / "tests", tmp_path) == {
        "gate/tests/sub/test_first.py",
        "gate/tests/sub/second_test.py",
    }


def test_only_pytest_positional_arguments_count_as_run() -> None:
    script = (
        '"$venv/bin/python" -m pytest -q -p no:cacheprovider \\\n'
        "  gate/tests/test_a.py \\\n"
        '  gate/tests/test_node.py::test_one "$@"\n'
        "# python -m pytest gate/tests/test_comment.py\n"
        "echo gate/tests/test_echo.py\n"
        "python -m pytest gate/tests/test_c.py  # gate/tests/test_trailing.py\n"
    )

    assert _run_test_paths(script) == {
        "gate/tests/test_a.py",
        "gate/tests/test_c.py",
    }


@pytest.mark.parametrize(
    "option",
    [
        "--ignore=gate/tests/test_b.py",
        "--ignore gate/tests/test_b.py",
        "--ignore=gate",
        "--deselect=gate/tests/test_b.py::test_one",
        "--deselect gate/tests/test_b.py::test_one",
        "--ignore-glob=*_b.py",
    ],
)
def test_options_that_could_drop_tests_are_refused(option: str) -> None:
    script = f"python -m pytest gate/tests/test_b.py {option}\n"

    with pytest.raises(AssertionError, match="not understood by this check"):
        _run_test_paths(script)


@pytest.mark.parametrize(
    "tail", ["; echo gate/tests/test_b.py", "|| true", "| tee log"]
)
def test_a_shell_operator_on_a_pytest_line_is_refused(tail: str) -> None:
    script = f"python -m pytest gate/tests/test_a.py {tail}\n"

    with pytest.raises(AssertionError, match="shell operator"):
        _run_test_paths(script)


@pytest.mark.parametrize(
    ("script", "message"),
    [
        (": <<'X'\npython -m pytest gate/tests/test_a.py\nX\n", "shell construct"),
        (
            "if true; then\n  python -m pytest gate/tests/test_a.py\nfi\n",
            "shell construct",
        ),
        ("run() {\n  python -m pytest gate/tests/test_a.py\n}\n", "shell construct"),
        (
            "export PYTEST_ADDOPTS=--co\npython -m pytest gate/tests/test_a.py\n",
            "PYTEST_ADDOPTS",
        ),
        (
            "PYTHONPATH=x python -m pytest gate/tests/test_a.py\n",
            "unrecognised pytest invocation",
        ),
        (
            "timeout 20m python -m pytest gate/tests/test_a.py\n",
            "unrecognised pytest invocation",
        ),
        ('"$venv/bin/pytest" gate/tests/test_a.py\n', "unrecognised pytest invocation"),
        ("echo done\n", "no `<python> -m pytest` line"),
    ],
)
def test_a_script_the_check_cannot_read_fails_with_its_shape(
    script: str, message: str
) -> None:
    with pytest.raises(AssertionError, match=message):
        _run_test_paths(script)


_FIXTURE_BACKLOG = (
    "# backlog\n"
    "\n## B1 — open\n\n**Status: OPEN (filed today).**\n"
    "\n## B2 — closed\n\n**Status: FIXED.**\n"
    "\n## Notes\n\n**Status: OPEN (not an entry).**\n"
    "\n## B10 — another\n\n**Status: OPEN (filed today).**\n"
)


@pytest.mark.parametrize(
    ("exclusion", "problem"),
    [
        (Exclusion("needs-toolchain", "needs a tool"), None),
        (Exclusion(NOT_YET_EVALUATED, "later", "B1"), None),
        (Exclusion("because", "later"), "unknown reason kind"),
        (Exclusion("needs-toolchain", "  "), "one non-empty line"),
        (Exclusion("needs-toolchain", "a\nb"), "one non-empty line"),
        (Exclusion(NOT_YET_EVALUATED, "later"), "needs a backlog id"),
        (Exclusion(NOT_YET_EVALUATED, "later", "B2"), "not an open backlog entry"),
        (Exclusion(NOT_YET_EVALUATED, "later", "B3"), "not an open backlog entry"),
        (Exclusion(NOT_YET_EVALUATED, "later", "B10"), None),
    ],
)
def test_exclusion_reasons_are_a_closed_tracked_set(
    exclusion: Exclusion, problem: str | None
) -> None:
    found = _exclusion_problem("gate/tests/test_x.py", exclusion, _FIXTURE_BACKLOG)

    if problem is None:
        assert found is None
    else:
        assert found is not None and problem in found
