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
  ``--ignore-glob`` and ``--deselect`` do NOT count.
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

#: The three unreadable/unparseable reasons, fixed strings rather than
#: exception text so a warning is byte-stable across hosts and versions.
UNREADABLE_READ = "unreadable test file (the blob could not be read)"
UNREADABLE_UTF8 = "unreadable test file (not valid UTF-8)"
UNREADABLE_SYNTAX = "unreadable test file (Python syntax error)"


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


def pytest_file_selectors(argv: Sequence[str]) -> tuple[str, ...] | None:
    """The positional test-FILE selectors of *argv*, or ``None`` when the
    selection is out of scope (argv does not invoke pytest, or its option
    grammar is not one the shared recogniser can read).

    An empty tuple is a recognised pytest argv with no file selector: the
    check is then inert by construction, but the lane key's own load-time
    applicability test sees the difference and accepts it.
    """
    if not argv_invokes_pytest(argv):
        return None
    parsed = _pytest_selectors_and_config(argv)
    if parsed is None:
        return None
    return tuple(
        token.split("::", 1)[0]
        for token in parsed[1]
        if token.split("::", 1)[0].endswith(".py")
    )


def path_relative_to(path: PurePosixPath, base: PurePosixPath) -> PurePosixPath:
    """*path* respelled relative to *base*, lexically (no filesystem call).

    Both arguments are repo-top-relative POSIX paths, so this is the join
    pytest performs when it resolves a relative selector or ``--ignore``
    value against the lane command's own working directory.
    """
    base_parts: tuple[str, ...] = () if base.as_posix() == "." else base.parts
    if path.parts[: len(base_parts)] == base_parts:
        return PurePosixPath(*path.parts[len(base_parts):])
    # The file sits outside the command's directory: respell it with the
    # parent steps pytest itself would need, so a selector naming it still
    # compares equal. Never an empty path, which would name the directory.
    return PurePosixPath(*(('..',) * len(base_parts) + path.parts))


def names_file(selectors: Iterable[str], relative: str) -> bool:
    """Whether any selector names *relative* (a repo-relative test file path)
    by file, by ``::node``, or by a directory containing it."""
    normalized = posixpath.normpath(relative)
    for selector in selectors:
        token = selector.split("::", 1)[0]
        path = posixpath.normpath(token)
        if token.endswith(".py"):
            if path == normalized:
                return True
            continue
        if path == ".":
            return True
        if normalized.startswith(path + "/"):
            return True
    return False


def file_ignores(argv: Sequence[str], *, cwd: PurePosixPath) -> tuple[str, ...]:
    """Every per-FILE ``--ignore`` declaration in *argv*, resolved from *cwd*
    into repo-top-relative paths.

    The grammar is ``--ignore=<value>`` or ``--ignore`` followed by the value,
    and the value is normalized the way pytest resolves it from the command's
    own working directory. A value that is empty, absolute, or escapes above
    the repository top is dropped: none of them can name a judged test file,
    and inventing a spelling for one would be a fallback with no source.
    """
    values: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        index += 1
        if token == "--":
            break
        if token == "--ignore":
            if index < len(argv):
                values.append(argv[index])
                index += 1
            continue
        if token.startswith("--ignore="):
            values.append(token.split("=", 1)[1])
    resolved: list[str] = []
    for value in values:
        if not value or value.startswith("/"):
            continue
        joined = posixpath.normpath(posixpath.join(cwd.as_posix(), value))
        if joined == ".." or joined.startswith("../"):
            continue
        resolved.append(joined)
    return tuple(resolved)


def imported_modules(source: str) -> frozenset[str]:
    """Every dotted module name *source* statically imports, in the four
    documented forms, with literal strings only.

    Raises :class:`SyntaxError` (from :func:`ast.parse`) for a file that is
    not Python; the caller reports that rather than raising it.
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
    imported by: its path relative to the project directory, and its path
    relative to each source root -- prefixed with that root's own directory
    name when the root is itself a package. ``__init__.py`` maps to its
    package.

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
