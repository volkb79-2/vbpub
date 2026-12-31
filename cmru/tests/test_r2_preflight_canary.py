"""KI-244 canary: a real-root test that needs Git must guard on ``.git`` or skip.

The mutation campaign copies its fixture with ``git ls-files``, so the copied
tree has no ``.git``; a real checkout does. A test function that resolves the
repository root (``Path(__file__).resolve().parents[2]`` or a name the
repo-root scan resolves to the root, such as ``REPO_ROOT``) and then calls Git
against that root fails only under the campaign control. This module scans
every ``cmru/tests/test_*.py`` and ``cmru/tools/test_*.py`` function and
requires each such function to carry a runtime ``.git`` guard or a skip marker.

The path-resolution spelling comes from ``tests/_repo_root_scan.py`` (KI-88).
Git calls on a temporary repository or a non-Git subprocess are not flagged.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests import _repo_root_scan as repo_root_scan

GIT_HELPER_CALLS = {"copy_project_fixture", "tracked_paths"}
SUBPROCESS_CALLS = {"run", "check_output", "check_call", "Popen", "call"}
GUARD_EXITS = ("pytest.skip", "pytest.fail", "raise ", "return")


@dataclass(frozen=True)
class RootGitUse:
    module: str
    function: str
    line: int
    call: str
    guarded: bool


def _resolve(expr: ast.AST, aliases: dict[str, tuple[str, ...]], file_parts: tuple[str, ...]):
    return repo_root_scan._Resolver(file_parts).resolve(expr, aliases)


def _owned_statements(statements):
    """Yield statements in source order without descending into nested defs/classes."""
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield statement
        for _field, value in ast.iter_fields(statement):
            if isinstance(value, list) and value and all(isinstance(item, ast.stmt) for item in value):
                yield from _owned_statements(value)
        if isinstance(statement, ast.Try):
            for handler in statement.handlers:
                yield from _owned_statements(handler.body)


def _collect_aliases(statements, aliases, file_parts):
    """Bind each local/module path name to its symbolic repository-relative parts."""
    for statement in _owned_statements(statements):
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or statement.value is None:
            continue
        parts = _resolve(statement.value, aliases, file_parts)
        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            if parts is None:
                aliases.pop(target.id, None)
            else:
                aliases[target.id] = parts


def _module_aliases(tree: ast.Module, file_parts):
    aliases: dict[str, tuple[str, ...]] = {}
    _collect_aliases(tree.body, aliases, file_parts)
    skipif_names = set()
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and _has_skipif(statement.value):
            skipif_names.update(
                target.id for target in statement.targets if isinstance(target, ast.Name)
            )
    return aliases, skipif_names


def _has_skipif(node: ast.AST) -> bool:
    return any(
        (isinstance(sub, ast.Attribute) and sub.attr == "skipif")
        or (isinstance(sub, ast.Name) and sub.id == "skipif")
        for sub in ast.walk(node)
    )


def _function_aliases(function, module_aliases, file_parts):
    aliases = dict(module_aliases)
    for argument in (
        *function.args.posonlyargs,
        *function.args.args,
        *function.args.kwonlyargs,
    ):
        aliases.pop(argument.arg, None)
    if function.args.vararg is not None:
        aliases.pop(function.args.vararg.arg, None)
    if function.args.kwarg is not None:
        aliases.pop(function.args.kwarg.arg, None)
    _collect_aliases(function.body, aliases, file_parts)
    return aliases


def _uses_real_root(node: ast.AST, aliases, file_parts, root_names) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in root_names:
            return True
        if _resolve(sub, aliases, file_parts) == ():
            return True
    return False


def _git_list_names(statements, aliases, file_parts):
    names = set()
    for statement in _owned_statements(statements):
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or statement.value is None:
            continue
        value = statement.value
        if not isinstance(value, (ast.List, ast.Tuple)):
            continue
        if any(_is_git_command(elt, set()) for elt in value.elts):
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            names.update(target.id for target in targets if isinstance(target, ast.Name))
    return names


def _is_git_command(node: ast.AST, git_lists: set[str]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        words = node.value.strip().split()
        return bool(words) and words[0] == "git"
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_is_git_command(elt, git_lists) for elt in node.elts)
    if isinstance(node, ast.Starred):
        return _is_git_command(node.value, git_lists)
    if isinstance(node, ast.Name):
        return node.id in git_lists
    if isinstance(node, ast.JoinedStr):
        static = "".join(
            value.value for value in node.values
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
        )
        return static.strip().startswith(("git ", "git\t", "git\n"))
    return False


def _call_name(call: ast.Call) -> str:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _git_guard_test(node: ast.AST, aliases, file_parts) -> bool:
    """True when a condition tests whether the repository root's ``.git`` exists."""
    has_git = False
    has_existence = False
    for sub in ast.walk(node):
        parts = _resolve(sub, aliases, file_parts)
        if parts and parts[-1] == ".git":
            has_git = True
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
            if sub.func.attr in {"exists", "is_dir", "is_file"}:
                has_existence = True
        if isinstance(sub, ast.Name) and sub.id == "exists":
            has_existence = True
    return has_git and has_existence


