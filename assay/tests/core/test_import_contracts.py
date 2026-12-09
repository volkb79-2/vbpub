"""Component import contracts and test-directory layout (B130, A-478).

Part 1 - import contracts.  The judge (``src/assay``) is one package with named
components: the core, the five language adapters, three parser families and
the CLI composition root (the analysis package is outside it, A-478).  This test walks
every module's imports with ``ast`` (module level, function level and
``TYPE_CHECKING``) and refuses any edge that crosses a component boundary the
rules below do not allow.  It is stdlib-only on purpose: an ``import-linter``
wheel would have to join the gate's pinned closure (CD10).

Part 2 - layout.  Every ``tests/**/test_*.py`` lives in the folder its name
implies.  The layout claims nothing about which tests kill which mutants.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from conftest import PROJECT_ROOT, TESTS_ROOT

SRC_ROOT = PROJECT_ROOT / "src"
PACKAGE_DIR = SRC_ROOT / "assay"

# --------------------------------------------------------------------------
# Part 1: import contracts
# --------------------------------------------------------------------------


def component(m: str) -> str:
    if m in ("assay.adapters", "assay.adapters.base"):
        return "core"
    for lang in ("python", "javascript", "go", "sql", "rust"):
        if m.startswith(f"assay.adapters.{lang}"):
            return f"adapter.{lang}"
    for pkg, name in (
        ("coverage_parsers", "parsers.coverage"),
        ("mutation_parsers", "parsers.mutation"),
        ("result_reports", "parsers.result_reports"),
    ):
        if m == f"assay.{pkg}" or m.startswith(f"assay.{pkg}."):
            return name
    if m == "assay.cli":
        return "cli"  # composition root
    return "core"


# CD27: the core leaf modules adapters and parsers may use, nothing else from core.
ADAPTER_DEPS = {
    "assay.adapters.base",
    "assay.errors",
    "assay.mutation",
    "assay.safeio",
    "assay.scratch_dirs",
    "assay.statement_attribution",
    "assay.records",
    "assay.guards",
    "assay.redaction",
}
PARSER_DEPS = {"assay.errors", "assay.vocabulary", "assay.records", "assay.guards"}
CORE_PARSER_SURFACE = {
    "assay.coverage_parsers.model",
    "assay.mutation_parsers",
    "assay.mutation_parsers.model",
    "assay.result_reports",
}


def allowed(importer: str, imported: str) -> bool:
    ci, ct = component(importer), component(imported)
    if ci == "cli":
        return True
    if ci == ct:
        return True
    if ci.startswith("adapter."):
        if (
            importer == "assay.adapters.rust"
            and imported == "assay.coverage_parsers.rust_lcov"
        ):
            return True
        return imported in ADAPTER_DEPS
    if ci.startswith("parsers."):
        if (
            importer == "assay.result_reports.cargo_mutants_outcomes"
            and imported == "assay.mutation_parsers.cargo_mutants_outcomes"
        ):
            # B245 U4: one parse of one document, shared by the R0 reader and
            # the mutation parser (design 7.14); the grammar is not copied.
            return True
        return imported in PARSER_DEPS
    if ct == "parsers.coverage" and importer == "assay.coverage":
        return True  # format dispatcher
    return imported in CORE_PARSER_SURFACE


def module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC_ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _module_paths() -> dict[str, Path]:
    return {module_name(p): p for p in sorted(PACKAGE_DIR.rglob("*.py"))}


def edges_of(importer: str, source: str, is_package: bool, known: set[str]) -> set[tuple[str, str]]:
    """Assay-internal import edges of one module, from every ``Import``/``ImportFrom`` node."""
    package = importer if is_package else importer.rpartition(".")[0]
    found: set[tuple[str, str]] = set()
    for node in ast.walk(ast.parse(source)):
        imported: list[str] = []
        if isinstance(node, ast.Import):
            imported = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                up = package.split(".")
                up = up[: len(up) - (node.level - 1)]
                base = ".".join(up + ([node.module] if node.module else []))
            for alias in node.names:
                candidate = f"{base}.{alias.name}"
                imported.append(candidate if candidate in known else base)
        for name in imported:
            if (name == "assay" or name.startswith("assay.")) and name != importer:
                found.add((importer, name))
    return found


def import_edges() -> tuple[set[str], set[tuple[str, str]]]:
    paths = _module_paths()
    known = set(paths)
    edges: set[tuple[str, str]] = set()
    for name, path in paths.items():
        edges |= edges_of(name, path.read_text(encoding="utf-8"), path.name == "__init__.py", known)
    return known, edges


def test_real_tree_has_no_boundary_violation():
    modules, edges = import_edges()
    expected = {module_name(p) for p in sorted((PROJECT_ROOT / "src" / "assay").rglob("*.py"))}
    assert modules and modules == expected
    assert ("assay.cli", "assay.adapters.python") in edges
    assert ("assay.coverage", "assay.coverage_parsers.lcov") in edges
    assert ("assay.mutation_parsers", "assay.errors") in edges
    violations = sorted(f"{a} -> {b}" for a, b in edges if not allowed(a, b))
    assert not violations, "component boundary violations:\n" + "\n".join(violations)


_MUTATION_MODULE = "assay.mutation"


def _runtime_mutation_imports(tree: ast.Module) -> list[str]:
    """Return every runtime (non-``TYPE_CHECKING``) reference to ``assay.mutation``.

    Covers ``import assay.mutation``, ``from assay import mutation``,
    ``from assay.mutation import X``, ``from . import mutation``,
    ``from .mutation import X``, and a constant argument to
    ``importlib.import_module`` (absolute, or ``".mutation"`` unless a constant
    package other than ``assay`` is given) or ``__import__``. Level-1 relative
    imports are assay's because the walked module sits in the package root.
    A module of the same name outside assay is not reported.
    """
    annotation_nodes: set[ast.AST] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "TYPE_CHECKING"
        ):
            for statement in node.body:
                annotation_nodes.update(ast.walk(statement))

    mutation_imports: list[str] = []
    for node in ast.walk(tree):
        if node in annotation_nodes:
            continue
        if isinstance(node, ast.Import):
            mutation_imports.extend(
                alias.name for alias in node.names if alias.name == _MUTATION_MODULE
            )
        elif isinstance(node, ast.ImportFrom):
            origin = (node.level, node.module)
            written = "." * node.level + (node.module or "")
            if origin in {(0, _MUTATION_MODULE), (1, "mutation")}:
                mutation_imports.append(written)
            elif origin in {(0, "assay"), (1, None)} and any(
                alias.name == "mutation" for alias in node.names
            ):
                mutation_imports.append(f"from {written} import mutation")
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else None
            if isinstance(node.func, ast.Name):
                name = node.func.id
            if name not in {"import_module", "__import__"} or not node.args:
                continue
            argument = node.args[0]
            if not isinstance(argument, ast.Constant):
                continue
            if argument.value == _MUTATION_MODULE:
                mutation_imports.append(f"{name}({argument.value!r})")
            elif name == "import_module" and argument.value == ".mutation":
                package = (
                    node.args[1]
                    if len(node.args) > 1
                    else next(
                        (k.value for k in node.keywords if k.arg == "package"), None
                    )
                )
                if not (isinstance(package, ast.Constant) and package.value != "assay"):
                    mutation_imports.append(f"import_module({argument.value!r})")

    return mutation_imports


def test_mutation_store_imports_mutation_only_for_annotations():
    tree = ast.parse((PACKAGE_DIR / "mutation_store.py").read_text(encoding="utf-8"))
    assert _runtime_mutation_imports(tree) == []


def test_mutation_store_import_contract_catches_every_import_form():
    reported_forms = {
        "from assay import mutation": "from assay import mutation\n",
        "importlib.import_module": (
            "import importlib\n"
            "MUTATION = importlib.import_module(\"assay.mutation\")\n"
        ),
        "import assay.mutation": "import assay.mutation\n",
        "from assay.mutation import X": "from assay.mutation import X\n",
        "from . import mutation": "from . import mutation\n",
        "from .mutation import X": "from .mutation import X\n",
        "__import__": "__import__(\"assay.mutation\")\n",
        "import_module relative": "import_module(\".mutation\", \"assay\")\n",
        "import_module package keyword": (
            "import_module(\".mutation\", package=\"assay\")\n"
        ),
        "import_module __package__": "import_module(\".mutation\", __package__)\n",
    }
    for label, source in reported_forms.items():
        found = _runtime_mutation_imports(ast.parse(source))
        assert found, f"helper missed the {label} import form"

    annotation_only = (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from assay import mutation\n"
        "    import importlib\n"
        "    M = importlib.import_module(\"assay.mutation\")\n"
    )
    assert _runtime_mutation_imports(ast.parse(annotation_only)) == []

    not_assays = (
        "import mutation",
        "from mutation import X",
        "from other import mutation",
        "from other.mutation import X",
        "from .. import mutation",
        "import_module(\"mutation\")",
        "import_module(\".mutation\", \"other\")",
        "import_module(\".mutation\", package=\"other\")",
        "__import__(\"mutation\")",
    )
    for source in not_assays:
        assert _runtime_mutation_imports(ast.parse(source)) == [], source


def test_allowed_refuses_and_accepts_the_documented_edges():
    refused = [
        ("assay.runner", "assay.adapters.python"),
        ("assay.adapters.go", "assay.adapters.python"),
        ("assay.coverage_parsers.lcov", "assay.runner"),
        ("assay.evaluate", "assay.coverage_parsers.lcov"),
        ("assay.verdict", "assay.cli"),  # core must not import the composition root
        ("assay.adapters.sql", "assay.config"),
        ("assay.adapters.go", "assay.runner"),
    ]
    accepted = [
        ("assay.coverage", "assay.coverage_parsers.lcov"),
        ("assay.adapters.go", "assay.adapters.go_modfile"),
        ("assay.adapters.rust", "assay.coverage_parsers.rust_lcov"),
        (
            "assay.result_reports.cargo_mutants_outcomes",
            "assay.mutation_parsers.cargo_mutants_outcomes",
        ),
        ("assay.adapters.go", "assay.records"),
        ("assay.adapters.go_stmtpos", "assay.redaction"),
        ("assay.coverage_parsers.lcov", "assay.guards"),
    ]
    assert [edge for edge in refused if allowed(*edge)] == []
    assert [edge for edge in accepted if not allowed(*edge)] == []


def test_edge_walk_sees_type_checking_and_function_level_relative_imports():
    known = set(_module_paths())
    source = (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from assay.runner import X\n"
        "def f():\n"
        "    from ..adapters import python\n"
    )
    assert edges_of("assay.coverage_parsers.fake", source, False, known) == {
        ("assay.coverage_parsers.fake", "assay.runner"),
        ("assay.coverage_parsers.fake", "assay.adapters.python"),
    }
    assert edges_of("assay.adapters", "from .base import LanguageAdapter\n", True, known) == {
        ("assay.adapters", "assay.adapters.base")
    }


PARSER_PACKAGES = ("coverage_parsers", "mutation_parsers", "result_reports")


def unmapped_modules(paths: dict[str, Path]) -> list[str]:
    """Modules under adapters/ or a parser package that component() files under core by default."""
    bad = []
    for name, path in paths.items():
        rel = path.relative_to(PACKAGE_DIR)
        if rel.parts[0] == "adapters" and rel.name not in ("__init__.py", "base.py"):
            if not component(name).startswith("adapter."):
                bad.append(name)
        elif rel.parts[0] in PARSER_PACKAGES and not component(name).startswith("parsers."):
            bad.append(name)
    return sorted(bad)


def test_no_adapter_or_parser_module_falls_into_core_by_default():
    assert unmapped_modules(_module_paths()) == []
    synthetic = {"assay.adapters.ruby": PACKAGE_DIR / "adapters" / "ruby.py"}
    assert unmapped_modules(synthetic) == ["assay.adapters.ruby"]


# --------------------------------------------------------------------------
# Part 2: test-directory layout
# --------------------------------------------------------------------------

EXCEPTIONS = {
    "test_evaluate_javascript_end_to_end.py": "parsers/coverage",
}  # this test imports the Istanbul parser signature
LANGS = ("python", "javascript", "go", "sql", "rust")


def expected_dir(name: str) -> str:
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    words = name[len("test_") : -len(".py")].split("_")
    if words[0] == "adapters" and words[1] in LANGS:
        return f"adapters/{words[1]}"
    if words[0] == "coverage":
        return "parsers/coverage"
    if name in (
        "test_mutation_format_registry.py",
        "test_mutation_report_json_parser.py",
        "test_cargo_mutants_outcomes_parser.py",
        "test_cargo_mutants_outcomes_binding.py",
    ):
        return "parsers/mutation"
    if words[:2] in (["result", "report"], ["result", "reports"]):
        return "parsers/result_reports"
    for lang in LANGS:
        if lang in words:
            return f"adapters/{lang}"
    return "core"


def _tests_files() -> list[Path]:
    """Every file under tests/ relative to it, minus fixtures/ (data, not tests)."""
    return sorted(
        p.relative_to(TESTS_ROOT)
        for p in TESTS_ROOT.rglob("*")
        if p.is_file() and p.relative_to(TESTS_ROOT).parts[0] != "fixtures" and "__pycache__" not in p.parts
    )


def misplaced(rel_paths: list[Path]) -> list[str]:
    bad = []
    for rel in rel_paths:
        if rel.name.startswith("test_") and rel.suffix == ".py":
            want = expected_dir(rel.name)
            if rel.parent.as_posix() != (want or "."):
                bad.append(f"{rel.as_posix()} should be in tests/{want}".rstrip("/"))
    return bad


def test_every_test_file_is_in_its_component_folder():
    assert misplaced(_tests_files()) == []


def test_test_basenames_are_unique_and_no_extra_packages_or_conftests():
    files = _tests_files()
    names = [p.name for p in files if p.name.startswith("test_") and p.suffix == ".py"]
    assert names and len(names) == len(set(names))
    assert [p.as_posix() for p in files if p.name == "__init__.py"] == []
    assert [p.as_posix() for p in files if p.name == "conftest.py" and p.parent != Path(".")] == []


def test_misplaced_test_file_is_reported():
    assert misplaced([Path("test_cli_run.py")]) == ["test_cli_run.py should be in tests/core"]
    assert misplaced([Path("core/test_cli_run.py"), Path("conftest.py")]) == []


def test_expected_dir_table():
    table = {
        "test_adapters_go_x.py": "adapters/go",
        "test_coverage_lcov_x.py": "parsers/coverage",
        "test_mutation_format_registry.py": "parsers/mutation",
        "test_result_reports_x.py": "parsers/result_reports",
        "test_runner_sql_x.py": "adapters/sql",
        "test_evaluate_javascript_end_to_end.py": "parsers/coverage",
        "test_self_lane.py": "core",
        "test_cli_run.py": "core",
    }
    assert {name: expected_dir(name) for name in table} == table


def suffix_style_test_files(rel_paths: list[Path]) -> list[str]:
    """pytest also collects `*_test.py`; the layout rule is written for `test_*.py` only."""
    return [p.as_posix() for p in rel_paths if p.suffix == ".py" and p.name.endswith("_test.py")]


def test_no_suffix_style_test_files():
    assert suffix_style_test_files(_tests_files()) == []
    assert suffix_style_test_files([Path("escape_test.py")]) == ["escape_test.py"]


def cross_folder_test_imports(sources: dict[Path, str]) -> list[str]:
    """`from test_x import ...` resolves only when test_x's folder is on sys.path (pytest's prepend
    import mode inserts each collected file's folder), so it passes in a full run and fails in a
    one-folder run unless both files share a folder."""
    folder_of = {rel.stem: rel.parent for rel in sources}
    bad = []
    for rel, source in sorted(sources.items()):
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                if name.startswith("test_") and folder_of.get(name) != rel.parent:
                    bad.append(f"{rel.as_posix()} imports {name}")
    return bad


def test_test_modules_import_only_test_modules_in_their_own_folder():
    files = [p for p in _tests_files() if p.name.startswith("test_") and p.suffix == ".py"]
    assert cross_folder_test_imports({p: (TESTS_ROOT / p).read_text(encoding="utf-8") for p in files}) == []
    synthetic = {
        Path("adapters/javascript/test_javascript_x.py"): "def test_a():\n    from test_coverage_y import z\n",
        Path("parsers/coverage/test_coverage_y.py"): "z = 1\n",
    }
    assert cross_folder_test_imports(synthetic) == ["adapters/javascript/test_javascript_x.py imports test_coverage_y"]


# --------------------------------------------------------------------------
# Part 3: the one lazy seam to the analysis package (A-478)
# --------------------------------------------------------------------------


def analysis_import_sites(source: str) -> list[str | None]:
    """The enclosing ``FunctionDef`` name (``None`` at module level) of every import of ``assay_analysis``."""
    hits: list[str | None] = []

    def visit(node: ast.AST, enclosing: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            enclosing = node.name
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        else:
            names = []
        hits.extend(enclosing for name in names if name == "assay_analysis" or name.startswith("assay_analysis."))
        for child in ast.iter_child_nodes(node):
            visit(child, enclosing)

    visit(ast.parse(source), None)
    return hits


def test_only_cli_analysis_seam_imports_assay_analysis():
    hits = [
        (path.relative_to(PROJECT_ROOT).as_posix(), site)
        for path in sorted(PACKAGE_DIR.rglob("*.py"))
        for site in analysis_import_sites(path.read_text(encoding="utf-8"))
    ]
    assert hits == [("src/assay/cli.py", "_analysis_cli")]


def test_analysis_import_checker_refuses_a_module_level_import():
    assert analysis_import_sites("import assay_analysis.cli\n") == [None]
    assert analysis_import_sites("from assay_analysis import cli\n") == [None]
    assert analysis_import_sites("def f():\n    from assay_analysis.cli import main\n") == ["f"]
    assert analysis_import_sites("import assay_analysis_other\nimport json\n") == []


# --------------------------------------------------------------------------
# Part 4: judge/tooling separation (B123, A-476)
# --------------------------------------------------------------------------
# The B105 lanes collect `tests/` only, so a judge test must not need anything
# that lives in `gate/tests`: not its modules, not the wheel-building
# `standalone` fixture, not the helpers that moved to `gate/tests/support.py`.
# `--collect-only` cannot see a missing fixture, so this walks the source.

TOOLING_ONLY_NAMES = frozenset({"Standalone", "_clean_env", "_build_backend_home", "requires_parent_repository"})


def separation_violations(source: str) -> list[str]:
    """What in one judge test module reaches into the tooling tree."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend(f"import {a.name}" for a in node.names if a.name == "gate" or a.name.startswith("gate."))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level == 0 and (module == "gate" or module.startswith("gate.")):
                found.append(f"from {module} import ...")
            if node.level == 0 and module == "conftest":
                found.extend(f"from conftest import {a.name}" for a in node.names if a.name in TOOLING_ONLY_NAMES)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
            found.extend(f"parameter standalone of {node.name}" for a in every if a.arg == "standalone")
    return found


