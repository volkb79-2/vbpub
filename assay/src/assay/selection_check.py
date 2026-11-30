"""B525: warn when an R2 lane's explicit test-FILE argv omits tests of the
mutated code.

Decided behaviour (main controller and topic controller, 2026-11-30), in one
place because this module owns exactly that contract:

* Applies only to a NATIVE R2 lane whose EFFECTIVE argv (declared plus
  appended) invokes pytest and carries at least one positional test FILE
  selector (``path.py`` or ``path.py::node``). Directory-only selections,
  ``-k``/``-m`` filters, shell wrappers and ingested R2 are unchanged.
* A test file is ``test_*.py`` or ``*_test.py`` anywhere under the lane's
  project directory in the judged commit -- no assumed ``tests/`` directory,
  and dot-directories are skipped.
* A test file is SELECTED when argv names it, or names a directory that
  contains it; ``::node`` still names its file.
* A deliberate omission is declared by ``--ignore=<path>`` or the two tokens
  ``--ignore <path>`` naming exactly that file, resolved the way pytest
  resolves it from the command's working directory. A directory ignore,
  ``--ignore-glob`` and ``--deselect`` do not declare an omission; a file one
  of them keeps out of a selected directory is not selected by that directory.
* A test file imports a mutated target by static AST only: ``import m``,
  ``from m import x``, ``from p import m`` and a literal-string
  ``importlib.import_module("m")``/``__import__("m")``. Relative and
  transitive imports are NOT followed (documented limits).
* An unselected, un-ignored test file that cannot be read or parsed is
  reported too, named as such -- never skipped silently.

This module is pure: no filesystem, no snapshot, no process. The runner walks
the prepared manifest, reads the files and decides warn-versus-refuse; the
option grammar is the mutation witness's own (imported, never duplicated), so
there is exactly one pytest-option recogniser in the tree.
"""

from __future__ import annotations

import ast
import fnmatch
import posixpath
from pathlib import PurePosixPath
from typing import AbstractSet, Iterable, Sequence

from . import verdict
from .liveness import argv_invokes_pytest
from .mutation_witness import _pytest_selectors_and_config
from .records import record

#: The pinned warning text. Tests assert these exact phrases and the consumer
#: documentation quotes them, so a wording change is a documented change.
SELECTION_COUNT_LINE = (
    "R2 test selection is narrower than the mutated code: {count} test "
    "file(s) in the judged commit import a mutated target that no explicit "
    "file selector in the lane argv names"
)
SELECTION_REMEDY = (
    "add each file to the lane argv, or declare --ignore=<file> for a test "
    "you deliberately leave out (a per-file --ignore, resolved from the lane "
    "command's working directory; a directory --ignore, --ignore-glob and "
    "--deselect do not count)"
)

#: The unreadable/unparseable reasons, fixed strings rather than exception
#: text so a warning is byte-stable across hosts and versions.
UNREADABLE_READ = "unreadable test file (the blob could not be read)"
UNREADABLE_SYNTAX = "unreadable test file (Python syntax error)"
UNREADABLE_PARSE = "unreadable test file (Python could not parse it)"


@record
class Omission:
    """One unselected, un-ignored test file that matters to this R2 run.

    Either *target* (the mutated target path its static imports reach) or
    *problem* (why it could not be inspected) is set -- never both, because a
    file that cannot be read has no import evidence to name.
    """

    test_file: str
    target: str | None = None
    problem: str | None = None

    def __post_init__(self) -> None:
        # A property of the value, not a config diagnostic: the message
        # composer prints whichever one is set, so a value with both (or
        # neither) would print a claim the walk did not make.
        if (self.target is None) == (self.problem is None):
            raise ValueError(
                f"Omission declares exactly one of target/problem, got "
                f"target={self.target!r}, problem={self.problem!r}"
            )


def is_test_file(name: str) -> bool:
    """pytest's own default naming, spelled once: ``test_*.py`` / ``*_test.py``."""
    if not name.endswith(".py"):
        return False
    return name.startswith("test_") or name.endswith("_test.py")


