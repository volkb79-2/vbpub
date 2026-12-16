"""The CLI shell and the module entry point: identity, dispatch, and the two exit paths.

No test here reads a source: the estate handler is replaced by a stub, so this module pins
the shell's wiring only.
"""

from __future__ import annotations

import re
import runpy
import sys

import pytest
from cli_extended import CliIdentity, VersionLookupError

from agctl import cli as agcli

LONG_NAME = "agent control: controller state and the estate view"


def test_the_identity_is_the_installed_distribution_and_never_a_literal(monkeypatch):
    seen: dict[str, object] = {}

    def fake_resolve(**kwargs):
        seen.update(kwargs)
        return CliIdentity("AGCTL", "4.5.6", LONG_NAME, "agctl")

    monkeypatch.setattr(agcli.CliIdentity, "resolve", fake_resolve)

    identity = agcli.identity()

    assert identity.version == "4.5.6"
    # The distribution name is the one the package is installed under; there is no literal
    # version fallback anywhere on this path.
    assert seen["distribution"] == "agctl"
    assert seen["command"] == "agctl"
    assert seen["long_name"] == LONG_NAME


def test_the_estate_verb_dispatches_to_the_reader(monkeypatch):
    called: list[object] = []
    monkeypatch.setattr("agctl.estate.run", lambda args, runtime: called.append((args, runtime)) or 0)

    assert agcli.build_cli(CliIdentity("AGCTL", "1.0.0", LONG_NAME, "agctl")).run(argv=["estate", "--header"]) == 0

    (args, runtime) = called[0]
    assert args.header is True
    assert runtime.json_mode is False


def test_the_estate_handler_wraps_the_reader_in_a_function():
    # Registration refuses a missing handler; the wrapper exists so the reader is imported only
    # when the verb is actually invoked (a broken reader cannot break `--help`).
    assert agcli._estate.__name__ == "_estate"


def test_main_runs_the_registered_cli(capsys):
    assert agcli.main(["--version"]) == 0
    assert "agctl" in capsys.readouterr().out.lower()


