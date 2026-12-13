"""The release contract in cmru.toml publishes the wheel that the build actually produces.

test-policy-v0.1.0 failed at its push step: the tag prefix is `test-policy` but the
distribution is `estate-test-policy`, and `cmru handler wheel-publish` without `--glob`
defaults to `<prefix with - as _>-*.whl`, which matched nothing in dist/. The dry run
did not catch it (cmru KI-201).
"""

import fnmatch
import re
import tomllib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def wheel_filename(project: Path = PROJECT) -> str:
    """The file name the build produces, per the wheel spec's distribution-name escaping."""
    name = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    return re.sub(r"[-_.]+", "_", name).lower() + "-0.1.0-py3-none-any.whl"


def publish_glob(project: Path = PROJECT) -> str | None:
    """The explicit glob of the one wheel-publish command."""
    config = tomllib.loads((project / "cmru.toml").read_text(encoding="utf-8"))
    argvs = [
        command["argv"]
        for step in config["steps"].values()
        for command in step.get("commands", [])
        if command["argv"][:3] == ["cmru", "handler", "wheel-publish"]
    ]
    assert len(argvs) == 1, argvs
    argv = argvs[0]
    if "--glob" not in argv:
        return None
    index = argv.index("--glob") + 1
    return argv[index] if index < len(argv) else None


def publish_selector(project: Path = PROJECT) -> str:
    """The explicit glob, or the distribution-derived default when --glob is absent."""
    explicit = publish_glob(project)
    if explicit is not None:
        return explicit
    name = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]["name"]
    return re.sub(r"[-_.]+", "_", name).lower() + "-*.whl"


def test_explicit_publish_glob_matches_the_built_wheel():
    pattern = publish_glob(PROJECT)
    assert isinstance(pattern, str)
    assert fnmatch.fnmatch(wheel_filename(), pattern), (wheel_filename(), pattern)


def test_absent_publish_glob_derives_the_distribution_selector(tmp_path):
    project = tmp_path / "test-policy"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        '[project]\nname = "estate-test-policy"\n',
        encoding="utf-8",
    )
    (project / "cmru.toml").write_text(
        '[steps.push]\n'
        'commands = [{ argv = ["cmru", "handler", "wheel-publish", '
        '"--prefix", "test-policy", "--cwd", "."] }]\n',
        encoding="utf-8",
    )

    assert publish_glob(project) is None
    pattern = publish_selector(project)
    assert pattern == "estate_test_policy-*.whl"
    assert fnmatch.fnmatch(wheel_filename(project), pattern), (wheel_filename(project), pattern)


def test_publish_selector_does_not_match_another_distribution():
    pattern = publish_selector()
    assert not fnmatch.fnmatch("test_policy-0.1.0-py3-none-any.whl", pattern)
