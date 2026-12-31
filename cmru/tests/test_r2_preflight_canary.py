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
PATH_PREDICATE_ATTRS = {"exists", "is_dir", "is_file"}
OS_PATH_PREDICATE_ATTRS = {"exists", "isdir", "isfile", "is_dir", "is_file"}
PYTEST_EXIT_ATTRS = {"skip", "fail", "exit"}


@dataclass(frozen=True)
class RootGitUse:
    module: str
    function: str
    line: int
    call: str
    guarded: bool


def _component(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return repo_root_scan.UNKNOWN


def _resolve(expr: ast.AST, aliases: dict[str, tuple[str, ...]], file_parts: tuple[str, ...]):
    resolved = repo_root_scan._Resolver(file_parts).resolve(expr, aliases)
    if resolved is not None:
        return resolved
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id in {"Path", "PurePath", "PurePosixPath"}
        and len(expr.args) >= 2
    ):
        base = _resolve(expr.args[0], aliases, file_parts)
        if base is None:
            return None
        return (*base, *(_component(arg) for arg in expr.args[1:]))
    return None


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


def _skipif_condition(call: ast.Call):
    if call.args:
        return call.args[0]
    for keyword in call.keywords:
        if keyword.arg == "condition":
            return keyword.value
    return None


def _is_skipif_call(node: ast.AST) -> bool:
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id == "skipif":
            return True
        if isinstance(func, ast.Attribute) and func.attr == "skipif":
            return True
    return False


def _is_git_skipif_node(
    node: ast.AST, aliases, file_parts, skipif_names: set[str],
) -> bool:
    """True when ``node`` is a skipif marker whose condition holds when ``.git`` is absent."""
    if isinstance(node, ast.Name) and node.id in skipif_names:
        return True
    skipif_calls = [sub for sub in ast.walk(node) if _is_skipif_call(sub)]
    if not skipif_calls:
        return False
    for call in skipif_calls:
        condition = _skipif_condition(call)
        if condition is None or not _git_guard_test(condition, aliases, file_parts):
            return False
    return True


def _git_predicate(node: ast.AST, aliases, file_parts) -> bool:
    """True when ``node`` is an existence/dir/file test applied to ``.git`` itself."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    func = node.func
    if func.attr in PATH_PREDICATE_ATTRS:
        parts = _resolve(func.value, aliases, file_parts)
        if parts:
            return parts[-1] == ".git"
    if func.attr in OS_PATH_PREDICATE_ATTRS:
        owner = func.value
        if (
            isinstance(owner, ast.Attribute)
            and owner.attr == "path"
            and isinstance(owner.value, ast.Name)
            and owner.value.id == "os"
            and node.args
        ):
            parts = _resolve(node.args[0], aliases, file_parts)
            return bool(parts) and parts[-1] == ".git"
    return False


def _guard_polarity(node: ast.AST, aliases, file_parts):
    """True if ``node`` asserts ``.git`` exists, False if absent, None if unclear."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        inner = _guard_polarity(node.operand, aliases, file_parts)
        return None if inner is None else not inner
    if _git_predicate(node, aliases, file_parts):
        return True
    if isinstance(node, ast.BoolOp):
        polarities = [_guard_polarity(value, aliases, file_parts) for value in node.values]
        if isinstance(node.op, ast.And):
            # Safe inside-body guard when a conjunct requires presence.
            if any(item is True for item in polarities) and not any(item is False for item in polarities):
                return True
            # Guaranteed absent-branch skip only when every conjunct is an
            # absence test (the condition is true whenever ``.git`` is absent).
            if all(item is False for item in polarities):
                return False
            return None
        if isinstance(node.op, ast.Or):
            # Safe inside-body guard only when every branch requires presence.
            if all(item is True for item in polarities):
                return True
            # Guaranteed absent-branch skip when an absence branch alone makes
            # the disjunction true on an absent ``.git``.
            if any(item is False for item in polarities) and not any(item is True for item in polarities):
                return False
            return None
    return None


def _git_guard_test(node: ast.AST, aliases, file_parts) -> bool:
    """True when a skipif condition holds when the repository root's ``.git`` is absent."""
    return _guard_polarity(node, aliases, file_parts) is False


