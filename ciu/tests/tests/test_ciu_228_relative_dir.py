"""CIU-228 — how a RELATIVE ``--dir`` resolves, with and without ``--root-folder``.

The entry says `ciu up --dir voice-screen-share/fluxer-server --root-folder
<checkout>` fails ``[no-ciu-root]`` and that "the root and ``--dir`` appear to be
joined twice". **Measured on this checkout:** no join of ``--dir`` and
``--root-folder`` exists anywhere in ``ciu/src/ciu`` — the flag is a root
selector, never a base for the stack path — so the S1.1 rule was simply
undefined. The one real ambiguity was WHERE a relative ``--dir`` gets its base:
resolved once against the invocation's cwd, or re-resolved after
``main_execution`` chdirs into the stack (which would name ``<stack>/<stack>``).

S1.1 now states the rule (see ``docs/SPEC.md``): a relative ``--dir`` resolves
against the invocation's cwd, ONCE, like every other path argument, and it is
never interpreted against ``--root-folder``. ``engine._invocation_path`` is that
one resolution site; these tests pin the rule at the unit and the CLI level.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_CIU_PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_CIU_PROJECT_ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import conftest as suite_conftest  # noqa: E402
from ciu import config_constants, deploy, engine  # noqa: E402

ROOT_GLOBAL = """\
[ciu]
offline = true
require_fqdn = false
require_certs = false
auto_connect_network = false

[deploy]
project_name = "ciu228"
environment_tag = "$INSTANCE_ID"
network_name = "$DOCKER_NETWORK_INTERNAL"
log_level = "INFO"

[deploy.env.shared]
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$CONTAINER_GID"
DOCKER_GID = "$DOCKER_GID"

[deploy.phases.phase_1]
name = "App"
services = [ { path = "apps/one", name = "app", enabled = true } ]
"""

STACK_DEFAULTS = """\
[app]
name = "app"
image = "alpine:3"

[app.ports]
http = "8080:80"
"""

STACK_COMPOSE = """\
services:
  app:
    image: {{ app.image }}
"""


def _child_env() -> dict[str, str]:
    env = suite_conftest.python_child_env()
    for key in (
        "REPO_ROOT", "PHYSICAL_REPO_ROOT", "DOCKER_GID", "DOCKER_HOST",
        "DOCKER_NETWORK_INTERNAL", "VIRTUAL_ENV", "DEVCONTAINER_NAME", "HOSTNAME",
    ):
        env.pop(key, None)
    return env


def _root(tmp_path: Path) -> tuple[Path, Path]:
    """``(CIU root, its one stack)`` — offline, so a render needs no daemon."""
    root = tmp_path / "checkout"
    stack = root / "apps" / "one"
    stack.mkdir(parents=True)
    (root / deploy.GLOBAL_CONFIG_DEFAULTS).write_text(ROOT_GLOBAL, encoding="utf-8")
    (stack / deploy.STACK_CONFIG_DEFAULTS).write_text(STACK_DEFAULTS, encoding="utf-8")
    (stack / config_constants.CIU_COMPOSE_TEMPLATE).write_text(STACK_COMPOSE, encoding="utf-8")
    generated = _ciu(root, "env", "generate")
    assert generated.returncode == 0, generated.stdout[-2000:] + generated.stderr[-2000:]
    return root, stack


def _ciu(cwd: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "ciu", *argv], cwd=str(cwd), env=_child_env(),
        capture_output=True, text=True, timeout=300,
    )


def _render_toml(cwd: Path, *argv: str) -> subprocess.CompletedProcess:
    """``up --render-toml``: selects and renders ONE stack, no Docker, no start."""
    return _ciu(cwd, "up", *argv, "--render-toml")


# ---------------------------------------------------------------------------
# The rule itself: resolved ONCE, against the invocation's cwd
# ---------------------------------------------------------------------------


def test_relative_dir_is_resolved_against_the_cwd_at_parse_time(tmp_path, monkeypatch):
    """The single resolution site: a relative ``--dir`` becomes absolute there."""
    root, _stack = _root(tmp_path)
    monkeypatch.chdir(root)
    parsed = engine.parse_arguments(["--dir", "apps/one"])
    assert parsed.dir == (root / "apps" / "one").resolve()
    assert parsed.dir.is_absolute(), (
        "a relative --dir left relative is resolved again by every later reader, "
        "and main_execution chdirs into the stack first"
    )


# ---------------------------------------------------------------------------
# With and without --root-folder, from the root and from a subdirectory
# ---------------------------------------------------------------------------


def test_relative_dir_without_root_folder_selects_the_named_stack(tmp_path):
    root, stack = _root(tmp_path)
    rendered = _render_toml(root, "--dir", "apps/one")
    assert rendered.returncode == 0, rendered.stdout[-2000:] + rendered.stderr[-2000:]
    assert (stack / deploy.STACK_CONFIG_RENDERED).is_file(), (
        "the render must land in the stack the operator named, not the root"
    )


def test_relative_dir_upwards_from_a_subdirectory_selects_the_same_stack(tmp_path):
    root, stack = _root(tmp_path)
    sub = root / "sub"
    sub.mkdir()
    rendered = _render_toml(sub, "--dir", "../apps/one")
    assert rendered.returncode == 0, rendered.stdout[-2000:] + rendered.stderr[-2000:]
    assert (stack / deploy.STACK_CONFIG_RENDERED).is_file()


def test_relative_dir_with_root_folder_still_resolves_against_the_cwd(tmp_path):
    """``--root-folder`` selects the ROOT; it is never a base for ``--dir``."""
    root, stack = _root(tmp_path)
    sub = root / "sub"
    sub.mkdir()

    # The root-relative spelling is NOT reinterpreted: from `sub` it names
    # `sub/apps/one`, which does not exist, and the refusal says so.
    wrong = _render_toml(sub, "--dir", "apps/one", "--root-folder", str(root))
    output = wrong.stdout + wrong.stderr
    assert wrong.returncode != 0, output[-2000:]
    assert str(sub / "apps" / "one") in output, (
        f"--dir was reinterpreted against --root-folder; output: {output[-2000:]}"
    )
    assert str(root / "apps" / "one") not in output.replace(str(sub / "apps" / "one"), "")

    # The cwd-relative spelling from the root itself works with the flag too.
    rendered = _render_toml(root, "--dir", "apps/one", "--root-folder", str(root))
    assert rendered.returncode == 0, rendered.stdout[-2000:] + rendered.stderr[-2000:]
    assert (stack / deploy.STACK_CONFIG_RENDERED).is_file()
