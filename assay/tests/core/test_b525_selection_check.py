"""B525: an R2 lane whose argv names test FILES explicitly must not silently
leave out tests of the mutated code.

The defect: ``argv = ["pytest", "tests/test_a.py"]`` selects exactly that file.
A test added later, outside that list, never runs against a mutant, so the lane
reports false survivors after hours of work and says nothing. After this
package such a lane WARNS before any mutant runs (default) or refuses
(``judge.mutation.strict_test_selection = true``), and a test left out on
purpose is declared by naming that file with ``--ignore``.

Every row of the handoff's test list (a-m) has its test below, named after it.
"""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import (
    R0_LANE,
    GitRepo,
    Project,
    completed_process,
    make_lane,
    make_r2_judge,
    set_key,
)

from assay import isolation, runner, selection_check, verify
from assay.adapters.python import PythonAdapter
from assay.config import MutationConfig, load_lane_file
from assay.errors import AssayError, LaneConfigError, Outcome, ReasonCode

#: One ``compare-swap`` site: the adapter's own closed catalogue turns
#: ``x > 0`` into exactly one mutant (``>=``).
SOURCE = "def f(x):\n    return x > 0\n"

_IMPORTS_TARGET = "import src.mod\n"

#: The lane's argv shape this package is about: pytest plus ONE explicit
#: positional test FILE selector.
_ARGV = ("python", "-m", "pytest", "-q", "tests/test_selected.py")


def _mutation(**kwargs) -> MutationConfig:
    base = {
        "jobs": 1,
        "max_mutants": 10,
        "operators": ("python:compare-swap",),
        # Liveness is orthogonal here and would inject a plugin into the
        # project root; off keeps these fixtures to what this package judges.
        "liveness": "false",
    }
    base.update(kwargs)
    return MutationConfig(**base)


def _whole_target_lane(repo: GitRepo, files: dict[str, str], *, argv=_ARGV, strict=False):
    for name, text in files.items():
        repo.write(name, text)
    head = repo.commit_all("seed the B525 whole-target fixture")
    judge = make_r2_judge(
        source_root_paths=(repo.path / "src",),
        base=head,
        mutation=_mutation(strict_test_selection=strict),
    )
    judge = replace(judge, mode="whole_target", targets=("src/mod.py",), base=None)
    return head, make_lane(rigor=("R0", "R2"), judge=judge, argv=tuple(argv))


def _changed_lines_lane(repo: GitRepo, *, argv=_ARGV, strict=False, subject=SOURCE):
    repo.write(".gitignore", "cov.json\n")
    repo.write("src/mod.py", "def f(x):\n    return 0\n")
    repo.write("src/other.py", "def g(y):\n    return 1\n")
    repo.write("tests/test_mod.py", "from src import mod\n")
    repo.write("tests/test_other.py", "from src import other\n")
    repo.write("tests/test_selected.py", "\n")
    base = repo.commit_all("seed the B525 changed-lines base")
    repo.write("src/mod.py", subject)
    repo.write("README.md", "changed\n")
    head = repo.commit_all("change src/mod.py")
    judge = make_r2_judge(
        source_root_paths=(repo.path / "src",),
        base=base,
        mutation=_mutation(strict_test_selection=strict),
    )
    judge = replace(judge, mode="changed_lines", targets=None)
    return head, make_lane(rigor=("R0", "R2"), judge=judge, argv=tuple(argv))


def _run(
    repo: GitRepo,
    head: str,
    lane,
    process_runner,
    *,
    diagnostics=None,
    argv_append=(),
    project_root=None,
):
    return runner.run_lane(
        lane,
        argv_append=argv_append,
        commit=head,
        repo=repo.path,
        project_root=repo.path if project_root is None else project_root,
        adapter=PythonAdapter(),
        assay_version="0.1.0",
        process_runner=process_runner,
        diagnostics=diagnostics,
    )


def _survivors(argv, *, env, cwd, timeout):
    """A passing baseline and a passing ``>=``-mutated copy: the mutant
    SURVIVES, which is the FAIL/MUTANTS_SURVIVED shape a lane with an
    unlisted test really produces."""
    return completed_process(list(argv), returncode=0, stdout="", stderr="")


def _kill_on_mutation(argv, *, env, cwd, timeout):
    text = (Path(cwd) / "src" / "mod.py").read_text(encoding="utf-8")
    return completed_process(
        list(argv), returncode=0 if "x > 0" in text else 1, stdout="", stderr=""
    )


class _Recording:
    def __init__(self, inner):
        self.inner = inner
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, argv, *, env, cwd, timeout):
        self.calls.append(tuple(argv))
        return self.inner(argv, env=env, cwd=cwd, timeout=timeout)


def _files(omitted: str = _IMPORTS_TARGET) -> dict[str, str]:
    return {
        "src/mod.py": SOURCE,
        # Selected by the default argv, and imports nothing, so a test that
        # names another file cannot be confused with its neighbour's warning.
        "tests/test_selected.py": "def test_y():\n    assert True\n",
        "tests/test_omitted.py": omitted,
    }