def pytest_selectors(argv: Sequence[str]) -> tuple[str, ...] | None:
    """Every positional selector pytest receives from *argv*, or ``None`` when
    argv does not invoke pytest or an option after it is one the shared
    recogniser cannot read (its value arity is then unknown, so no token can
    safely be called a selector).

    Only the tokens AFTER ``pytest`` are read: the launcher in front of it
    (``python``, interpreter flags) is neither a selector nor pytest's option.
    """
    if not argv_invokes_pytest(argv):
        return None
    tokens = tuple(argv)
    if tokens[0] == "pytest" or tokens[0].endswith("/pytest"):
        start = 1
    else:
        # The adjacent pair the recogniser itself just matched on.
        start = next(
            index + 2
            for index, pair in enumerate(zip(tokens, tokens[1:]))
            if pair == ("-m", "pytest")
        )
    parsed = _pytest_selectors_and_config(tokens[start:])
    return None if parsed is None else parsed[1]


def has_file_selector(selectors: Iterable[str]) -> bool:
    """Whether any selector names a test FILE (``path.py`` or ``path.py::node``)."""
    return any(selector.split("::", 1)[0].endswith(".py") for selector in selectors)


def resolve_from(cwd: PurePosixPath, value: str) -> str | None:
    """The repo-top-relative path *value* names when pytest resolves it from
    *cwd* (itself repo-top-relative), lexically.

    ``None`` for a value that is empty, absolute, or escapes above the
    repository top: none of them can name a file of the judged commit.
    """
    if not value or value.startswith("/"):
        return None
    joined = posixpath.normpath(posixpath.join(cwd.as_posix(), value))
    if joined == ".." or joined.startswith("../"):
        return None
    return joined


def names_file(
    selectors: Iterable[str], test_file: str, *, cwd: PurePosixPath, excluded: bool
) -> bool:
    """Whether any selector names *test_file* (repo-top-relative) by file, by
    ``::node``, or by a directory containing it. *excluded* says an argv option
    keeps pytest from collecting the file out of a directory; naming the file
    itself still selects it."""
    for selector in selectors:
        path = resolve_from(cwd, selector.split("::", 1)[0])
        if path is None:
            continue
        if path == test_file:
            return True
        if not excluded and (path == "." or test_file.startswith(path + "/")):
            return True
    return False


def excluded_from_directories(
    argv: Sequence[str], test_file: str, *, cwd: PurePosixPath
) -> bool:
    """Whether argv keeps pytest from running *test_file* when only a directory
    selects it: an ``--ignore`` or a ``--deselect`` without ``::`` naming the
    file or a directory above it, or an ``--ignore-glob`` matching the file or a
    directory above it."""
    named = _option_values(argv, "--ignore") + tuple(
        value for value in _option_values(argv, "--deselect") if "::" not in value
    )
    for value in named:
        path = resolve_from(cwd, value)
        if path is not None and (
            path == "." or test_file == path or test_file.startswith(path + "/")
        ):
            return True
    parts = test_file.split("/")
    prefixes = ["/".join(parts[:end]) for end in range(1, len(parts) + 1)]
    for value in _option_values(argv, "--ignore-glob"):
        pattern = resolve_from(cwd, value)
        if pattern is not None and any(
            fnmatch.fnmatchcase(prefix, pattern) for prefix in prefixes
        ):
            return True
    return False


def _option_values(argv: Sequence[str], option: str) -> tuple[str, ...]:
    """Every value given to *option*, as ``option=value`` or as two tokens, up
    to a ``--`` token."""
    values: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        index += 1
        if token == "--":
            break
        if token == option:
            if index < len(argv):
                values.append(argv[index])
                index += 1
            continue
        if token.startswith(option + "="):
            values.append(token.split("=", 1)[1])
    return tuple(values)


def file_ignores(argv: Sequence[str], *, cwd: PurePosixPath) -> tuple[str, ...]:
    """Every per-FILE ``--ignore`` declaration in *argv*, resolved from *cwd*
    into repo-top-relative paths.

    The grammar is ``--ignore=<value>`` or ``--ignore`` followed by the value,
    and the value is normalized the way pytest resolves it from the command's
    own working directory. A value that is empty, absolute, or escapes above
    the repository top is dropped: none of them can name a judged test file,
    and inventing a spelling for one would be a fallback with no source.
    """
    resolved = (resolve_from(cwd, value) for value in _option_values(argv, "--ignore"))
    return tuple(path for path in resolved if path is not None)


def imported_modules(source: str | bytes) -> frozenset[str]:
    """Every dotted module name *source* statically imports, in the four
    documented forms, with literal strings only.

    *source* may be bytes, which :func:`ast.parse` decodes the way Python itself
    reads a file: a UTF-8 BOM is stripped and a ``coding`` cookie is honoured. It
    may raise ``SyntaxError``, ``ValueError``, ``RecursionError`` or
    ``MemoryError``; the caller reports those rather than raising them.
    """
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            # A relative import says nothing a repo-top-relative module name
            # could be matched against, and this check does not resolve
            # package contexts (a documented limit).
            if node.level or node.module is None:
                continue
            imported.add(node.module)
            for alias in node.names:
                imported.add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Call):
            function = _imported_function(node.func)
            if function is None or not node.args:
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                imported.add(first.value)
    return frozenset(imported)