def _is_guarded(
    call: ast.Call,
    function,
    parents,
    *,
    module_marker: bool,
    skipif_names: set[str],
    aliases,
    file_parts,
) -> bool:
    if module_marker:
        return True
    for decorator in function.decorator_list:
        if _has_skipif(decorator):
            return True
        if isinstance(decorator, ast.Name) and decorator.id in skipif_names:
            return True
    node: ast.AST = call
    while node in parents and parents[node] is not function:
        parent = parents[node]
        if isinstance(parent, (ast.If, ast.IfExp)) and _git_guard_test(parent.test, aliases, file_parts):
            return True
        node = parent
    for statement in _owned_statements(function.body):
        if not isinstance(statement, ast.If):
            continue
        if statement.lineno >= call.lineno:
            continue
        if not _git_guard_test(statement.test, aliases, file_parts):
            continue
        body = ast.unparse(statement)
        if any(exit_text in body for exit_text in GUARD_EXITS):
            return True
    return False


def _scan_source(module: str, source: str) -> list[RootGitUse]:
    tree = ast.parse(source)
    file_parts = tuple(Path(module).parts)
    module_aliases, skipif_names = _module_aliases(tree, file_parts)
    module_marker = repo_root_scan.module_has_skip_marker(source)
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    uses: list[RootGitUse] = []
    for function in (
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ):
        aliases = _function_aliases(function, module_aliases, file_parts)
        root_names = {name for name, parts in aliases.items() if parts == ()}
        git_lists = _git_list_names(function.body, aliases, file_parts) | _git_list_names(
            tree.body, aliases, file_parts,
        )
        real_calls: list[tuple[ast.Call, str]] = []
        for call in ast.walk(function):
            if not isinstance(call, ast.Call):
                continue
            # Do not attribute a nested function's call to its parent.
            owner = parents.get(call)
            if owner is not None and owner is not function:
                nested = False
                walker = owner
                while walker in parents:
                    if walker is function:
                        break
                    if isinstance(walker, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        nested = True
                        break
                    walker = parents[walker]
                if nested:
                    continue
            name = _call_name(call)
            is_git = False
            if name in SUBPROCESS_CALLS:
                command = call.args[0] if call.args else None
                is_git = command is not None and _is_git_command(command, git_lists)
            elif name in GIT_HELPER_CALLS:
                is_git = True
            if not is_git:
                continue
            if not _uses_real_root(call, aliases, file_parts, root_names):
                continue
            guarded = _is_guarded(
                call, function, parents,
                module_marker=module_marker,
                skipif_names=skipif_names,
                aliases=aliases,
                file_parts=file_parts,
            )
            real_calls.append((call, guarded))
        if not real_calls:
            continue
        unguarded = [item for item in real_calls if not item[1]]
        chosen = unguarded[0] if unguarded else real_calls[0]
        uses.append(RootGitUse(
            module=module,
            function=function.name,
            line=chosen[0].lineno,
            call=" ".join(ast.unparse(chosen[0]).split())[:180],
            guarded=not unguarded,
        ))
    return uses


def scan_sources(sources: dict[str, str]) -> list[RootGitUse]:
    uses: list[RootGitUse] = []
    for module, source in sorted(sources.items()):
        uses.extend(_scan_source(module, source))
    return uses


def scan_repository(repo_root: Path) -> list[RootGitUse]:
    sources = {}
    for folder in ("tests", "tools"):
        for path in sorted((repo_root / "cmru" / folder).glob("test_*.py")):
            sources[f"cmru/{folder}/{path.name}"] = path.read_text(encoding="utf-8")
    return scan_sources(sources)


def unprotected(uses: list[RootGitUse]) -> list[RootGitUse]:
    return [use for use in uses if not use.guarded]


def test_every_real_root_git_test_is_guarded_or_skipped():
    repo_root = Path(__file__).resolve().parents[2]
    uses = scan_repository(repo_root)
    bad = unprotected(uses)
    assert not bad, (
        "real-root Git tests must carry a runtime `.git` guard or a skip marker "
        "(the mutation fixture has no .git): "
        + "; ".join(f"{use.module}::{use.function}:{use.line} {use.call}" for use in bad)
    )
    # Non-vacuity: the scan must see today's real-root Git tests, not an empty set.
    modules = {use.module for use in uses}
    assert len(uses) >= 4, uses
    assert {"cmru/tests/test_project_fixture.py", "cmru/tests/test_w2_integ.py"} <= modules


def _synthetic(body: str) -> str:
    return (
        "from pathlib import Path\n"
        "import subprocess\n"
        "import pytest\n"
        + body
    )


def test_unguarded_parents_two_git_test_is_flagged():
    source = _synthetic(
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
    )
    uses = _scan_source("cmru/tests/test_synth.py", source)
    assert [(use.function, use.guarded) for use in uses] == [("test_it", False)]


@pytest.mark.parametrize("guard", [
    '    if not (repo_root / ".git").exists():\n        pytest.skip("no .git")\n',
    '    if not (repo_root / ".git").is_dir():\n        pytest.skip("no .git")\n',
])
def test_runtime_git_guard_makes_a_parents_two_git_test_pass(guard):
    source = _synthetic(
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        + guard
        + '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
    )
    uses = _scan_source("cmru/tests/test_synth.py", source)
    assert [(use.function, use.guarded) for use in uses] == [("test_it", True)]


@pytest.mark.parametrize("source, guard", [
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        '@pytest.mark.skipif(not (REPO_ROOT / ".git").exists(), reason="no .git")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        True,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        'pytestmark = pytest.mark.skipif(not (REPO_ROOT / ".git").exists(), reason="no .git")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        True,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def test_it():\n"
        '    if (REPO_ROOT / ".git").exists():\n'
        '        subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        True,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def test_it():\n"
        '    if not (REPO_ROOT / ".git").exists():\n'
        '        pytest.skip("no .git")\n'
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        True,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
])
def test_module_root_git_guard_classification(source, guard):
    uses = _scan_source("cmru/tests/test_synth.py", _synthetic(source))
    assert [(use.function, use.guarded) for use in uses] == [("test_it", guard)]


@pytest.mark.parametrize("body, flagged", [
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        "    copy_project_fixture(repo_root=repo_root, project_root=repo_root / 'cmru', workspace=Path('.'))\n",
        True,
    ),
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        "    tracked_paths(repo_root, [])\n",
        True,
    ),
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    subprocess.run(["ls"], cwd=repo_root, check=True)\n',
        False,
    ),
    (
        "def test_it(tmp_path):\n"
        "    repo_root = tmp_path / 'repo'\n"
        '    subprocess.run(["git", "init", str(repo_root)], check=True)\n',
        False,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def test_it(tmp_path):\n"
        '    subprocess.run(["git", "init", str(tmp_path)], check=True)\n'
        '    (REPO_ROOT / "docs" / "README.md").read_text()\n',
        False,
    ),
])
def test_fixture_helpers_and_non_git_or_tmp_commands(body, flagged):
    uses = _scan_source("cmru/tests/test_synth.py", _synthetic(body))
    assert bool(uses) is flagged, uses