def _is_exit_call(call: ast.Call, imports) -> bool:
    """True when ``call`` is a recognized unconditional pytest/sys exit."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in imports["exit_functions"]
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        if func.value.id in imports["pytest_modules"]:
            return func.attr in PYTEST_EXIT_ATTRS
        if func.value.id in imports["sys_modules"]:
            return func.attr == "exit"
    return False


def _block_exits(body: list[ast.stmt], imports) -> bool:
    """True when the block carries an unconditional exit statement."""
    for statement in body:
        if isinstance(statement, (ast.Return, ast.Raise)):
            return True
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            if _is_exit_call(statement.value, imports):
                return True
    return False


def _module_aliases(tree: ast.Module, file_parts):
    """Return path aliases, .git-conditioned skipif alias names, and module marker."""
    aliases: dict[str, tuple[str, ...]] = {}
    _collect_aliases(tree.body, aliases, file_parts)
    skipif_names: set[str] = set()
    module_marker = False
    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or statement.value is None:
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
        names = {target.id for target in targets if isinstance(target, ast.Name)}
        if _is_git_skipif_node(statement.value, aliases, file_parts, skipif_names):
            if "pytestmark" in names:
                module_marker = True
            skipif_names.update(names - {"pytestmark"})
        elif "pytestmark" in names:
            module_marker = False
    return aliases, skipif_names, module_marker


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


def _param_names(function) -> list[str]:
    return [
        *[arg.arg for arg in function.args.posonlyargs],
        *[arg.arg for arg in function.args.args],
        *[arg.arg for arg in function.args.kwonlyargs],
    ]


def _all_param_names(function) -> set[str]:
    names = set(_param_names(function))
    if function.args.vararg is not None:
        names.add(function.args.vararg.arg)
    if function.args.kwarg is not None:
        names.add(function.args.kwarg.arg)
    return names


def _collect_imports(statements):
    """Map local names to the subprocess/os modules and functions they import."""
    context = {
        "subprocess_modules": {"subprocess"},
        "subprocess_functions": {},
        "os_modules": {"os"},
        "chdir_functions": set(),
        "pytest_modules": {"pytest"},
        "sys_modules": {"sys"},
        "exit_functions": set(),
    }
    for statement in _owned_statements(statements):
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                local = alias.asname or alias.name
                if alias.name == "subprocess":
                    context["subprocess_modules"].add(local)
                elif alias.name == "os":
                    context["os_modules"].add(local)
                elif alias.name == "pytest":
                    context["pytest_modules"].add(local)
                elif alias.name == "sys":
                    context["sys_modules"].add(local)
        elif isinstance(statement, ast.ImportFrom):
            if statement.module == "subprocess":
                for alias in statement.names:
                    if alias.name in SUBPROCESS_CALLS:
                        context["subprocess_functions"][alias.asname or alias.name] = alias.name
            elif statement.module == "os":
                for alias in statement.names:
                    if alias.name == "chdir":
                        context["chdir_functions"].add(alias.asname or alias.name)
            elif statement.module == "pytest":
                for alias in statement.names:
                    if alias.name in PYTEST_EXIT_ATTRS:
                        context["exit_functions"].add(alias.asname or alias.name)
            elif statement.module == "sys":
                for alias in statement.names:
                    if alias.name == "exit":
                        context["exit_functions"].add(alias.asname or alias.name)
    return context


def _subprocess_call_name(call: ast.Call, imports) -> str:
    func = call.func
    if isinstance(func, ast.Name):
        return imports["subprocess_functions"].get(func.id, "")
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        if func.value.id in imports["subprocess_modules"]:
            return func.attr
    return ""


def _is_os_chdir(call: ast.Call, imports) -> bool:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in imports["chdir_functions"]
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id in imports["os_modules"] and func.attr == "chdir"
    return False


def _uses_real_root(node: ast.AST, aliases, file_parts, root_names) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in root_names:
            return True
        if _resolve(sub, aliases, file_parts) == ():
            return True
    return False


def _is_git_command(node: ast.AST, git_names: set[str]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        words = node.value.strip().split()
        return bool(words) and words[0] == "git"
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_is_git_command(elt, git_names) for elt in node.elts)
    if isinstance(node, ast.Starred):
        return _is_git_command(node.value, git_names)
    if isinstance(node, ast.Name):
        return node.id in git_names
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _is_git_command(node.left, git_names) or _is_git_command(node.right, git_names)
    if isinstance(node, ast.JoinedStr):
        static = "".join(
            value.value for value in node.values
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
        )
        return static.strip().startswith(("git ", "git\t", "git\n"))
    return False


def _git_command_names(statements, aliases, file_parts, known: set[str] | None = None) -> set[str]:
    names = set(known or ())
    changed = True
    while changed:
        changed = False
        for statement in _owned_statements(statements):
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or statement.value is None:
                continue
            if not _is_git_command(statement.value, names):
                continue
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id not in names:
                    names.add(target.id)
                    changed = True
    return names


def _call_name(call: ast.Call) -> str:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _calls_owned_by(function, parents):
    for call in ast.walk(function):
        if not isinstance(call, ast.Call):
            continue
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
        yield call


def _names_in(node: ast.AST) -> set[str]:
    return {sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name)}


def _cwd_keyword(call: ast.Call):
    for keyword in call.keywords:
        if keyword.arg == "cwd":
            return keyword.value
    return None


def _helper_param_taint(
    tree, parents, file_parts, module_aliases, module_git_names,
) -> dict[str, set[str]]:
    """Parameters of module functions that carry a real Git root at call sites."""
    functions = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    by_name = {}
    for function in functions:
        by_name[function.name] = function  # later wins; module-level helpers are unique
    taint: dict[str, set[str]] = {}
    details = {}
    for function in functions:
        aliases = _function_aliases(function, module_aliases, file_parts)
        git_names = _git_command_names(function.body, aliases, file_parts, module_git_names)
        imports = _collect_imports(function.body)
        imports["subprocess_modules"] = (
            imports["subprocess_modules"] | _collect_imports(tree.body)["subprocess_modules"]
        )
        imports["subprocess_functions"] = (
            {**_collect_imports(tree.body)["subprocess_functions"], **imports["subprocess_functions"]}
        )
        params = _all_param_names(function)
        tainted: set[str] = set()
        for call in _calls_owned_by(function, parents):
            if _is_os_chdir(call, imports):
                args = [*call.args, *(keyword.value for keyword in call.keywords)]
                for arg in args:
                    tainted.update(_names_in(arg) & params)
                continue
            name = _subprocess_call_name(call, imports)
            if name in SUBPROCESS_CALLS:
                command = call.args[0] if call.args else None
                if command is not None and _is_git_command(command, git_names):
                    cwd = _cwd_keyword(call)
                    if cwd is not None:
                        tainted.update(_names_in(cwd) & params)
                continue
            if _call_name(call) in GIT_HELPER_CALLS:
                args = [*call.args, *(keyword.value for keyword in call.keywords)]
                for arg in args:
                    tainted.update(_names_in(arg) & params)
        details[function.name] = (
            function,
            aliases,
            git_names,
            imports,
            params,
            tainted,
        )
        taint.setdefault(function.name, set()).update(tainted)
    # Propagate through helpers: f calls g with f's parameter where g needs a root.
    changed = True
    while changed:
        changed = False
        for function in functions:
            aliases, git_names, imports, params, _tainted = details[function.name][1:]
            current = taint[function.name]
            for call in _calls_owned_by(function, parents):
                if not isinstance(call.func, ast.Name):
                    continue
                callee = call.func.id
                callee_taint = taint.get(callee)
                callee_function = by_name.get(callee)
                if not callee_taint or callee_function is None:
                    continue
                callee_params = _param_names(callee_function)
                candidates = []
                for index, arg in enumerate(call.args):
                    if index < len(callee_params) and callee_params[index] in callee_taint:
                        candidates.append(arg)
                for keyword in call.keywords:
                    if keyword.arg in callee_taint:
                        candidates.append(keyword.value)
                for arg in candidates:
                    additions = _names_in(arg) & params
                    if not additions <= current:
                        current.update(additions)
                        changed = True
    return taint


def _helper_call_is_real_root(
    call: ast.Call, callee_params: list[str], callee_taint: set[str],
    aliases, file_parts, root_names,
) -> bool:
    """True when a call supplies the real repository root to a tainted helper parameter."""
    for index, arg in enumerate(call.args):
        if index < len(callee_params) and callee_params[index] in callee_taint:
            if _uses_real_root(arg, aliases, file_parts, root_names):
                return True
    for keyword in call.keywords:
        if keyword.arg in callee_taint:
            if _uses_real_root(keyword.value, aliases, file_parts, root_names):
                return True
    return False


def _branch_of(parent: ast.AST, child: ast.AST) -> str | None:
    if isinstance(parent, ast.If):
        if any(child is statement for statement in parent.body):
            return "body"
        if any(child is statement for statement in parent.orelse):
            return "orelse"
        return None
    if isinstance(parent, ast.IfExp):
        if child is parent.body:
            return "body"
        if child is parent.orelse:
            return "orelse"
        return None
    return None


def _enclosing_blocks(call: ast.Call, function, parents) -> list[list[ast.stmt]]:
    """Statement lists along the call's ancestor path that can dominate it."""
    blocks: list[list[ast.stmt]] = []
    node: ast.AST = call
    while node in parents:
        parent = parents[node]
        if parent is function:
            blocks.append(function.body)
            break
        for _field, value in ast.iter_fields(parent):
            if isinstance(value, list) and any(item is node for item in value):
                if value and all(isinstance(item, ast.stmt) for item in value):
                    blocks.append(value)
        node = parent
    return blocks