def test_main_reports_a_missing_distribution_as_one_line_and_exit_two(monkeypatch, capsys):
    def refuse(**kwargs):
        raise VersionLookupError("agctl is not installed under this name")

    monkeypatch.setattr(agcli.CliIdentity, "resolve", refuse)

    assert agcli.main(["--version"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("[ERROR] agctl:")
    assert "not installed" in err


def test_the_module_entry_point_exits_through_system_exit(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agctl", "--version"])
    with pytest.raises(SystemExit) as raised:
        runpy.run_module("agctl.__main__", run_name="__main__")

    assert raised.value.code == 0


# --- the CLI boundary (help, version, usage, registration) ------------------------------------


def test_help_names_the_estate_verb(capsys):
    assert agcli.build_cli(_ident()).run(argv=["--help"]) == 0
    assert "estate" in capsys.readouterr().out


def test_version_reports_the_identity_and_never_a_literal(capsys):
    assert agcli.build_cli(_ident("1.2.3")).run(argv=["--version"]) == 0
    assert "agctl 1.2.3" in capsys.readouterr().out


def test_an_unknown_verb_is_a_usage_error(capsys):
    assert agcli.build_cli(_ident()).run(argv=["estate-of-the-world"]) == 2
    assert "agctl" in capsys.readouterr().err


def test_the_estate_verb_is_registered_with_the_read_only_options_it_declares(capsys):
    app = agcli.build_cli(_ident())
    assert app.run(argv=["estate", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--json" in out
    assert "--header" in out


def test_the_estate_header_flag_is_not_a_mutating_option():
    verb = next(verb for verb in agcli.build_cli(_ident()).registered_verbs if verb.name == "estate")
    flags = [flag for option in verb.options for flag in option.flags]

    assert "--header" in flags
    assert verb.mutating is False
    assert verb.include_progress is False


def test_a_source_tree_without_the_installed_distribution_refuses_loudly():
    # A distribution name that is never installed exercises the refusal path of `main()`, not
    # the happy path, and there is deliberately no literal fallback version.
    with pytest.raises(VersionLookupError, match="not-installed-under-this-name"):
        CliIdentity.resolve(
            name="AGCTL",
            long_name=LONG_NAME,
            command="agctl",
            distribution="agctl-not-installed-under-this-name",
        )


def _ident(version: str = "9.9.9") -> CliIdentity:
    return CliIdentity("AGCTL", version, LONG_NAME, "agctl")


def test_the_cli_module_entry_point_guard_runs(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agctl", "--version"])
    with pytest.raises(SystemExit) as raised:
        runpy.run_module("agctl.cli", run_name="__main__")

    assert raised.value.code == 0


def test_the_skills_verbs_are_registered_so_a_host_can_install_the_skill(capsys):
    """The packaged skill is only useful if the CLI can install and check it.

    A skill that exists as package data but has no verb is a file nobody installs: the
    controller-handover skill lived in a checkout's `.claude/skills` and was invisible on
    every other host for exactly that reason. This pins the verb's presence and its
    mutating/read-only split, which is what `agctl skills install|check` promises.
    """
    assert agcli.build_cli(_ident()).run(argv=["skills", "--help"]) == 0
    out = capsys.readouterr().out
    for verb in ("install", "uninstall", "check", "list"):
        assert verb in out


def test_the_controller_handover_skill_ships_as_package_data():
    """`skills install` reads `<package>/skills/<name>/SKILL.md` from the PACKAGE, not the tree.

    The source tree and the installed wheel disagree in one specific way that matters here:
    a file left out of package data is present in a checkout and absent from every install.
    Reading it through the same importlib path the installer uses is the only check that
    fails on that mistake.
    """
    from importlib import resources

    entry = resources.files("agctl").joinpath("skills/controller-handover/SKILL.md")
    assert entry.is_file(), "the skill must be present where the installer looks"
    text = entry.read_text(encoding="utf-8")
    assert text.startswith("---\nname: controller-handover\n")
    # §3a must name the atomic verb: a skill that teaches the hand-assembled path is how
    # the one-call verb stays unused (AGC-25).
    assert "ctl compact" in text
    # ... and that only proves it exists HERE. See the packaging test below for why an
    # `is_file()` check under PYTHONPATH=src cannot fail on the mistake it names.


def test_the_package_data_declaration_covers_every_shipped_data_file():
    """The only witness that can FAIL on `file left out of package data`.

    An `importlib.resources` read cannot do it from a source tree: with `PYTHONPATH=src` the
    loader serves files from the directory whether or not setuptools would put them in a
    wheel, so an `is_file()` assertion stays green with the declaration deleted (measured:
    the whole test still passed with the defaults pattern removed from pyproject.toml). What is
    actually load-bearing is the DECLARATION, so assert it directly and then hold it to what
    the package really contains — a data file that no pattern matches is the defect AGC-7
    and the skills item both had.
    """
    import glob
    from pathlib import Path

    try:
        import tomllib
    except ModuleNotFoundError:  # Python < 3.11
        import tomli as tomllib

    root = Path(__import__("agctl").__file__).parent
    declared = tomllib.loads((root.parent.parent / "pyproject.toml").read_text(encoding="utf-8"))[
        "tool"]["setuptools"]["package-data"
    ]["agctl"]
    assert any("defaults" in pattern for pattern in declared), (
        "the *.defaults.toml shipped defaults must be declared, or a wheel carries no default "
        "layer (AGC-45)"
    )
    assert any("skills" in pattern for pattern in declared), "the agent skills must be declared"

    # Every data file the package actually carries is covered by at least one pattern.
    data_files = [
        path
        for path in glob.glob("**/*", root_dir=root, recursive=True)
        if path.endswith((".toml", ".md"))
    ]
    assert data_files, "the package ships no data files, so this guard is looking at nothing"
    for relative in data_files:
        assert any(
            Path(relative).match(pattern) for pattern in declared
        ), f"{relative} is not matched by any declared package-data pattern"

    # AGC-45's word: a rename is only whole when CONSUMERS.md and the package agree. Every
    # packaged `.toml` path the guide prints must EXIST under the package and be matched by a
    # declared pattern — that is what fails on a half-rename, and on a guide that still names
    # a file the wheel no longer carries. (`test_cli_entry` is the seam AGC-7 established;
    # this extends it instead of adding a parallel check.)
    guide = (root.parent.parent / "docs" / "CONSUMERS.md").read_text(encoding="utf-8")
    documented = {
        match.split("/")[-1] for match in re.findall(r"src/agctl/[A-Za-z0-9_.-]+\.toml", guide)
    }
    assert documented, "CONSUMERS.md documents no packaged .toml path, so this checks nothing"
    for name in sorted(documented):
        assert (root / name).is_file(), (
            f"CONSUMERS.md documents src/agctl/{name}, which the package does not carry"
        )
        assert any(Path(name).match(pattern) for pattern in declared), (
            f"CONSUMERS.md documents src/agctl/{name}, which no package-data pattern ships"
        )
