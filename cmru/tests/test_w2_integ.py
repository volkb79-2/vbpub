"""W2-INTEG: cross-package seams of the Wave 2 CLI redesign.

Covers the section D environment renames (and the child-only reader), the single
``REFUSED`` exit-code name, the ``cmru[interactive]`` hint, and the estate-wide
guard that every project contract's ``cmru`` argv still parses against the
registry (a removed flag in one project's ``cmru.toml`` breaks that project's
release at runtime, not at review time).
"""
from __future__ import annotations

import ast
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from cmru import cli, cli_support, exit_codes, output, scaffold, transaction

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_DIR.parent

OLD_ENV_NAMES = (
    "CMRU_BIN", "CMRU_RUN_LOG", "CMRU_SHOW_RUN_DETAILS", "CMRU_LOG_APPEND",
    "CMRU_LOG_PREFIX_TIME_SHORT",
)
INTERNAL_ENV_NAMES = tuple(
    name.replace("CMRU_", "CMRU_INTERNAL_", 1) for name in OLD_ENV_NAMES
)


# Every name the code under test may write into ``os.environ``.  The session-wide
# ``_restore_process_environment`` fixture (conftest.py) restores the environment after
# each test, so this only has to start each test from "absent".
_WRITTEN_BY_THE_CODE_UNDER_TEST = ("PYTHONUNBUFFERED",)


def _clean_env(monkeypatch) -> None:
    for name in (
        *OLD_ENV_NAMES, *INTERNAL_ENV_NAMES, *_WRITTEN_BY_THE_CODE_UNDER_TEST,
        transaction.CHILD_ENV, "CMRU_RELEASE_NOTES_SOURCE",  # conftest declares it "none"
    ):
        monkeypatch.delenv(name, raising=False)


# --- D: internal environment names -------------------------------------------


def test_the_internal_names_are_exactly_the_renamed_old_names():
    assert transaction.INTERNAL_BIN_ENV == "CMRU_INTERNAL_BIN"
    assert output._TIME_ENV == "CMRU_INTERNAL_LOG_PREFIX_TIME_SHORT"
    assert INTERNAL_ENV_NAMES == (
        "CMRU_INTERNAL_BIN", "CMRU_INTERNAL_RUN_LOG", "CMRU_INTERNAL_SHOW_RUN_DETAILS",
        "CMRU_INTERNAL_LOG_APPEND", "CMRU_INTERNAL_LOG_PREFIX_TIME_SHORT",
    )