def _diagnostics() -> io.StringIO:
    return io.StringIO()


# --- (a) the default: warn, name the file and target, and still measure -----


def test_a_an_unlisted_importing_test_file_warns_and_the_fail_claim_carries_it(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _files())
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    r2 = verdict.claims[1]
    assert r2.status is Outcome.FAIL
    assert r2.reason_code is ReasonCode.MUTANTS_SURVIVED
    # The candidates still ran: the warning never changes what R2 measures.
    assert r2.mutation is not None and r2.mutation.total == 1
    text = diagnostics.getvalue()
    assert "1 test file(s)" in text
    assert "tests/test_omitted.py -> src/mod.py" in text
    assert "--ignore=<file>" in text
    assert r2.detail is not None
    assert "tests/test_omitted.py -> src/mod.py" in r2.detail
    assert verify.verify_document(verdict.to_dict()) == []


# --- (b) a passing run warns on the stream only -----------------------------


def test_b_all_mutants_killed_is_a_detail_free_pass_that_saw_the_warning(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _files())
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _kill_on_mutation, diagnostics=diagnostics)

    r2 = verdict.claims[1]
    assert r2.status is Outcome.PASS
    # A PASS claim cannot carry a detail (schema and verifier): stream only.
    assert r2.detail is None and r2.detail_dropped_bytes is None
    assert "tests/test_omitted.py -> src/mod.py" in diagnostics.getvalue()
    assert verify.verify_document(verdict.to_dict()) == []


# --- (c) an existing claim detail is kept FIRST, then the join is bounded ---


def test_c_an_omission_declares_exactly_one_of_target_and_problem():
    with pytest.raises(ValueError, match="exactly one of target/problem"):
        selection_check.Omission(test_file="tests/test_a.py")
    with pytest.raises(ValueError, match="exactly one of target/problem"):
        selection_check.Omission(
            test_file="tests/test_a.py", target="src/mod.py", problem="x"
        )


def test_c_an_existing_detail_stays_first_and_the_join_respects_the_bound():
    from assay.verdict import CLAIM_DETAIL_BYTES

    existing = "B531: this report names no survived mutant its selection ran"
    detail = selection_check.with_existing_detail(existing, "WARNING: selection")
    assert detail.text.startswith(existing)
    assert "WARNING: selection" in detail.text
    assert detail.dropped_bytes == 0

    long_existing = "x" * (CLAIM_DETAIL_BYTES + 50)
    bounded = selection_check.with_existing_detail(long_existing, "WARNING: selection")
    assert bounded.text.startswith("x" * 10)
    assert len(bounded.text.encode("utf-8")) <= CLAIM_DETAIL_BYTES
    assert bounded.dropped_bytes > 0

    warning_only = selection_check.with_existing_detail(None, "WARNING: selection")
    assert warning_only.text == "WARNING: selection"
    assert warning_only.dropped_bytes == 0

    # The guard that makes the return type non-Optional is reachable and says
    # why: this module never composes an empty warning.
    with pytest.raises(ValueError, match="never empty"):
        selection_check.with_existing_detail(None, "")


# --- (d) strict: refuse before any mutant is discovered ---------------------


def test_d_strict_refuses_with_the_same_text_and_runs_no_candidate(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _files(), strict=True)
    diagnostics = _diagnostics()
    recording = _Recording(_survivors)

    verdict = _run(git_repo, head, lane, recording, diagnostics=diagnostics)

    assert verdict.outcome is Outcome.ERROR
    r2 = verdict.claims[1]
    assert r2.status is Outcome.ERROR
    assert r2.reason_code is ReasonCode.BAD_LANE_CONFIG
    assert r2.detail is not None
    assert "tests/test_omitted.py -> src/mod.py" in r2.detail
    assert "assay: ERROR/BAD_LANE_CONFIG" in diagnostics.getvalue()
    # Only the baseline ran: the refusal precedes discovery and execution.
    assert len(recording.calls) == 1
    assert verify.verify_document(verdict.to_dict()) == []


# --- (e) a per-file --ignore declares the omission --------------------------


@pytest.mark.parametrize(
    "ignore_tokens",
    [("--ignore=tests/test_omitted.py",), ("--ignore", "tests/test_omitted.py")],
    ids=["inline", "two-tokens"],
)
def test_e_a_per_file_ignore_silences_the_warning_and_satisfies_strict(
    git_repo: GitRepo, ignore_tokens
):
    head, lane = _whole_target_lane(
        git_repo, _files(), argv=(*_ARGV, *ignore_tokens), strict=True
    )
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()
    r2 = verdict.claims[1]
    # Strict did not fire: the ordinary measured outcome stands.
    assert r2.reason_code is ReasonCode.MUTANTS_SURVIVED
    # The declaration is already visible on the verdict, no new field needed.
    assert all(token in verdict.argv_declared for token in ignore_tokens)
    assert verify.verify_document(verdict.to_dict()) == []