def _ancestor_statements(node: ast.AST, parents) -> set[ast.stmt]:
    ancestors: set[ast.stmt] = set()
    current = node
    while current in parents:
        current = parents[current]
        if isinstance(current, ast.stmt):
            ancestors.add(current)
    return ancestors


def _is_guarded(
    call: ast.Call,
    function,
    parents,
    *,
    module_marker: bool,
    skipif_names: set[str],
    aliases,
    file_parts,
    imports,
) -> bool:
    if module_marker:
        return True
    for decorator in function.decorator_list:
        if _is_git_skipif_node(decorator, aliases, file_parts, skipif_names):
            return True
    node: ast.AST = call
    while node in parents and parents[node] is not function:
        parent = parents[node]
        if isinstance(parent, (ast.If, ast.IfExp)):
            polarity = _guard_polarity(parent.test, aliases, file_parts)
            branch = _branch_of(parent, node)
            if polarity is True and branch == "body":
                return True
            if polarity is False and branch == "orelse":
                return True
        node = parent
    ancestors = _ancestor_statements(call, parents)
    for block in _enclosing_blocks(call, function, parents):
        for statement in block:
            if not isinstance(statement, ast.If):
                continue
            if statement.lineno >= call.lineno or statement in ancestors:
                continue
            polarity = _guard_polarity(statement.test, aliases, file_parts)
            if polarity is False and _block_exits(statement.body, imports):
                return True
            if polarity is True and _block_exits(statement.orelse, imports):
                return True
    return False