def test_conditional_git_expression_guards_the_call():
    source = _synthetic(
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def test_it():\n"
        '    tracked = tracked_paths(REPO_ROOT, []) if (REPO_ROOT / ".git").exists() else None\n'
    )
    uses = _scan_source("cmru/tests/test_synth.py", source)
    assert [(use.function, use.guarded) for use in uses] == [("test_it", True)]


def test_repository_sweep_fails_on_unguarded_module_and_passes_with_guard(tmp_path):
    tests = tmp_path / "cmru" / "tests"
    tests.mkdir(parents=True)
    module = tests / "test_synth.py"
    module.write_text(
        _synthetic(
            "def test_it():\n"
            "    repo_root = Path(__file__).resolve().parents[2]\n"
            '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
        ),
        encoding="utf-8",
    )
    bad = unprotected(scan_repository(tmp_path))
    assert [(use.module, use.function) for use in bad] == [
        ("cmru/tests/test_synth.py", "test_it"),
    ]
    module.write_text(
        _synthetic(
            "def test_it():\n"
            "    repo_root = Path(__file__).resolve().parents[2]\n"
            '    if not (repo_root / ".git").exists():\n'
            '        pytest.skip("no .git")\n'
            '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
        ),
        encoding="utf-8",
    )
    assert unprotected(scan_repository(tmp_path)) == []