def test_no_judge_test_reaches_into_the_tooling_tree():
    bad = {}
    for path in sorted(TESTS_ROOT.rglob("test_*.py")):
        rel = path.relative_to(TESTS_ROOT)
        if rel.parts[0] == "fixtures":
            continue
        found = separation_violations(path.read_text(encoding="utf-8"))
        if found:
            bad[rel.as_posix()] = found
    assert bad == {}


def test_the_separation_check_names_each_kind_of_violation():
    assert separation_violations("def test_x(standalone):\n    assert standalone\n") == [
        "parameter standalone of test_x"
    ]
    assert separation_violations("import gate.tests.support\nfrom gate.tests import support\n") == [
        "import gate.tests.support",
        "from gate.tests import ...",
    ]
    assert separation_violations("from conftest import Standalone, GitRepo, _clean_env\n") == [
        "from conftest import Standalone",
        "from conftest import _clean_env",
    ]
    assert separation_violations("def test_y(*, standalone=None): pass\n") == ["parameter standalone of test_y"]
    assert separation_violations("from conftest import GitRepo\nimport gated\n") == []


def test_the_tests_root_holds_only_conftest_and_fixtures():
    """CD23 (amended): besides the component folders, ``conftest.py`` and
    ``fixtures/``, the root may hold only ``__init__``-free ``*_support.py``
    helper modules shared across component folders (W6's scanner guards);
    never a test module."""
    entries = sorted(p.name for p in TESTS_ROOT.iterdir() if p.name != "__pycache__" and not p.name.startswith("."))
    support = [name for name in entries if re.fullmatch(r"(?!test_)[a-z0-9_]+_support\.py", name)]
    assert [name for name in entries if name not in support] == ["adapters", "conftest.py", "core", "fixtures", "parsers"]