def _scan_source(module: str, source: str) -> list[RootGitUse]:
    tree = ast.parse(source)
    file_parts = tuple(Path(module).parts)
    module_aliases, skipif_names, module_marker = _module_aliases(tree, file_parts)
    module_git_names = _git_command_names(tree.body, module_aliases, file_parts)
    module_imports = _collect_imports(tree.body)
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    functions = {
        node.name: node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    helper_taint = _helper_param_taint(
        tree, parents, file_parts, module_aliases, module_git_names,
    )
    uses: list[RootGitUse] = []
    for function in (
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ):
        aliases = _function_aliases(function, module_aliases, file_parts)
        root_names = {name for name, parts in aliases.items() if parts == ()}
        git_names = _git_command_names(function.body, aliases, file_parts, module_git_names)
        imports = _collect_imports(function.body)
        imports["subprocess_modules"] = (
            imports["subprocess_modules"] | module_imports["subprocess_modules"]
        )
        imports["subprocess_functions"] = (
            {**module_imports["subprocess_functions"], **imports["subprocess_functions"]}
        )
        imports["os_modules"] = imports["os_modules"] | module_imports["os_modules"]
        imports["chdir_functions"] = (
            imports["chdir_functions"] | module_imports["chdir_functions"]
        )
        imports["pytest_modules"] = (
            imports["pytest_modules"] | module_imports["pytest_modules"]
        )
        imports["sys_modules"] = imports["sys_modules"] | module_imports["sys_modules"]
        imports["exit_functions"] = (
            imports["exit_functions"] | module_imports["exit_functions"]
        )
        chdir_lines = sorted(
            call.lineno for call in _calls_owned_by(function, parents)
            if _is_os_chdir(call, imports)
            and call.args and _uses_real_root(call.args[0], aliases, file_parts, root_names)
        )
        real_calls: list[tuple[ast.Call, bool]] = []
        for call in _calls_owned_by(function, parents):
            name = _subprocess_call_name(call, imports)
            is_git = False
            if name in SUBPROCESS_CALLS:
                command = call.args[0] if call.args else None
                is_git = command is not None and _is_git_command(command, git_names)
            elif _call_name(call) in GIT_HELPER_CALLS:
                is_git = True
            helper_real = False
            if not is_git and isinstance(call.func, ast.Name) and call.func.id in helper_taint:
                helper_function = functions.get(call.func.id)
                if helper_function is not None:
                    helper_real = _helper_call_is_real_root(
                        call, _param_names(helper_function), helper_taint[call.func.id],
                        aliases, file_parts, root_names,
                    )
                    is_git = helper_real
            if not is_git:
                continue
            real = _uses_real_root(call, aliases, file_parts, root_names)
            if not real and name in SUBPROCESS_CALLS and _cwd_keyword(call) is None:
                real = any(line < call.lineno for line in chdir_lines)
            if not real:
                continue
            guarded = _is_guarded(
                call, function, parents,
                module_marker=module_marker,
                skipif_names=skipif_names,
                aliases=aliases,
                file_parts=file_parts,
                imports=imports,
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
    '    if not (repo_root / ".git").exists():\n        raise RuntimeError("no .git")\n',
    '    if not (repo_root / ".git").exists():\n        return\n',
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


@pytest.mark.parametrize("body", [
    # os.path existence and directory predicates on the resolved .git path.
    "import os\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not os.path.exists(repo_root / ".git"):\n'
    '        pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    "import os\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not os.path.isdir(repo_root / ".git"):\n'
    '        pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    "import os\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not os.path.isfile(repo_root / ".git"):\n'
    '        pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # Multi-argument Path(root, ".git") resolution.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not Path(repo_root, ".git").exists():\n'
    '        pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # Presence guard whose else branch exits before the later Git call.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if (repo_root / ".git").exists():\n'
    "        pass\n"
    "    else:\n"
    "        return\n"
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
])
def test_legitimate_git_guards_are_accepted(body):
    uses = _scan_source("cmru/tests/test_synth.py", _synthetic(body))
    assert [(use.function, use.guarded) for use in uses] == [("test_it", True)]


@pytest.mark.parametrize("body", [
    # Recognized unconditional exits: sys.exit, pytest.exit and imported aliases.
    "import sys\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    "        sys.exit(1)\n"
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        pytest.exit("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    "from pytest import skip as skip_test\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        skip_test("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    "import pytest as pt\n"
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        pt.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
])
def test_recognized_exit_forms_guard_the_git_call(body):
    uses = _scan_source("cmru/tests/test_synth.py", _synthetic(body))
    assert [(use.function, use.guarded) for use in uses] == [("test_it", True)]


@pytest.mark.parametrize("body", [
    # Early positive-existence `return` does not guard the later call.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if (repo_root / ".git").exists():\n'
    "        return\n"
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # A nested skip inside an unrelated branch does not dominate the call.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    "    if repo_root.name:\n"
    '        if not (repo_root / ".git").exists():\n'
    '            pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # `.git` appears in the condition but the existence test is on something else.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if (repo_root / ".git") and repo_root.exists():\n'
    "        return\n"
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # The call is in the else branch of a positive-existence guard.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if (repo_root / ".git").exists():\n'
    "        pass\n"
    "    else:\n"
    '        subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # The guard branch exits via a conditional, not an unconditional exit.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    "        if repo_root.name:\n"
    '            pytest.skip("no .git")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # The call and the skip share the absent branch: the skip runs after the call.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
    '        pytest.skip("no .git")\n',
    # A raise after the call in the absent branch does not precede the call either.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n'
    '        raise RuntimeError("no .git")\n',
    # An arbitrary `.skip` attribute does not exit the guard branch.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        logger.skip("continuing")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
    # An arbitrary `.fail` attribute does not exit the guard branch either.
    "def test_it():\n"
    "    repo_root = Path(__file__).resolve().parents[2]\n"
    '    if not (repo_root / ".git").exists():\n'
    '        logger.fail("continuing")\n'
    '    subprocess.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
])
def test_guards_must_dominate_on_the_git_absent_or_present_path(body):
    uses = _scan_source("cmru/tests/test_synth.py", _synthetic(body))
    assert [(use.function, use.guarded) for use in uses] == [("test_it", False)]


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
    (
        "import sys\n"
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        '@pytest.mark.skipif(sys.platform == "win32", reason="not windows")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        'pytestmark = pytest.mark.skipif(False, reason="never")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        'no_git = pytest.mark.skipif(not (REPO_ROOT / ".git").exists(), reason="no .git")\n'
        "@no_git\n"
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        True,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "not_windows = pytest.mark.skipif(False, reason=\"never\")\n"
        "@not_windows\n"
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
    # Presence-polarity skipif markers skip in a real checkout, not in the no-.git fixture.
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        '@pytest.mark.skipif((REPO_ROOT / ".git").exists(), reason="has git")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        'pytestmark = pytest.mark.skipif((REPO_ROOT / ".git").exists(), reason="has git")\n'
        "def test_it():\n"
        '    subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, check=True)\n',
        False,
    ),
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        'has_git = pytest.mark.skipif((REPO_ROOT / ".git").exists(), reason="has git")\n'
        "@has_git\n"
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
    # os.chdir(root) then a bare Git call with no cwd.
    (
        "import os\n"
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        "    os.chdir(repo_root)\n"
        '    subprocess.run(["git", "ls-files"], check=True)\n',
        True,
    ),
    # Imported aliases of subprocess.run.
    (
        "from subprocess import run as srun\n"
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    srun(["git", "ls-files"], cwd=repo_root, check=True)\n',
        True,
    ),
    (
        "import subprocess as sp\n"
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    sp.run(["git", "ls-files"], cwd=repo_root, check=True)\n',
        True,
    ),
    # String and concatenated-list command aliases.
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    cmd = "git ls-files"\n'
        "    subprocess.run(cmd, cwd=repo_root, shell=True)\n",
        True,
    ),
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    cmd = ["git"] + ["ls-files"]\n'
        "    subprocess.run(cmd, cwd=repo_root, check=True)\n",
        True,
    ),
    (
        "def test_it():\n"
        "    repo_root = Path(__file__).resolve().parents[2]\n"
        '    cmd = ["git"]\n'
        '    cmd = cmd + ["ls-files"]\n'
        "    subprocess.run(cmd, cwd=repo_root, check=True)\n",
        True,
    ),
    # Helper indirection: a module helper whose cwd parameter gets REPO_ROOT.
    (
        "REPO_ROOT = Path(__file__).resolve().parents[2]\n"
        "def _g(root):\n"
        '    subprocess.run(["git", "ls-files"], cwd=root, check=True)\n'
        "def test_it():\n"
        "    _g(REPO_ROOT)\n",
        True,
    ),
    # The same helper called with a temp directory is not a real-root use.
    (
        "def _g(root):\n"
        '    subprocess.run(["git", "ls-files"], cwd=root, check=True)\n'
        "def test_it(tmp_path):\n"
        "    _g(tmp_path)\n",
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