def test_writers_set_only_the_internal_names(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_RELEASE_LOG", str(tmp_path / "release.log"))
    monkeypatch.setattr(output, "configure", lambda _time_short: None)

    cli._apply_output_options(SimpleNamespace(show_run_details=True, log_append=True))
    cli._prepare_native_release_log(tmp_path, append=True)
    cli._prepare_native_release_log(tmp_path, append=False)
    output.enable_short_time_prefix()

    assert os.environ["CMRU_INTERNAL_SHOW_RUN_DETAILS"] == "1"
    assert os.environ["CMRU_INTERNAL_RUN_LOG"] == str((tmp_path / "release.log").resolve())
    assert os.environ["CMRU_INTERNAL_LOG_PREFIX_TIME_SHORT"] == "1"
    assert "CMRU_INTERNAL_LOG_APPEND" not in os.environ  # the last call was a fresh log
    for old in OLD_ENV_NAMES:
        assert old not in os.environ, f"{old} is still written"

    cli._prepare_native_release_log(tmp_path, append=True)
    assert os.environ["CMRU_INTERNAL_LOG_APPEND"] == "1"
    assert "CMRU_LOG_APPEND" not in os.environ


def test_the_launcher_variable_is_ignored_outside_a_transaction_child(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_INTERNAL_BIN", "/evil/cmru")
    # No CMRU_RELEASE_TRANSACTION_CHILD: the real predicate says "not a child".
    assert transaction.is_transaction_child(tmp_path) is False
    assert transaction.internal_launcher(tmp_path) is None


def test_the_launcher_variable_is_honoured_inside_a_verified_child(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_INTERNAL_BIN", "  /bound/cmru  ")
    monkeypatch.setattr(transaction, "is_transaction_child", lambda _root: True)
    assert transaction.internal_launcher(tmp_path) == "/bound/cmru"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_an_unset_or_blank_launcher_variable_is_none(monkeypatch, tmp_path, value):
    _clean_env(monkeypatch)
    if value is not None:
        monkeypatch.setenv("CMRU_INTERNAL_BIN", value)
    monkeypatch.setattr(
        transaction, "is_transaction_child",
        lambda _root: pytest.fail("a blank launcher must not even ask the predicate"),
    )
    assert transaction.internal_launcher(tmp_path) is None


def test_an_inconsistent_child_context_fails_closed(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_INTERNAL_BIN", "/evil/cmru")
    monkeypatch.setenv(transaction.CHILD_ENV, "1")  # child marker without its context
    with pytest.raises(RuntimeError, match="incomplete"):
        transaction.is_transaction_child(tmp_path)
    assert transaction.internal_launcher(tmp_path) is None


def _workspace(tmp_path):
    return SimpleNamespace(
        path=tmp_path, branch="cmru-release-test", base="a" * 40,
        workspace_id=None, repo_root=tmp_path,
    )


def _capture_run(monkeypatch, observed):
    monkeypatch.setattr(
        transaction.subprocess, "run",
        lambda argv, *, cwd, env: observed.update(argv=argv) or SimpleNamespace(returncode=0),
    )


def test_run_child_ignores_the_variable_and_the_old_name_outside_a_child(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_INTERNAL_BIN", "/evil/cmru")
    monkeypatch.setenv("CMRU_BIN", "/old/evil/cmru")
    monkeypatch.setattr(transaction.shutil, "which", lambda _name: "/found/cmru")
    observed: dict = {}
    _capture_run(monkeypatch, observed)

    assert transaction.run_child(_workspace(tmp_path), ["demo"]) == 0
    assert observed["argv"][0] == "/found/cmru"


def test_run_child_ignores_the_old_name_even_inside_a_child(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_BIN", "/old/evil/cmru")
    monkeypatch.setattr(transaction, "is_transaction_child", lambda _root: True)
    monkeypatch.setattr(transaction.shutil, "which", lambda _name: "/found/cmru")
    observed: dict = {}
    _capture_run(monkeypatch, observed)

    assert transaction.run_child(_workspace(tmp_path), ["demo"]) == 0
    assert observed["argv"][0] == "/found/cmru"


def test_the_family_dispatcher_ignores_the_variable_outside_a_child(monkeypatch, tmp_path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("CMRU_INTERNAL_BIN", "/evil/cmru")
    monkeypatch.setattr(shutil, "which", lambda _name: "/found/cmru")
    left, right = SimpleNamespace(name="left"), SimpleNamespace(name="right")
    monkeypatch.setattr(
        transaction, "project_git_family_groups",
        lambda *_args: {tmp_path / "left": [left], tmp_path / "right": [right]},
    )
    seen = []
    monkeypatch.setattr(
        cli.subprocess, "run",
        lambda argv, **_kwargs: seen.append(argv) or SimpleNamespace(returncode=0),
    )
    assert cli._dispatch_independent_git_families(
        "build", [], tmp_path / "cmru.toml", tmp_path, {"left": left, "right": right},
        ["left", "right"], original_target=None, forward_from=None,
    ) == 0
    assert {argv[0] for argv in seen} == {"/found/cmru"}


# --- E: one exit-code name ---------------------------------------------------


def test_refused_is_the_only_exit_code_name_for_four():
    assert exit_codes.REFUSED == 4
    assert not hasattr(exit_codes, "POLICY_REFUSED")
    names = {n: v for n, v in vars(exit_codes).items() if n.isupper()}
    assert sorted(names.values()) == [0, 1, 2, 3, 4, 5]
    assert exit_codes.RATE_LIMITED == 5  # `cmru versions` registry rate limit (KI-121)
    for source in (PROJECT_DIR / "src" / "cmru").glob("*.py"):
        assert "POLICY_REFUSED" not in source.read_text(encoding="utf-8"), source.name


# --- C5: the CMRU_INTERNAL_ namespace is reserved against project [env] ------------

_RESERVED_PROJECT_ENV_NAMES = (
    *INTERNAL_ENV_NAMES, "CMRU_INTERNAL_RELEASE_PREFLIGHT_FD", "CMRU_RELEASE_PREFLIGHT_SNAPSHOT",
    "CMRU_RELEASE_COMMIT", "CMRU_RELEASE_TAG", "CMRU_RELEASE_NOTES_SOURCE",
    "CMRU_RELEASE_GATE_COMMIT", "CMRU_RELEASE_GATE_VERSION",
    "CMRU_INTERNAL_X",  # the PREFIX is reserved, not a list
)


@pytest.mark.parametrize("name", _RESERVED_PROJECT_ENV_NAMES)
def test_project_env_cannot_declare_internal_names(name, capsys, monkeypatch):
    from cmru import config

    _clean_env(monkeypatch)  # an earlier file may have left a CMRU_INTERNAL_* name behind
    with pytest.raises(SystemExit) as refused:
        config._scalar_env({name: "/evil"}, "[env]", reject_credentials=True)
    assert refused.value.code == exit_codes.CONFIG_ERROR
    assert "reserved for CMRU-managed protected context" in capsys.readouterr().err
    with pytest.raises(RuntimeError, match="reserved for CMRU-managed protected context"):
        cli.apply_release_env(
            cli.GitHubConfig("owner", "repo", "", "org"), cli.ReleaseEnvConfig({name: "/evil"}, None),
        )
    assert name not in os.environ


def test_project_env_still_accepts_ordinary_cmru_names():
    from cmru import config

    assert config._scalar_env(
        {"CMRU_LOG_LEVEL": "x", "CMRU_INTERNALS": "y"}, "[env]", reject_credentials=True,
    ) == {"CMRU_LOG_LEVEL": "x", "CMRU_INTERNALS": "y"}


# --- D-A: the init wizard's optional dependency -------------------------------


def test_pyproject_declares_the_interactive_extra_from_the_released_cli_extended():
    declared = tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    assert declared["project"]["optional-dependencies"]["interactive"] == [
        "cli-extended[interactive]>=0.8.0",
    ]
    assert cli_support.INTERACTIVE_EXTRA == "cmru[interactive]"


@pytest.mark.parametrize("entry", ["root", "module"])
def test_a_missing_prompt_driver_hint_names_the_cmru_extra(monkeypatch, tmp_path, capsys, entry):
    import cli_extended.prompts as prompts

    monkeypatch.setattr(prompts, "_is_tty", lambda _stream: True)
    monkeypatch.setitem(sys.modules, "questionary", None)  # import raises ImportError
    argv = ["--root", str(tmp_path), "--layout", "single"]

    result = cli.main(["init", *argv]) if entry == "root" else scaffold.init_main(argv)

    captured = capsys.readouterr()
    assert result == 2
    assert "pip install 'cmru[interactive]'" in captured.err + captured.out
    assert "cli-extended[interactive]" not in captured.err + captured.out
    assert not list(tmp_path.iterdir())  # nothing written


# --- A6: every estate contract's cmru argv parses against the registry --------

# ``.run-gate`` holds the leftovers of earlier gate runs (whole pytest tmp trees, copied
# worktrees); none of it is estate content.
_SKIP_PARTS = {".worktrees", ".git", "node_modules", "artifacts", ".venv", "__pycache__", ".run-gate"}


def _git_tracked_paths(root: Path) -> list[str] | None:
    """Every path git tracks below ``root``, or None when ``root`` is not a work-tree root.

    The estate is the COMMITTED tree. Walking the disk instead reads whatever a shared
    checkout also holds: nested ``.worktrees/*`` copies, ``.run-gate`` leftovers and
    untracked scratch trees (minutes of AST parsing and unparseable fixture TOML in the
    shared main checkout, the exact failure that made this suite look hung).
    """
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=root,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if Path(top).resolve() != root.resolve():
            return None  # a fixture tree inside some other repository: git knows nothing of it
        listing = subprocess.run(
            ["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [name for name in listing.decode("utf-8", "surrogateescape").split("\0") if name]


def _estate_files(suffix: str, root: Path = REPO_ROOT) -> list[Path]:
    """Every regular ``*<suffix>`` file of the estate under ``root``, sorted.

    Tracked files when ``root`` is a git work tree; otherwise (the sparse mutation fixture,
    a plain copy) a walk that PRUNES ``_SKIP_PARTS`` instead of listing them and filtering
    afterwards, so nested trees are never descended into.
    """
    tracked = _git_tracked_paths(root)
    if tracked is not None:
        candidates = [root / name for name in tracked if name.endswith(suffix)]
    else:
        candidates = []
        for directory, names, files in os.walk(root):
            names[:] = [name for name in names if name not in _SKIP_PARTS]
            candidates += [Path(directory) / name for name in files if name.endswith(suffix)]
    # is_file(): a tracked symlink dangles in the canary's sparse snapshot.
    return sorted(
        path for path in candidates
        if path.is_file() and not _SKIP_PARTS & set(path.relative_to(root).parts)
    )


_REMOVED_SPELLINGS = re.compile(
    r"\bcmru\s+run-step\b|\brun-step\b"
    r"|--forward-cgroup-parent-var|--forward-cgroup-parent-gates-var"
    r"|--discard-build-worktree|--discard-(?:logs|artifacts|evidence)-on-release"
    r"|\bcmru\s+run\s+--(?:run-tests|build|push|validate)\b"
)


def _estate_contracts() -> list[Path]:
    found = []
    for path in _estate_files(".toml"):
        relative = path.relative_to(REPO_ROOT)
        if path.name.startswith(("cmru", "run-gate", "assay")) or "templates" in relative.parts:
            found.append(path)
    return found


def _load(path: Path) -> dict:
    """Parse a contract; ``cmru init`` templates get their ``@@FIELD@@`` filled in."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\[@@\w+@@\]", "[]", text)
    text = re.sub(r"^@@\w+@@$", "", text, flags=re.MULTILINE)
    return tomllib.loads(re.sub(r"@@\w+@@", "x", text))


def _walk(node):
    """Yield every string and every list of strings inside a parsed TOML value."""
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        if node and all(isinstance(item, str) for item in node):
            yield node
        for item in node:
            yield from _walk(item)
    elif isinstance(node, str):
        yield node


def _cmru_argvs(parsed) -> list[list[str]]:
    argvs = []
    for item in _walk(parsed):
        if isinstance(item, str):  # a shell string, possibly a ``bash -c`` payload
            argvs += _cmru_from_text(item)
            continue
        if Path(item[0]).name == "cmru" and len(item) > 1:  # not a bare ``depends_on = ["cmru"]``
            argvs.append(item)
        elif len(item) >= 4 and Path(item[0]).name in {"python", "python3"} and item[1:3] == ["-m", "cmru.handlers"]:
            argvs.append(["cmru", "handler", *item[3:]])
    return argvs


_SHELL_SPLIT = re.compile(r"&&|\|\||;|\||\n")
_LAUNCH_PREFIXES = {"exec", "sudo", "command", "nice", "time", "env"}


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text, comments=True)  # a trailing unquoted `# note` is not argv
    except ValueError:  # an unbalanced quote across a segment split: fall back to words
        return text.split()


def _cmru_from_text(text: str) -> list[list[str]]:
    """Every ``cmru ...`` invocation inside a shell-ish string.

    Tokenises with ``shlex``, descends into ``bash -c`` / ``sh -c`` payloads, and
    splits each text on ``&&``, ``||``, ``;``, ``|`` and newlines.  A segment counts
    only when ``cmru`` is its command word (after ``VAR=x`` assignments and wrappers
    like ``exec``), so prose that merely mentions cmru is not a call.
    """
    found: list[list[str]] = []
    whole = _tokens(text)
    for index, token in enumerate(whole):
        if Path(token).name in {"bash", "sh"} and "-c" in whole[index + 1:]:
            payload = whole.index("-c", index + 1) + 1
            if payload < len(whole):
                found += _cmru_from_text(whole[payload])
    for segment in _SHELL_SPLIT.split(text):
        tokens = _tokens(segment)
        while tokens and (re.fullmatch(r"\w+=.*", tokens[0]) or tokens[0] in _LAUNCH_PREFIXES):
            tokens = tokens[1:]
        if len(tokens) > 1 and Path(tokens[0]).name == "cmru":
            found.append(["cmru", *tokens[1:]])
    unique: dict[tuple[str, ...], list[str]] = {}
    for argv in found:  # a payload is seen both via its ``bash -c`` and via the raw split
        unique.setdefault(tuple(token.strip("'\"") for token in argv), argv)
    return list(unique.values())


def _estate_shell_scripts() -> list[Path]:
    return _estate_files(".sh")


def _shell_text(path: Path) -> str:
    """The script without comment lines and with ``\\`` continuations joined."""
    lines = [
        line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not line.lstrip().startswith("#")
    ]
    joined = re.sub(r"\\\n", " ", "\n".join(lines))
    return _expand_static_bash_arrays(joined)


def _expand_static_bash_arrays(text: str) -> str:
    """Inline ``NAME=(...)`` / ``NAME+=(...)`` literals where ``"${NAME[@]}"`` is used.

    A script that builds a command's options in an array (``build-image.sh``'s
    ``tester_gate_args``) would otherwise hide them from the registry check. Every
    assignment is included, so an optional ``+=`` item is validated too (a superset
    of any single run's argv).
    """
    arrays: dict[str, list[str]] = {}
    for match in re.finditer(r"(?m)^\s*(\w+)\+?=\(([^()]*)\)", text):
        arrays.setdefault(match.group(1), []).append(match.group(2).strip())

    def expand(match: re.Match) -> str:
        return " ".join(arrays.get(match.group(1), [match.group(0)]))

    return re.sub(r'"?\$\{(\w+)\[@\]\}"?', expand, text)


def _registry_problem(argv: list[str], built) -> str | None:
    """Return why ``argv`` is not a valid cmru invocation, or None."""
    rest = [item for item in argv[1:]]
    while rest and rest[0].startswith("-"):
        rest = rest[1:]  # a global flag before the verb
    if not rest:
        return "no verb"
    verb, arguments = rest[0], rest[1:]
    if verb in ("help", "version"):
        return None  # cli-extended built-ins (SPEC: `help [VERB]`, `version`), not registry verbs
    parser = (
        built.delegates[verb].parser if verb in built.delegates
        else built.command_parsers.get(verb)
    )
    if parser is None:
        return f"unknown verb {verb!r}"
    try:
        parser.parse_args(arguments)
    except Exception as exc:  # argparse/UsageError: the registry refuses this argv
        detail = str(exc)
        option = _shell_expanded_typed_option(parser, arguments)
        if option is not None and f"argument {option}:" in detail:
            return (
                f"{detail}; shell-expanded value for typed option {option} cannot be checked by "
                "the static argv scan; pass it through the option's documented environment "
                "variable instead"
            )
        return detail
    return None


def _shell_expanded_typed_option(parser, arguments: list[str]) -> str | None:
    """Find a shell-expanded value supplied to an option with a registered type."""
    actions = getattr(parser, "_option_string_actions", {})
    for index, token in enumerate(arguments):
        option, equals, inline_value = token.partition("=")
        action = actions.get(option)
        if action is None or action.type is None:
            continue
        if equals:
            value = inline_value
        elif action.nargs == 0 or index + 1 >= len(arguments):
            continue
        else:
            value = arguments[index + 1]
        if "$" in value:
            return option
    return None


@pytest.fixture(scope="module")
def registry():
    return cli._build_cli()


def test_the_validator_rejects_each_removed_spelling(registry):
    handler = ["cmru", "handler", "oci-image-build", "--cwd", ".", "--bake-file", "f"]
    assert _registry_problem([*handler, "--bake-target", "t"], registry) is None
    assert _registry_problem([*handler, "--target", "t"], registry) is not None
    assert _registry_problem(["cmru", "run-step", "--step", "x"], registry) is not None
    assert _registry_problem(
        ["cmru", "tester-gate", "--cwd", ".", "--forward-cgroup-parent-var", "X", "--", "true"],
        registry,
    ) is not None
    assert _registry_problem(
        ["cmru", "tester-gate", "--cwd", ".", "--forward-gates-slice", "X", "--", "true"],
        registry,
    ) is None
    assert _registry_problem(["cmru", "cleanup", "--discard-build-worktree", "/p"], registry)
    assert _registry_problem(["cmru", "run", "--run-tests"], registry) is not None


def test_shell_expanded_value_for_typed_option_names_the_environment_fallback(registry):
    problem = _registry_problem(
        [
            "cmru", "tester-gate", "--cwd", "run-gate-project", "--cpus",
            "${tester_gate_values[3]}", "--", "true",
        ],
        registry,
    )

    assert problem is not None
    assert "shell-expanded value for typed option --cpus" in problem
    assert "documented environment variable" in problem

    literal_problem = _registry_problem(
        ["cmru", "tester-gate", "--cwd", "run-gate-project", "--cpus", "many", "--", "true"],
        registry,
    )
    assert literal_problem is not None and "CPU limit" in literal_problem
    assert "shell-expanded value" not in literal_problem


def test_the_text_scanner_finds_string_and_bash_c_invocations(registry):
    def problems(text):
        return [_registry_problem(argv, registry) for argv in _cmru_from_text(text)]

    assert problems("cmru publish ciu") and problems("cmru publish ciu")[0]  # needs a source
    assert problems("cmru publish ciu --from-checkout") == [None]
    assert problems("cd /x && exec cmru release ciu --set-version 1.0.0 | tee log") == [None]
    assert problems("FOO=1 cmru cleanup; cmru status") != [None]  # bare cleanup is refused
    assert len(problems("bash -c 'cd x && cmru publish ciu'")) == 1  # the payload, once
    assert problems("sh -c \"cmru run --run-tests\"")[0]
    assert problems("python -m cmru.handlers wheel-build") == []  # not the cmru command word
    assert problems("run the cmru release step, then cmru is done") == []  # prose is not a call
    assert problems("echo 'unbalanced") == []
    assert _cmru_from_text("cmru publish ciu --from-checkout   # not --project") == [
        ["cmru", "publish", "ciu", "--from-checkout"],
    ]
    assert _cmru_from_text("cmru run --step 'a # b'") == [["cmru", "run", "--step", "a # b"]]


def test_the_shell_script_reader_drops_comments_and_joins_continuations(tmp_path):
    script = tmp_path / "release.sh"
    script.write_text(
        "#!/bin/sh\n# cmru publish ciu\ncmru build ciu \\\n  --config x\ncmru publish ciu\n",
        encoding="utf-8",
    )
    assert _cmru_from_text(_shell_text(script)) == [
        ["cmru", "build", "ciu", "--config", "x"], ["cmru", "publish", "ciu"],
    ]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _touch_tree(root: Path, *relative: str) -> None:
    for name in relative:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n", encoding="utf-8")


def test_the_estate_scan_of_a_git_tree_is_the_tracked_files_only(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text(".run-gate/\n.worktrees/\n", encoding="utf-8")
    _touch_tree(
        tmp_path,
        "a/tracked.sh", "tracked.sh",
        ".run-gate/pytest/b.sh", ".worktrees/w/c.sh",  # ignored copies of whole trees
        "scratch/untracked.sh",                        # untracked scratch
        "a/tracked.toml",
    )
    _git(tmp_path, "add", "a/tracked.sh", "tracked.sh", "a/tracked.toml")
    (tmp_path / "dangling.sh").symlink_to(tmp_path / "missing-target")
    _git(tmp_path, "add", "dangling.sh")
    assert [p.relative_to(tmp_path).as_posix() for p in _estate_files(".sh", tmp_path)] == [
        "a/tracked.sh", "tracked.sh",
    ]
    assert [p.name for p in _estate_files(".toml", tmp_path)] == ["tracked.toml"]
    assert _git_tracked_paths(tmp_path) == [
        "a/tracked.sh", "a/tracked.toml", "dangling.sh", "tracked.sh",
    ]


def test_a_tracked_file_under_a_skipped_directory_name_is_still_not_estate(tmp_path):
    _git(tmp_path, "init", "-q")
    _touch_tree(tmp_path, "node_modules/p/x.sh", "keep.sh")
    _git(tmp_path, "add", "-f", "node_modules/p/x.sh", "keep.sh")
    assert [p.name for p in _estate_files(".sh", tmp_path)] == ["keep.sh"]


def test_the_estate_scan_without_git_prunes_instead_of_descending(tmp_path, monkeypatch):
    _touch_tree(
        tmp_path, "keep/a.sh", "b.sh", ".run-gate/deep/x/y.sh", ".worktrees/w/z.sh",
        "node_modules/m/q.sh", "keep/node_modules/r.sh",
    )
    visited: list[str] = []
    real_walk = os.walk

    def spying_walk(top, *args, **kwargs):
        for directory, names, files in real_walk(top, *args, **kwargs):
            visited.append(Path(directory).relative_to(top).as_posix())
            yield directory, names, files

    monkeypatch.setattr(os, "walk", spying_walk)
    assert _git_tracked_paths(tmp_path) is None  # no repository here
    assert [p.relative_to(tmp_path).as_posix() for p in _estate_files(".sh", tmp_path)] == [
        "b.sh", "keep/a.sh",
    ]
    # Pruned, never entered: a filter applied after the walk would still have paid for these.
    assert not [name for name in visited if name.split("/")[0] in {".run-gate", ".worktrees", "node_modules"}]
    assert "keep/node_modules" not in visited


def test_a_fixture_tree_inside_another_repository_is_walked_not_listed(tmp_path):
    outer = tmp_path / "outer"
    outer.mkdir()
    _git(outer, "init", "-q")
    inner = outer / "inner"
    _touch_tree(inner, "f.sh")  # untracked by the OUTER repository
    assert _git_tracked_paths(inner) is None
    assert [p.name for p in _estate_files(".sh", inner)] == ["f.sh"]


def test_an_unusable_git_degrades_to_the_walk(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q")
    _touch_tree(tmp_path, "u.sh")
    monkeypatch.setenv("PATH", str(tmp_path / "no-git-here"))
    assert _git_tracked_paths(tmp_path) is None  # OSError: git itself is missing
    assert [p.name for p in _estate_files(".sh", tmp_path)] == ["u.sh"]


def test_the_estate_scan_skips_gate_leftovers_in_the_real_checkout():
    assert ".run-gate" in _SKIP_PARTS
    for path in (*_estate_contracts(), *_estate_shell_scripts(), *_estate_python_outside_cmru()):
        assert not _SKIP_PARTS & set(path.relative_to(REPO_ROOT).parts)


def _on_disk_project_contracts() -> set[str]:
    """Independent of ``_SKIP_PARTS``: every project contract the checkout really has."""
    skipped = {".worktrees", ".git"}
    return {
        path.relative_to(REPO_ROOT).as_posix()
        for pattern in ("*/cmru.toml", "*/*/cmru.toml")
        for path in REPO_ROOT.glob(pattern)
        if not skipped & set(path.relative_to(REPO_ROOT).parts)
    }


def test_the_estate_scan_actually_finds_the_project_contracts():
    contracts = _estate_contracts()
    names = {path.relative_to(REPO_ROOT).as_posix() for path in contracts}
    # The mutation fixture is sparse (no sibling projects), so only
    # cmru's own contract and its `init` templates are guaranteed to exist ...
    assert {"cmru/cmru.toml", "cmru/src/cmru/templates/project-wheel.toml"} <= names
    argvs = [argv for path in contracts for argv in _cmru_argvs(_load(path))]
    assert len(argvs) >= 4
    assert any(argv[1:2] == ["handler"] for argv in argvs)
    assert any(argv[1:2] == ["tester-gate"] for argv in argvs)  # the template carries one
    # ... but wherever a sibling project exists, the guard REQUIRES its contract.
    on_disk = _on_disk_project_contracts()
    assert on_disk <= names, f"estate guard skips real project contracts: {sorted(on_disk - names)}"
    siblings = [
        sibling for sibling in ("ciu", "nyxloom", "assay", "topos", "pwmcp", "tls-edge", "run-gate-project")
        if (REPO_ROOT / sibling / "cmru.toml").is_file()  # the sparse canary has a bare run-gate-project/
    ]
    for sibling in siblings:
        assert f"{sibling}/cmru.toml" in names, f"{sibling}/ exists but its cmru.toml is not scanned"
    # A full checkout (ciu present; the canary snapshot holds only some siblings,
    # e.g. nyxloom and topos): a minimum count of distinct project contracts.
    if (REPO_ROOT / "ciu" / "cmru.toml").is_file():
        assert len(on_disk) >= 8, sorted(on_disk)


def test_the_estate_scan_covers_the_shell_scripts_that_call_cmru():
    scripts = {path.relative_to(REPO_ROOT).as_posix() for path in _estate_shell_scripts()}
    callers = {
        "tls-edge/tools/release.sh", "game_stuff/empyrion/run-full-workflow.sh",
    }
    for caller in callers:
        if (REPO_ROOT / caller).is_file():
            assert caller in scripts, f"{caller} is not scanned"
            assert _cmru_from_text(_shell_text(REPO_ROOT / caller)), f"{caller} has no cmru call"


def test_every_estate_cmru_argv_parses_against_the_registry(registry):
    problems = []
    for path in _estate_contracts():
        for argv in _cmru_argvs(_load(path)):
            problem = _registry_problem(argv, registry)
            if problem:
                problems.append(f"{path.relative_to(REPO_ROOT)}: {' '.join(argv)[:120]} -> {problem}")
    for path in _estate_shell_scripts():
        for argv in _cmru_from_text(_shell_text(path)):
            problem = _registry_problem(argv, registry)
            if problem:
                problems.append(f"{path.relative_to(REPO_ROOT)}: {' '.join(argv)[:120]} -> {problem}")
    assert not problems, "\n".join(problems)


def test_no_estate_contract_uses_a_removed_cmru_spelling():
    hits = []
    for path in _estate_contracts():
        for item in _walk(_load(path)):
            text = " ".join(item) if isinstance(item, list) else item
            if _REMOVED_SPELLINGS.search(text):
                hits.append(f"{path.relative_to(REPO_ROOT)}: {text[:120]}")
    for path in _estate_shell_scripts():
        for line in _shell_text(path).splitlines():
            if _REMOVED_SPELLINGS.search(line):
                hits.append(f"{path.relative_to(REPO_ROOT)}: {line.strip()[:120]}")
    assert not hits, "\n".join(hits)


# --- B1: estate Python callers import only what cmru still exports ---------------


def _module_file(dotted: str) -> Path | None:
    base = PROJECT_DIR / "src" / Path(*dotted.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _exports(module_file: Path) -> set[str]:
    """Top-level names a module binds (defs, classes, assignments, imports) plus submodules."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(module_file.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
    if module_file.name == "__init__.py":
        names.update(p.stem for p in module_file.parent.glob("*.py"))
    return names


def _estate_cmru_import_problems(files) -> list[str]:
    problems = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, ValueError, OSError):
            continue
        where = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] == "cmru" and alias.name != "cmru" \
                            and _module_file(alias.name) is None:
                        problems.append(f"{where}:{node.lineno}: import {alias.name}: no such module")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module \
                    and node.module.split(".")[0] == "cmru":
                target = _module_file(node.module)
                if target is None:
                    problems.append(f"{where}:{node.lineno}: from {node.module}: no such module")
                    continue
                exported = _exports(target)
                for alias in node.names:
                    if alias.name != "*" and alias.name not in exported:
                        problems.append(
                            f"{where}:{node.lineno}: from {node.module} import {alias.name}: not exported",
                        )
    return problems


def _estate_python_outside_cmru() -> list[Path]:
    return sorted(
        # _estate_files drops a tracked symlink that dangles in the canary's sparse snapshot
        # (libraries/worktree/run-gate.py -> ../../run-gate-project/run-gate.py).
        path for path in _estate_files(".py")
        if path.relative_to(REPO_ROOT).parts[0] != "cmru"
    )


def test_the_import_guard_flags_a_missing_name_or_module(tmp_path):
    consumer = tmp_path / "consumer.py"
    consumer.write_text(
        "from cmru.runner import run_step_gone\nfrom cmru.nosuch import x\nimport cmru.nosuch2\n"
        "from cmru.runner import execute_step\nfrom cmru import exit_codes\nimport cmru.ghcr\n",
        encoding="utf-8",
    )
    problems = _estate_cmru_import_problems([consumer])
    assert [p.split(": ", 1)[1] for p in problems] == [
        "from cmru.runner import run_step_gone: not exported",
        "from cmru.nosuch: no such module",
        "import cmru.nosuch2: no such module",
    ]


def test_estate_python_callers_import_only_what_cmru_exports():
    files = _estate_python_outside_cmru()
    problems = _estate_cmru_import_problems(files)
    assert not problems, "\n".join(problems)
    mdt = REPO_ROOT / "mdt-cockpit" / "build-push.py"
    if mdt.is_file():  # the consumer that the removed run_step broke
        assert mdt in files
        if not (REPO_ROOT / ".git").exists():
            pytest.skip("KI-244: needs a real git checkout; the mutation fixture carries no .git")
        # Assay snapshots may resolve a sibling project path from a shared
        # COW tree. The API contract is about the commit being judged, so read
        # this tracked consumer from that commit rather than the overlay file.
        mdt_source = subprocess.run(
            ["git", "show", "HEAD:mdt-cockpit/build-push.py"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        mdt_tree = ast.parse(mdt_source)
        assert any(
            isinstance(node, ast.ImportFrom)
            and node.module == "cmru.runner"
            and any(alias.name == "run_step" for alias in node.names)
            for node in ast.walk(mdt_tree)
        )


# The process-environment leak check moved to tests/test_zz_environment_probe.py (W3-PREP).