def _imported_function(function: ast.expr) -> str | None:
    """``importlib.import_module`` or ``__import__``, else ``None``."""
    if isinstance(function, ast.Attribute):
        if function.attr != "import_module":
            return None
        base = function.value
        if isinstance(base, ast.Name) and base.id == "importlib":
            return "import_module"
        return None
    if isinstance(function, ast.Name) and function.id == "__import__":
        return "__import__"
    return None


def names_mutated_module(
    imported: Iterable[str], modules: Iterable[str]
) -> bool:
    """Whether *imported* reaches any name in *modules*, or a submodule of one
    (importing ``pkg.sub`` binds ``pkg``, so a package target counts)."""
    imported_names = tuple(imported)
    for module in modules:
        for name in imported_names:
            if name == module or name.startswith(module + "."):
                return True
    return False


def module_names(
    path: str,
    *,
    project_prefix: PurePosixPath,
    source_roots: Sequence[PurePosixPath],
    package_dirs: AbstractSet[PurePosixPath],
) -> tuple[str, ...]:
    """Every dotted module name *path* (a repo-top-relative source file) can be
    imported by: its path relative to the project directory, its path relative
    to each source root -- prefixed with that root's own directory name when the
    root is itself a package -- and its path relative to the parent of its
    outermost package directory, which is how the import system names it when
    every directory of the package has an ``__init__.py``. ``__init__.py``
    maps to its package.

    Order is meaningful only for the message it feeds; duplicates collapse.
    """
    names: list[str] = []
    relative = _under(PurePosixPath(path), project_prefix)
    if relative is not None:
        names.append(_dotted(relative))
    for root in source_roots:
        rel = _under(PurePosixPath(path), root)
        if rel is None:
            continue
        dotted = _dotted(rel)
        if root in package_dirs:
            dotted = root.name if not dotted else f"{root.name}.{dotted}"
        names.append(dotted)
    # Relative to the parent of the outermost directory of the unbroken chain
    # of package directories above the file, wherever the source root points.
    # A namespace package (no ``__init__.py``) ends the chain.
    target = PurePosixPath(path)
    directory = target.parent
    outermost: PurePosixPath | None = None
    while directory.parts and directory in package_dirs:
        outermost = directory
        directory = directory.parent
    if outermost is not None:
        names.append(_dotted(target.relative_to(outermost.parent)))
    return tuple(dict.fromkeys(names))


def _under(path: PurePosixPath, base: PurePosixPath) -> PurePosixPath | None:
    """*path* relative to *base*, or ``None`` when *base* does not contain it."""
    parts = path.parts
    base_parts: tuple[str, ...] = () if base.as_posix() == "." else base.parts
    if parts[: len(base_parts)] != base_parts or len(parts) <= len(base_parts):
        return None
    return PurePosixPath(*parts[len(base_parts):])


def _dotted(relative: PurePosixPath) -> str:
    """A repo-relative ``.py`` path as a dotted module name."""
    parts = list(relative.parts)
    parts[-1] = parts[-1][: -len(".py")]
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def compose_warning(omissions: Sequence[Omission]) -> str:
    """The one warning text: the count first, then ``test file -> target``
    (or the reason it could not be inspected), then the remedy."""
    lines = [SELECTION_COUNT_LINE.format(count=len(omissions))]
    for omission in omissions:
        found = omission.target if omission.target is not None else omission.problem
        lines.append(f"  {omission.test_file} -> {found}")
    lines.append(SELECTION_REMEDY)
    return "\n".join(lines)


def with_existing_detail(existing: str | None, warning: str) -> verdict.RefusalDetail:
    """*warning* appended AFTER *existing* (B531's detail keeps its place),
    re-bounded through the one bounding helper the claim model already uses.

    Raises :class:`ValueError` for an empty message rather than returning
    ``None``: this module never composes an empty warning, and a caller that
    passed one would be a defect, not a state to thread through two fields.
    """
    joined = warning if existing is None else f"{existing}\n{warning}"
    bounded = verdict.refusal_detail(joined)
    if bounded is None:
        raise ValueError("the B525 warning text is never empty")
    return bounded