# --- (f) a directory ignore, --ignore-glob and --deselect never silence -----


@pytest.mark.parametrize(
    "tokens",
    [
        ("--ignore=tests",),
        ("--ignore=tests/",),
        ("--ignore-glob=tests/*.py",),
        ("--deselect", "tests/test_omitted.py::test_x"),
    ],
    ids=["directory", "directory-slash", "ignore-glob", "deselect"],
)
def test_f_a_directory_ignore_a_glob_and_a_deselect_still_report(
    git_repo: GitRepo, tokens
):
    head, lane = _whole_target_lane(git_repo, _files(), argv=(*_ARGV, *tokens))
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "tests/test_omitted.py -> src/mod.py" in diagnostics.getvalue()


# --- (g) naming the file, or a directory containing it, satisfies the check -


@pytest.mark.parametrize(
    "selectors",
    [
        ("tests/test_omitted.py",),
        ("tests/test_omitted.py::test_x",),
        # The directory alone must select the omitted file: naming that file
        # beside it would make these two rows unable to fail.
        ("tests/test_selected.py", "tests"),
        ("tests/test_selected.py", "tests/"),
    ],
    ids=["file", "node", "directory", "directory-slash"],
)
def test_g_naming_the_file_or_its_directory_satisfies_the_check(
    git_repo: GitRepo, selectors
):
    head, lane = _whole_target_lane(
        git_repo, _files(), argv=("python", "-m", "pytest", "-q", *selectors)
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()


# --- (h) the check is inert wherever it cannot be sure ----------------------


def test_h_an_unlisted_test_file_that_imports_nothing_is_not_reported(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(
        git_repo,
        {
            "src/mod.py": SOURCE,
            "tests/test_selected.py": "\n",
            "tests/test_unlisted.py": "def test_y():\n    assert True\n",
        },
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()


@pytest.mark.parametrize(
    "argv",
    [
        # Directory-only selections, -k filters, no positional selector, non-
        # pytest argv and a shell wrapper are all out of the decided scope.
        ("python", "-m", "pytest", "-q", "tests"),
        ("python", "-m", "pytest", "-q", "-k", "test_x"),
        ("python", "-m", "pytest", "-q"),
        ("check",),
        ("/bin/sh", "-c", "pytest tests/test_selected.py"),
    ],
    ids=["directory", "k-filter", "no-selector", "not-pytest", "shell-wrapper"],
)
def test_h_out_of_scope_argv_shapes_never_report(git_repo: GitRepo, argv):
    # An importing, unlisted test file EXISTS, so a warning here would be the
    # check running where the decided behaviour says it must not.
    head, lane = _whole_target_lane(
        git_repo,
        {
            "src/mod.py": SOURCE,
            "tests/test_selected.py": "def test_x():\n    assert True\n",
            "tests/test_unlisted.py": _IMPORTS_TARGET,
        },
        argv=argv,
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()


# --- (i) the four static import forms, and the package-prefixed source root --


@pytest.mark.parametrize(
    ("source", "modules", "expected"),
    [
        ("import m\n", ("m",), True),
        ("from m import x\n", ("m",), True),
        ("from p import m\n", ("p.m",), True),
        ('importlib.import_module("p.m")\n', ("p.m",), True),
        ('__import__("m")\n', ("m",), True),
        # A package target is imported by importing any of its submodules.
        ("import pkg.sub\n", ("pkg",), True),
        # Relative and indirect imports are documented limits, not evidence.
        ("from . import m\n", ("m",), False),
        ("from .m import x\n", ("m",), False),
        ("import other\n", ("m",), False),
        # Not a prefix match on a longer name.
        ("import m_extra\n", ("m",), False),
    ],
)
def test_i_static_import_extraction_sees_only_the_documented_forms(
    source: str, modules: tuple[str, ...], expected: bool
):
    imported = selection_check.imported_modules(source)
    assert selection_check.names_mutated_module(imported, modules) is expected


def test_i_module_names_cover_the_project_path_and_a_package_prefixed_root():
    from pathlib import PurePosixPath

    root = PurePosixPath("src/assay")
    names = selection_check.module_names(
        "src/assay/verdict.py",
        project_prefix=PurePosixPath("."),
        source_roots=(root, PurePosixPath("src")),
        package_dirs=frozenset({root}),
    )
    # The project-relative dotted path, and the source-root-relative name
    # prefixed by the root's own name when that directory is a package.
    assert names == ("src.assay.verdict", "assay.verdict")

    init_names = selection_check.module_names(
        "src/assay/__init__.py",
        project_prefix=PurePosixPath("."),
        source_roots=(root, PurePosixPath("src")),
        package_dirs=frozenset({root}),
    )
    # `__init__.py` maps to the package itself.
    assert init_names == ("src.assay", "assay")


def test_i_a_transitive_import_is_not_followed(git_repo: GitRepo):
    head, lane = _whole_target_lane(
        git_repo,
        {
            "src/mod.py": SOURCE,
            "src/helper.py": "import src.mod\n",
            "tests/test_selected.py": "import src.helper\n",
            "tests/test_omitted.py": "import src.helper\n",
        },
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()


# --- (j) changed_lines: only importers of CHANGED files count ---------------


def test_j_a_changed_lines_lane_names_only_the_changed_targets_importers(
    git_repo: GitRepo,
):
    head, lane = _changed_lines_lane(git_repo)
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    text = diagnostics.getvalue()
    assert "tests/test_mod.py -> src/mod.py" in text
    # src/other.py did not change, so its importer is not a target's test.
    assert "tests/test_other.py" not in text
    assert verdict.claims[1].mutation is not None
    assert verify.verify_document(verdict.to_dict()) == []


def test_j_an_empty_target_list_warns_nothing_and_does_not_crash(
    git_repo: GitRepo,
):
    # The second commit leaves the only source file byte-identical: no added
    # line resolves a target, so there is no omission it could name.
    head, lane = _changed_lines_lane(
        git_repo, subject="def f(x):\n    return 0\n"
    )
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert verdict.outcome is Outcome.INCONCLUSIVE
    assert "test file(s)" not in diagnostics.getvalue()


# --- (k) an unreadable or unparseable unlisted test file is reported --------


def _unparseable_files() -> dict[str, str]:
    return {
        "src/mod.py": SOURCE,
        "tests/test_selected.py": "\n",
        "tests/test_broken.py": _IMPORTS_TARGET + "def f(:\n",
    }


def test_k_an_unparseable_unlisted_test_file_is_reported_by_name(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _unparseable_files())
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    text = diagnostics.getvalue()
    assert "tests/test_broken.py -> unreadable test file" in text
    assert "syntax" in text


def test_k_strict_refuses_an_unparseable_unlisted_test_file(git_repo: GitRepo):
    head, lane = _whole_target_lane(git_repo, _unparseable_files(), strict=True)
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert verdict.claims[1].reason_code is ReasonCode.BAD_LANE_CONFIG
    assert "tests/test_broken.py" in diagnostics.getvalue()


def test_k_a_test_file_that_is_not_valid_utf8_is_reported_by_name(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _files())
    # Committed after the fixture so it is a tracked file of the judged
    # commit that cannot be decoded at all.
    broken = git_repo.path / "tests" / "test_bytes.py"
    broken.write_bytes(b"\xff\xfe\n")
    head = git_repo.commit_all("add a non-UTF-8 test file")
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "tests/test_bytes.py -> unreadable test file" in diagnostics.getvalue()


# --- (l) a file the lane's own command created does not count ---------------


def test_l_an_untracked_test_file_written_by_the_command_does_not_count(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(
        git_repo,
        {
            ".gitignore": "created/\n",
            "src/mod.py": SOURCE,
            "tests/test_selected.py": "\n",
        },
    )
    diagnostics = _diagnostics()

    def writes_a_test(argv, *, env, cwd, timeout):
        target = Path(cwd) / "created" / "test_new.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_IMPORTS_TARGET, encoding="utf-8")
        return completed_process(list(argv), returncode=0, stdout="", stderr="")

    _run(git_repo, head, lane, writes_a_test, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()


# --- (m) the lane key -------------------------------------------------------

_LANE_JUDGE = (
    '\n[lanes.package.judge]\nlanguage = "{language}"\nsource_roots = ["src"]\n'
    'base = "main"\n'
)
_LANE_ISOLATION = '\n[lanes.package.isolation]\nsnapshot_selection = "repository"\n'
_LANE_MUTATION = (
    '\n[lanes.package.judge.mutation]\njobs = 1\nmax_mutants = 50\n'
    'operators = ["python:compare-swap"]\n'
)
_FILES_ARGV = '["python", "-m", "pytest", "tests/test_a.py", "-q"]'


def _lane_text(extra: str, *, argv: str = _FILES_ARGV, language: str = "python") -> str:
    body = set_key(R0_LANE, "rigor", '["R0", "R2"]')
    body = set_key(body, "argv", argv)
    judge = _LANE_JUDGE.format(language=language)
    mutation = _LANE_MUTATION if language == "python" else _LANE_MUTATION.replace(
        '"python:compare-swap"', f'"{language}:compare-swap"'
    )
    return body + _LANE_ISOLATION + judge + mutation + extra


def test_m_the_key_is_absent_when_undeclared_and_false_by_default(project: Project):
    mutation = load_lane_file(project.write(_lane_text(""))).lane("package").judge.mutation
    assert mutation.strict_test_selection is False
    assert "strict_test_selection" not in mutation.as_declared()


def test_m_the_key_loads_and_is_echoed(project: Project):
    path = project.write(_lane_text("strict_test_selection = true\n"))
    mutation = load_lane_file(path).lane("package").judge.mutation
    assert mutation.strict_test_selection is True
    assert mutation.as_declared()["strict_test_selection"] is True


@pytest.mark.parametrize(
    "extra,argv,language,message",
    [
        ('strict_test_selection = "yes"\n', _FILES_ARGV, "python", "must be a boolean"),
        (
            "strict_test_selection = true\n",
            '["make", "test"]',
            "python",
            "literally invokes pytest",
        ),
        (
            "strict_test_selection = true\n",
            _FILES_ARGV,
            "go",
            "judge.language = 'go'",
        ),
    ],
)
def test_m_inapplicable_or_malformed_strict_keys_refuse_at_load(
    project: Project, extra, argv, language, message
):
    with pytest.raises(LaneConfigError, match=message):
        load_lane_file(project.write(_lane_text(extra, argv=argv, language=language)))


def test_m_strict_refuses_at_load_an_argv_whose_options_cannot_be_read(
    project: Project,
):
    argv = '["pytest", "tests/test_a.py", "--timeout=5"]'
    path = project.write(_lane_text("strict_test_selection = true\n", argv=argv))
    with pytest.raises(LaneConfigError, match="cannot read the pytest options"):
        load_lane_file(path)


def test_d_strict_refuses_an_appended_argv_whose_options_cannot_be_read(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(git_repo, _files(), strict=True)
    lane = replace(lane, allow_argv_append=True)

    verdict = _run(
        git_repo, head, lane, _survivors, argv_append=("--timeout=5",)
    )

    r2 = verdict.claims[1]
    assert r2.reason_code is ReasonCode.BAD_LANE_CONFIG
    assert "cannot read the pytest options" in r2.detail
    assert verify.verify_document(verdict.to_dict()) == []


def test_h_unreadable_options_without_strict_change_nothing(git_repo: GitRepo):
    head, lane = _whole_target_lane(git_repo, _files(), argv=(*_ARGV, "--timeout=5"))
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()
    assert verdict.claims[1].reason_code is ReasonCode.MUTANTS_SURVIVED


@pytest.mark.parametrize(
    "launcher",
    [("python", "-B", "-m", "pytest"), ("/opt/venv/bin/pytest",)],
    ids=["interpreter-flag", "pytest-path"],
)
def test_h_only_the_tokens_after_pytest_are_pytest_options(
    git_repo: GitRepo, launcher
):
    head, lane = _whole_target_lane(
        git_repo, _files(), argv=(*launcher, "tests/test_selected.py")
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "tests/test_omitted.py -> src/mod.py" in diagnostics.getvalue()


def test_g_the_launcher_name_is_not_a_directory_selector(git_repo: GitRepo):
    files = _files()
    files["python/test_launcher.py"] = _IMPORTS_TARGET
    head, lane = _whole_target_lane(git_repo, files)
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "python/test_launcher.py -> src/mod.py" in diagnostics.getvalue()


def test_g_selectors_and_ignores_resolve_from_the_lane_cwd(git_repo: GitRepo):
    files = {
        "src/mod.py": SOURCE,
        "tests/unit/test_selected.py": "\n",
        "tests/unit/test_ignored.py": _IMPORTS_TARGET,
        "tests/integration/test_other.py": _IMPORTS_TARGET,
        "tests/integration/test_omitted.py": _IMPORTS_TARGET,
    }
    head, lane = _whole_target_lane(
        git_repo,
        files,
        argv=(
            "pytest",
            "test_selected.py",
            "../integration/test_other.py",
            "--ignore=test_ignored.py",
            # Absolute and escaping spellings name no file of the commit.
            "/nowhere/test_x.py",
            "../../../test_y.py",
        ),
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, replace(lane, cwd="tests/unit"), _survivors, diagnostics=diagnostics)

    text = diagnostics.getvalue()
    assert "1 test file(s)" in text
    assert "tests/integration/test_omitted.py -> src/mod.py" in text


# --- the warning on a claim R2 could not finish ------------------------------


@pytest.mark.parametrize(
    "message", ["discovery refused", "x" * 3000], ids=["short", "truncated"]
)
def test_c_an_r2_fault_claim_keeps_its_detail_and_carries_the_warning(
    git_repo: GitRepo, monkeypatch, message
):
    head, lane = _whole_target_lane(git_repo, _files())

    def refuses(*args, **kwargs):
        raise AssayError(
            message,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.GIT_FAILED,
        )

    monkeypatch.setattr(runner.mutation, "run_mutation", refuses)

    verdict = _run(git_repo, head, lane, _survivors)

    r2 = verdict.claims[1]
    assert r2.reason_code is ReasonCode.GIT_FAILED
    warning = selection_check.compose_warning(
        [selection_check.Omission(test_file="tests/test_omitted.py", target="src/mod.py")]
    )
    joined = f"{message}\n{warning}"
    assert r2.detail == joined[: len(r2.detail)]
    assert r2.detail.startswith(message[:100])
    assert len(r2.detail) + r2.detail_dropped_bytes == len(joined)
    assert verify.verify_document(verdict.to_dict()) == []


def test_k_a_lane_deadline_during_the_walk_is_a_budget_refusal_not_an_omission(
    git_repo: GitRepo, monkeypatch
):
    head, lane = _whole_target_lane(git_repo, _files(), strict=True)
    original = isolation.SnapshotRepository.read_regular_file

    def expires(self, path, *, timeout):
        if path.name == "test_omitted.py":
            raise AssayError(
                "the lane-wide deadline expired",
                outcome=Outcome.BUDGET_EXCEEDED,
                reason_code=ReasonCode.LANE_TIMEOUT,
            )
        return original(self, path, timeout=timeout)

    monkeypatch.setattr(isolation.SnapshotRepository, "read_regular_file", expires)
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    r2 = verdict.claims[1]
    assert r2.status is Outcome.BUDGET_EXCEEDED
    assert r2.reason_code is ReasonCode.LANE_TIMEOUT
    assert "unreadable test file" not in diagnostics.getvalue()
    assert verdict.claims[0].status is Outcome.PASS
    assert r2.mutation is None
    assert verify.verify_document(verdict.to_dict()) == []


def test_k_a_lane_deadline_escaping_the_mutation_run_verifies(
    git_repo: GitRepo, monkeypatch
):
    head, lane = _whole_target_lane(git_repo, _files())

    def expires(*args, **kwargs):
        raise AssayError(
            "the lane-wide deadline expired",
            outcome=Outcome.BUDGET_EXCEEDED,
            reason_code=ReasonCode.LANE_TIMEOUT,
        )

    monkeypatch.setattr(runner.mutation, "run_mutation", expires)

    verdict = _run(git_repo, head, lane, _survivors)

    r0, r2 = verdict.claims
    assert r0.status is Outcome.PASS
    assert r2.status is Outcome.BUDGET_EXCEEDED
    assert r2.reason_code is ReasonCode.LANE_TIMEOUT
    assert r2.mutation is None
    assert verify.verify_document(verdict.to_dict()) == []


def test_k_a_tracked_symlink_named_like_a_test_is_reported_unreadable(
    git_repo: GitRepo,
):
    for name, text in _files("\n").items():
        git_repo.write(name, text)
    (git_repo.path / "tests" / "test_link.py").symlink_to("test_selected.py")
    head, lane = _whole_target_lane(git_repo, {})
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert (
        f"tests/test_link.py -> {selection_check.UNREADABLE_READ}"
        in diagnostics.getvalue()
    )


def test_k_an_oversized_test_file_is_reported_unreadable(
    git_repo: GitRepo, monkeypatch
):
    monkeypatch.setattr(runner, "MAX_SOURCE_FILE_BYTES", 64)
    head, lane = _whole_target_lane(git_repo, _files("# padding\n" * 20))
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert (
        f"tests/test_omitted.py -> {selection_check.UNREADABLE_READ}"
        in diagnostics.getvalue()
    )


def test_i_calls_that_are_not_a_literal_import_add_nothing():
    source = (
        "f()\nobj.method('m')\nloader.import_module('m')\n"
        "a.b.import_module('m')\nimportlib.import_module(name)\n"
        "__import__()\n__import__(1)\ntable[0]('m')\n"
    )
    assert selection_check.imported_modules(source) == frozenset()


def test_i_a_path_outside_the_project_or_a_root_gets_no_name_from_it():
    from pathlib import PurePosixPath

    assert (
        selection_check.module_names(
            "other/x.py",
            project_prefix=PurePosixPath("pkg"),
            source_roots=(PurePosixPath("pkg/src"),),
            package_dirs=frozenset(),
        )
        == ()
    )


def test_e_ignore_spellings_that_name_no_file_are_dropped():
    from pathlib import PurePosixPath

    argv = (
        "pytest",
        "--ignore=",
        "--ignore=/abs/test_a.py",
        "--ignore",
        "../test_b.py",
        "--ignore=..",
        "--",
        "--ignore=test_c.py",
    )
    assert selection_check.file_ignores(argv, cwd=PurePosixPath(".")) == ()
    assert (
        selection_check.file_ignores(("--ignore",), cwd=PurePosixPath(".")) == ()
    )
    assert selection_check.is_test_file("test_a.txt") is False
    assert selection_check.is_test_file("a_test.py") is True


def test_e_exclusion_options_that_name_no_file_are_dropped():
    from pathlib import PurePosixPath

    # The empty spellings and the absolute ones are dropped for every option,
    # so an exclusion value that names no judged file hides nothing.
    argv = (
        "pytest",
        "--ignore=",
        "--ignore=/abs/test_a.py",
        "--ignore-glob=",
        "--ignore-glob=/abs/*.py",
        "--deselect",
        "../test_b.py::test_x",
        # An option with no value left is no exclusion at all.
        "--deselect",
    )
    cwd = PurePosixPath(".")
    for test_file in ("test_a.py", "tests/test_a.py"):
        assert (
            selection_check.excluded_from_directories(
                argv, test_file, cwd=cwd
            )
            is False
        )
        # A glob that matches no prefix of the file hides nothing.
        assert (
            selection_check.excluded_from_directories(
                ("--ignore-glob=other/*"), test_file, cwd=cwd
            )
            is False
        )
        assert (
            selection_check.excluded_from_directories(
                ("--", "--ignore=tests"), test_file, cwd=cwd
            )
            is False
        )
        # The whole repository as an exclusion value keeps every file out of
        # the directory selectors, so the file is reported rather than
        # counted as selected.
        assert (
            selection_check.excluded_from_directories(
                ("--ignore", "."), test_file, cwd=cwd
            )
            is True
        )
    # A whole-file `::node` deselect is not an exclusion of the file itself.
    assert (
        selection_check.excluded_from_directories(
            ("--deselect", "tests/test_a.py::test_x"),
            "tests/test_a.py",
            cwd=cwd,
        )
        is False
    )
    assert (
        selection_check.excluded_from_directories(
            ("--deselect", "tests/test_a.py"), "tests/test_a.py", cwd=cwd
        )
        is True
    )


# --- (n) an argv option that keeps a file out of a selected directory ------

def _exclusion_repo() -> dict[str, str]:
    return {
        "src/mod.py": SOURCE,
        # Selected by the argv below and imports nothing.
        "extra/test_a.py": "def test_a():\n    assert True\n",
        "tests/integration/test_mod.py": _IMPORTS_TARGET,
    }


_EXCLUSION_ARGV = (
    "python",
    "-m",
    "pytest",
    "-q",
    "tests",
    "extra/test_a.py",
)


@pytest.mark.parametrize(
    "tokens",
    [
        ("--ignore=tests/integration",),
        ("--ignore", "tests/integration"),
        ("--ignore-glob=tests/integration/*",),
        ("--ignore-glob", "*/integration"),
        ("--deselect=tests/integration",),
        ("--deselect", "tests/integration/test_mod.py"),
    ],
    ids=[
        "ignore-inline",
        "ignore-two-tokens",
        "ignore-glob-inline",
        "ignore-glob-two-tokens",
        "deselect-directory",
        "deselect-file",
    ],
)
def test_a_a_selected_directory_does_not_select_a_file_an_option_keeps_out(
    git_repo: GitRepo, tokens
):
    head, lane = _whole_target_lane(
        git_repo, _exclusion_repo(), argv=(*_EXCLUSION_ARGV, *tokens)
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "tests/integration/test_mod.py -> src/mod.py" in diagnostics.getvalue()


@pytest.mark.parametrize(
    "tokens",
    [
        ("--deselect", "tests/integration/test_mod.py::test_x"),
        ("tests/integration/test_mod.py", "--ignore=tests/integration"),
    ],
    ids=["whole-file-needs-no-node", "named-file-stays-selected"],
)
def test_a_controls_that_really_select_the_file_never_warn(
    git_repo: GitRepo, tokens
):
    # A whole-file `::node` deselect says nothing about the rest of the file,
    # and a file the argv names itself stays selected whatever keeps it out
    # of a directory selector.
    head, lane = _whole_target_lane(
        git_repo, _exclusion_repo(), argv=(*_EXCLUSION_ARGV, *tokens)
    )
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()
    assert "tests/integration/test_mod.py -> src/mod.py" not in (
        diagnostics.getvalue()
    )


# --- (o) the import name the import system itself gives the target --------

def test_c_module_names_include_the_outermost_package_name():
    from pathlib import PurePosixPath

    assert selection_check.module_names(
        "src/pkg/sub/mod.py",
        project_prefix=PurePosixPath("."),
        source_roots=(PurePosixPath("src/pkg/sub"),),
        package_dirs=frozenset(
            {PurePosixPath("src/pkg"), PurePosixPath("src/pkg/sub")}
        ),
    ) == ("src.pkg.sub.mod", "sub.mod", "pkg.sub.mod")
    assert selection_check.module_names(
        "src/pkg/mod.py",
        project_prefix=PurePosixPath("."),
        source_roots=(PurePosixPath("."),),
        package_dirs=frozenset({PurePosixPath("src/pkg")}),
    ) == ("src.pkg.mod", "pkg.mod")
    # A file at the repository top has no parent directory to walk, so its
    # only name is the one the prefix and the source root already give it.
    assert selection_check.module_names(
        "mod.py",
        project_prefix=PurePosixPath("."),
        source_roots=(PurePosixPath("."),),
        package_dirs=frozenset(),
    ) == ("mod",)


# --- (p) test files are parsed the way Python reads a file -----------------
def test_d_a_utf8_bom_is_not_a_reason_to_skip_a_test_file(git_repo: GitRepo):
    head, lane = _whole_target_lane(
        git_repo, {"src/mod.py": SOURCE, "tests/test_selected.py": "\n"}
    )
    (git_repo.path / "tests" / "test_bom.py").write_bytes(
        b"\xef\xbb\xbfimport os\n"
    )
    head = git_repo.commit_all("add a BOM-prefixed test file")
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()
    assert "tests/test_bom.py" not in diagnostics.getvalue()


def test_d_a_utf8_bom_does_not_refuse_a_strict_lane(git_repo: GitRepo):
    head, lane = _whole_target_lane(
        git_repo,
        {"src/mod.py": SOURCE, "tests/test_selected.py": "\n"},
        strict=True,
    )
    (git_repo.path / "tests" / "test_bom.py").write_bytes(
        b"\xef\xbb\xbfimport os\n"
    )
    head = git_repo.commit_all("add a BOM-prefixed test file")
    diagnostics = _diagnostics()

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert verdict.claims[1].reason_code is ReasonCode.MUTANTS_SURVIVED
    assert "tests/test_bom.py" not in diagnostics.getvalue()


def test_d_a_utf8_bom_file_that_imports_the_target_is_still_reported(
    git_repo: GitRepo,
):
    head, lane = _whole_target_lane(
        git_repo, {"src/mod.py": SOURCE, "tests/test_selected.py": "\n"}
    )
    (git_repo.path / "tests" / "test_bom.py").write_bytes(
        b"\xef\xbb\xbfimport src.mod\n"
    )
    head = git_repo.commit_all("add a BOM-prefixed test file")
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "tests/test_bom.py -> src/mod.py" in diagnostics.getvalue()


def test_d_a_latin_1_coding_cookie_decodes_the_file(git_repo: GitRepo):
    head, lane = _whole_target_lane(
        git_repo, {"src/mod.py": SOURCE, "tests/test_selected.py": "\n"}
    )
    (git_repo.path / "tests" / "test_latin1.py").write_bytes(
        b"# -*- coding: latin-1 -*-\nimport os  # \xe9\n"
    )
    head = git_repo.commit_all("add a latin-1 test file")
    diagnostics = _diagnostics()

    _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    assert "test file(s)" not in diagnostics.getvalue()
    assert "tests/test_latin1.py" not in diagnostics.getvalue()


# --- (q) a parse failure never ends the run ---------------------------------
@pytest.mark.parametrize(
    "raising",
    [ValueError, RecursionError, MemoryError],
    ids=["value-error", "recursion-error", "memory-error"],
)
def test_e_a_parse_failure_is_reported_and_the_run_still_produces_a_verdict(
    git_repo: GitRepo, monkeypatch, raising
):
    head, lane = _whole_target_lane(git_repo, _files())
    diagnostics = _diagnostics()

    def cannot_parse(source):
        raise raising("the file could not be parsed")

    monkeypatch.setattr(selection_check, "imported_modules", cannot_parse)

    verdict = _run(git_repo, head, lane, _survivors, diagnostics=diagnostics)

    text = diagnostics.getvalue()
    assert (
        "tests/test_omitted.py -> unreadable test file (Python could not parse it)"
        in text
    )
    assert verdict.claims[1].reason_code is ReasonCode.MUTANTS_SURVIVED


# --- (r) the lane's project directory is below the repository top ----------
def _project_lane(
    repo: GitRepo, project: str, *, files: dict[str, str], strict=False
):
    for name, text in files.items():
        repo.write(f"{project}/{name}", text)
    head = repo.commit_all("seed the B525 subdirectory project fixture")
    judge = make_r2_judge(
        source_root_paths=(repo.path / project / "src",),
        base=head,
        mutation=_mutation(strict_test_selection=strict),
    )
    judge = replace(judge, mode="whole_target", targets=("src/mod.py",), base=None)
    return head, make_lane(rigor=("R0", "R2"), judge=judge, argv=_ARGV), (
        repo.path / project
    )


@pytest.mark.parametrize("project", ["proj", ".hidden/proj"])
def test_f_a_project_in_a_subdirectory_is_still_walked(
    git_repo: GitRepo, project
):
    head, lane, project_root = _project_lane(
        git_repo,
        project,
        files={
            "src/mod.py": SOURCE,
            "tests/test_selected.py": "\n",
            # Imports the target by the name its source root gives it.
            "tests/test_omitted.py": "import mod\n",
            # A dot-directory below the project directory is still skipped.
            ".venv/test_venv.py": "import mod\n",
        },
    )
    diagnostics = _diagnostics()

    verdict = _run(
        git_repo,
        head,
        lane,
        _survivors,
        diagnostics=diagnostics,
        project_root=project_root,
    )

    text = diagnostics.getvalue()
    assert f"{project}/tests/test_omitted.py -> {project}/src/mod.py" in text
    assert ".venv/test_venv.py" not in text
    assert verdict.claims[1].reason_code is ReasonCode.MUTANTS_SURVIVED


def test_m_a_recognised_pytest_argv_without_file_selectors_is_accepted(
    project: Project,
):
    # Decided behaviour: the key is accepted there and has nothing to check,
    # rather than being refused as ineffective.
    path = project.write(
        _lane_text(
            "strict_test_selection = true\n",
            argv='["python", "-m", "pytest", "tests", "-q"]',
        )
    )
    mutation = load_lane_file(path).lane("package").judge.mutation
    assert mutation.strict_test_selection is True
