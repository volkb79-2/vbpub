"""CIU-254 — a VENDORED ciu finds its OWN project root.

The consumer frame is a real, measured one (wp-aio v0.1.0, installed by ``get.py``
plus the bundle's installer adapter)::

    <root>/current -> releases/<tag>            (atomic pointer)
    <root>/current/venv/bin/ciu                 the vendored wheel; sys.prefix HERE
    <root>/stack/                               THE CIU ROOT
    <root>/stack/ciu.global.defaults.toml.j2    the root marker
    <root>/stack/ciu                            installer stub: exec <root>/current/venv/bin/ciu "$@"

The marker sits at ``<root>/stack``, a SIBLING of ``current``: NO ancestor of
``sys.prefix`` holds it, so the S1.1 upward walk cannot ever succeed and the
documented command (``<root>/bin/wp-aio init``, no ``cd``) refused
``[no-ciu-root]``. ``_assert_marker_is_off_the_venv_ancestor_chain`` re-asserts
that geometry in every vendored fixture, so this file cannot silently pass on a
shape the walk could have solved (the trap the entry names).

S1.1 now reads: explicit ``--root-folder`` > vendored anchor > upward walk >
refusal. The anchor is either the opt-in naming marker ``<venv>/.ciu-root``
(there is NO in-tree writer for it yet — an installer opts in by writing one line)
or a derivation from ``sys.prefix``: an installer-layout install root (an atomic
``current`` pointer or ``state.json`` beside it) whose unique marker-bearing
immediate child is the CIU root.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_CIU_PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_CIU_PROJECT_ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cli_extended  # noqa: E402  (the console script's own import edge)

import conftest as suite_conftest  # noqa: E402
from ciu import config_constants, deploy, workspace_env as we  # noqa: E402
from ciu.workspace import CiuWorkspaceError, resolve_ciu_root  # noqa: E402

#: ``cli_extended`` lives outside the source tree (it is an installed wheel), and
#: the vendored venv in these fixtures is deliberately NOT a copy of the lane's
#: site-packages, so the child env names its directory explicitly.
_CLI_EXTENDED_SITE = str(Path(cli_extended.__file__).resolve().parents[1])

_RELEASE_NAME = "wp-aio-v0.1.0-39dd01758b95-py314"
_STATE_JSON = (
    '{"schema": 1, "current": {"tag": "wp-aio-v0.1.0", "name": "'
    + _RELEASE_NAME
    + '"}, "previous": null, "history": []}\n'
)

ROOT_GLOBAL = """\
[ciu]
offline = true
require_fqdn = false
require_certs = false
auto_connect_network = false

[deploy]
project_name = "wp-aio"
environment_tag = "$INSTANCE_ID"
network_name = "$DOCKER_NETWORK_INTERNAL"
log_level = "INFO"

[deploy.env.shared]
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$CONTAINER_GID"
DOCKER_GID = "$DOCKER_GID"

[deploy.phases.phase_1]
name = "App"
services = [ { path = ".", name = "app", enabled = true } ]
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
    """A source-mode child env that cannot leak this lane's identity or daemon facts."""
    env = suite_conftest.python_child_env()
    for key in (
        "REPO_ROOT", "PHYSICAL_REPO_ROOT", "DOCKER_GID", "DOCKER_HOST",
        "DOCKER_NETWORK_INTERNAL", "VIRTUAL_ENV", "DEVCONTAINER_NAME", "HOSTNAME",
    ):
        env.pop(key, None)
    entries = [env["PYTHONPATH"], _CLI_EXTENDED_SITE]
    env["PYTHONPATH"] = os.pathsep.join(entry for entry in entries if entry)
    return env


def _write_console_script(venv: Path) -> None:
    """The vendored wheel's console script, run by the venv's OWN interpreter.

    A hand-built venv (``pyvenv.cfg`` + a symlink to this lane's interpreter) is
    what a fixture can honestly vendor: ``sys.prefix`` becomes ``<venv>`` exactly
    as it does for a pip-installed console script, without building a wheel.
    """
    bin_dir = venv / "bin"
    bin_dir.mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text(
        f"home = {sys.base_prefix}\ninclude-system-site-packages = true\n"
        f"version = {sys.version_info.major}.{sys.version_info.minor}\n",
        encoding="utf-8",
    )
    (bin_dir / "python3").symlink_to(Path(sys.executable))
    script = bin_dir / "ciu"
    script.write_text(
        f"#!{bin_dir}/python3\n"
        "import sys\n"
        "from ciu.cli import main\n"
        "sys.exit(main())\n",
        encoding="utf-8",
    )
    script.chmod(0o755)


def _write_stub(root: Path) -> Path:
    """The installer's caller-owned stub: it names the venv, never a project root."""
    stub = root / "stack" / "ciu"
    stub.write_text(
        "#!/bin/sh\n"
        f'# cmru installer stub: runs the ciu pinned by this installation ({root}/current)\n'
        f'exec "{root}/current/venv/bin/ciu" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return stub


def _write_ci_root(directory: Path, *, marker: bool = True) -> Path:
    """The project's own CIU root files (template, stack defaults, compose)."""
    directory.mkdir(parents=True, exist_ok=True)
    if marker:
        (directory / deploy.GLOBAL_CONFIG_DEFAULTS).write_text(ROOT_GLOBAL, encoding="utf-8")
    (directory / deploy.STACK_CONFIG_DEFAULTS).write_text(STACK_DEFAULTS, encoding="utf-8")
    (directory / config_constants.CIU_COMPOSE_TEMPLATE).write_text(STACK_COMPOSE, encoding="utf-8")
    return directory


def _bundled_root(tmp_path: Path) -> tuple[Path, Path, Path]:
    """``(install root, its venv, the CIU root at <root>/stack)`` — the measured shape."""
    root = tmp_path / "wp-aio-instance"
    venv = root / "releases" / _RELEASE_NAME / "venv"
    _write_console_script(venv)
    (root / "current").symlink_to(Path("releases") / _RELEASE_NAME)
    (root / "state.json").write_text(_STATE_JSON, encoding="utf-8")
    stack = _write_ci_root(root / "stack")
    _write_stub(root)
    _assert_marker_is_off_the_venv_ancestor_chain(venv)
    return root, venv, stack


def _plain_venv(tmp_path: Path) -> Path:
    """A PLAIN installed wheel: a venv with no installer layout and no anchor."""
    venv = tmp_path / "plain-site" / "venv"
    _write_console_script(venv)
    return venv


def _assert_marker_is_off_the_venv_ancestor_chain(venv: Path) -> None:
    """The root marker must NOT be reachable by walking up from the vendored venv.

    This is the fixture's own witness: an anchor test whose marker happened to sit
    on an ancestor would pass while the real deployment still refused, because
    today's walk would have found it with no anchor at all.
    """
    chain = [venv, *venv.parents]
    reachable = [str(p) for p in chain if (p / deploy.GLOBAL_CONFIG_DEFAULTS).exists()]
    assert reachable == [], (
        "fixture trap: the marker must not be on the venv's ancestor chain; "
        f"found it at {reachable}"
    )


def _run(env: dict[str, str], cwd: Path, root: Path, *argv: str) -> subprocess.CompletedProcess:
    stub = root / "stack" / "ciu"
    return subprocess.run(
        [str(stub), *argv], cwd=str(cwd), env=env, capture_output=True, text=True,
        timeout=300,
    )


# ---------------------------------------------------------------------------
# Criterion 1 — from outside the root, the vendored stub reaches CIU and exits 0
# ---------------------------------------------------------------------------


def test_criterion1_vendored_stub_resolves_its_own_root_from_any_cwd(tmp_path):
    """``<root>/stack/ciu render`` from a cwd with no root above reaches the root."""
    root, _venv, stack = _bundled_root(tmp_path)
    elsewhere = tmp_path / "elsewhere" / "deeper"
    elsewhere.mkdir(parents=True)
    env = _child_env()

    # The two cwds the consumer reports: the INSTANCE root itself (no `cd`), and
    # a directory nowhere near the tree. ``env generate`` first: a read-only
    # ``render`` legitimately refuses without workspace facts (S3.1c).
    for cwd in (root, elsewhere):
        generated = _run(env, cwd, root, "env", "generate")
        assert generated.returncode == 0, generated.stdout[-2000:] + generated.stderr[-2000:]
        assert (stack / we.ENV_FILE_NAME).is_file(), (
            f"env generate from {cwd} did not land at the CIU root {stack}"
        )
        rendered = _run(env, cwd, root, "render")
        assert rendered.returncode == 0, rendered.stdout[-2000:] + rendered.stderr[-2000:]
        assert (stack / deploy.GLOBAL_CONFIG_RENDERED).is_file(), (
            f"the render from {cwd} did not land at the CIU root {stack}"
        )


def test_criterion1_negative_the_same_command_refuses_without_the_anchor(tmp_path):
    """The SAME command, with the root marker removed, reproduces ``[no-ciu-root]``."""
    root, _venv, stack = _bundled_root(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(parents=True)
    (stack / deploy.GLOBAL_CONFIG_DEFAULTS).unlink()

    refused = _run(_child_env(), elsewhere, root, "render")
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output[-2000:]
    assert "[no-ciu-root]" in output
    assert deploy.GLOBAL_CONFIG_DEFAULTS in output
    assert "--root-folder" in output


# ---------------------------------------------------------------------------
# Criterion 2 — from inside the CIU root the same command still succeeds
# ---------------------------------------------------------------------------


def test_criterion2_inside_the_ci_root_still_succeeds(tmp_path):
    """No regression on the shape that works today: the walk's own answer is kept."""
    root, _venv, stack = _bundled_root(tmp_path)
    env = _child_env()

    generated = _run(env, stack, root, "env", "generate")
    assert generated.returncode == 0, generated.stdout[-2000:] + generated.stderr[-2000:]
    rendered = _run(env, stack, root, "render")
    assert rendered.returncode == 0, rendered.stdout[-2000:] + rendered.stderr[-2000:]
    assert (stack / deploy.GLOBAL_CONFIG_RENDERED).is_file()
    # The anchor must agree with the walk here: one answer, not two.
    assert f"Rendered global config: {stack / deploy.GLOBAL_CONFIG_RENDERED}" in rendered.stdout


# ---------------------------------------------------------------------------
# Criterion 3 — a PLAIN installed ciu is never anchored
# ---------------------------------------------------------------------------


def test_criterion3_plain_install_still_refuses_unchanged(tmp_path, monkeypatch):
    """No vendored marker, no installer layout: today's cwd behaviour, byte for byte."""
    venv = _plain_venv(tmp_path)
    monkeypatch.setattr(sys, "prefix", str(venv))
    # The negative pin of the whole design: an anchor that GUESSES would answer here.
    assert we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS) == (None, None)

    bare = tmp_path / "nowhere" / "at-all"
    bare.mkdir(parents=True)
    refused = subprocess.run(
        [str(venv / "bin" / "ciu"), "render"], cwd=str(bare), env=_child_env(),
        capture_output=True, text=True, timeout=300,
    )
    output = (refused.stdout + refused.stderr).rstrip()
    assert refused.returncode != 0, output[-2000:]
    assert output.endswith(
        f"[no-ciu-root] no CIU root above {bare}; expected "
        f"{deploy.GLOBAL_CONFIG_DEFAULTS}. Use --root-folder PATH for an explicit root."
    ), output[-2000:]
    assert "vendored anchor" not in output, (
        "a ciu with no anchor at all must emit the S1.1 refusal verbatim"
    )


# ---------------------------------------------------------------------------
# Criterion 4 — a stale anchor is INERT, never fatal, and is distinguishable
# ---------------------------------------------------------------------------


def test_criterion4_stale_naming_marker_falls_through_and_is_distinguished(tmp_path):
    """A marker naming a path that is not a CIU root refuses exactly as before."""
    root, venv, _stack = _bundled_root(tmp_path)
    retired = tmp_path / "retired-ciu-root"
    retired.mkdir()
    (venv / we.VENDORED_ROOT_MARKER).write_text(f"{retired}\n", encoding="utf-8")
    env = _child_env()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(parents=True)

    refused = _run(env, elsewhere, root, "render")
    output = refused.stdout + refused.stderr
    assert refused.returncode != 0, output[-2000:]
    assert "[no-ciu-root]" in output
    assert deploy.GLOBAL_CONFIG_DEFAULTS in output
    assert "--root-folder" in output
    # Distinguishable: the refusal says an anchor EXISTS and why it was ignored,
    # so "no root above" and "the anchor is stale" are not one message.
    assert "vendored anchor is present but unusable" in output
    assert str(retired) in output

    # ... and it is inert: the same stale marker cannot break a working cwd.
    inside = _run(env, root / "stack", root, "env", "generate")
    assert inside.returncode == 0, inside.stdout[-2000:] + inside.stderr[-2000:]
    assert (root / "stack" / we.ENV_FILE_NAME).is_file()


# ---------------------------------------------------------------------------
# The CONSUMER of both arms — ``resolve_env_root``, what the product calls
# ---------------------------------------------------------------------------


def test_stale_anchor_appends_its_clause_without_damaging_the_refusal(tmp_path, monkeypatch):
    """The refusal with an anchor PRESENT but unusable, through the resolver.

    ``no_root_refusal_message``'s ``anchor_note`` clause is only reachable through
    ``resolve_env_root``: the helper tests above pin the NOTE, never the appended
    clause nor the base sentence it is appended to. Both halves matter, and the
    second is the NEGATIVE witness — a stale anchor must ADD a clause and never
    replace, truncate or reword the diagnosis an operator reads.
    """
    venv = _plain_venv(tmp_path)
    retired = tmp_path / "retired-ciu-root"
    retired.mkdir()
    (venv / we.VENDORED_ROOT_MARKER).write_text(f"{retired}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(venv))
    # A cwd with no CIU root anywhere above it: the walk cannot answer, so the
    # refusal is the ONLY outcome, and the stale anchor is the only extra fact.
    unrelated = tmp_path / "an-unrelated-cwd"

    with pytest.raises(we.WorkspaceEnvError) as refused:
        we.resolve_env_root(unrelated, None, deploy.GLOBAL_CONFIG_DEFAULTS)
    message = str(refused.value)

    # Half 1: the anchor clause RAN (the line no ``anchor_note=None`` call reaches).
    for fragment in (
        f"names {retired}, which is not a CIU root",
        "A vendored anchor is present but unusable",
        we.VENDORED_ROOT_MARKER,
    ):
        assert re.search(re.escape(fragment), message), (fragment, message)

    # Half 2: the ORIGINAL refusal survives VERBATIM — its prefix, the marker an
    # operator greps for, and the remedy it names — with the clause appended.
    # ``start_dir.resolve()`` is what the message interpolates, so assert on that
    # and not on the raw path (a symlinked TMPDIR would otherwise decide the result).
    base = (
        f"[no-ciu-root] no CIU root above {unrelated.resolve()}; expected "
        f"{deploy.GLOBAL_CONFIG_DEFAULTS}. Use --root-folder PATH for an explicit root."
    )
    assert message.startswith(base), (
        "a stale anchor must not damage the refusal's own sentence"
    )
    assert message.startswith(base + " A vendored anchor is present but unusable"), (
        "the stale clause is APPENDED to the preserved refusal, never substituted"
    )


# ---------------------------------------------------------------------------
# The sibling fact — the anchor reads <root>/stack, never <root>/current
# ---------------------------------------------------------------------------


def test_resolve_ciu_root_also_consults_the_anchor(tmp_path, monkeypatch):
    """The OTHER resolver of the same order (deploy/dev -> render/up/down/status)."""
    root, venv, stack = _bundled_root(tmp_path)
    monkeypatch.setattr(sys, "prefix", str(venv))
    assert resolve_ciu_root(tmp_path / "an-unrelated-cwd") == stack


def test_resolve_env_root_returns_the_anchored_root_not_a_walked_one(tmp_path, monkeypatch):
    """The CONSUMER's anchored return — ``resolve_env_root``, not its helper.

    ``cli.py``/``engine.py``/``deploy.py`` all call this function; the helper tests
    above prove the anchor's arms but never that the anchored root is RETURNED by
    the entry point the product uses. The cwd here answers nothing: it does not
    exist, and no marker sits on its (or the install root's) ancestor chain, so a
    falling-through ``resolve_env_root`` would REFUSE rather than guess.
    """
    _root, venv, stack = _bundled_root(tmp_path)
    unrelated = tmp_path / "an-unrelated-cwd"
    assert not unrelated.exists()

    # The premise, pinned: with the anchor removed, this cwd cannot resolve at all.
    monkeypatch.setattr(sys, "prefix", str(_plain_venv(tmp_path)))
    with pytest.raises(we.WorkspaceEnvError):
        we.resolve_env_root(unrelated, None, deploy.GLOBAL_CONFIG_DEFAULTS)

    # ... so only the vendored anchor can answer, and the consumer must return it.
    monkeypatch.setattr(sys, "prefix", str(venv))
    assert we.resolve_env_root(unrelated, None, deploy.GLOBAL_CONFIG_DEFAULTS) == stack


def test_anchor_resolves_the_unique_marker_child_not_the_current_pointer(tmp_path, monkeypatch):
    """With exactly one marker-bearing child, the anchor IS that child."""
    root, venv, stack = _bundled_root(tmp_path)
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert note is None
    assert anchored == stack
    assert anchored != root
    assert not (root / deploy.GLOBAL_CONFIG_DEFAULTS).exists()
    assert not (root / "current" / deploy.GLOBAL_CONFIG_DEFAULTS).exists()


# ---------------------------------------------------------------------------
# The anchor's own arms (each note is a distinct, reachable state)
# ---------------------------------------------------------------------------


def _install_root(tmp_path: Path) -> tuple[Path, Path]:
    """``(install root, its venv)`` — installer layout, no CIU root yet."""
    root = tmp_path / "bundle"
    venv = root / "releases" / _RELEASE_NAME / "venv"
    venv.mkdir(parents=True)
    (root / "state.json").write_text(_STATE_JSON, encoding="utf-8")
    (root / "current").symlink_to(Path("releases") / _RELEASE_NAME)
    return root, venv


@pytest.mark.parametrize(
    ("content", "expected_note"),
    [
        ("pass", None),
        ("# only a comment\n\n", "names no root"),
        ("releases/relative-root\n", "names the relative path"),
    ],
)
def test_naming_marker_content_states(tmp_path, monkeypatch, content, expected_note):
    root, venv = _install_root(tmp_path)
    real_root = _write_ci_root(root / "stack")
    monkeypatch.setattr(sys, "prefix", str(venv))
    body = content.replace("pass", f"{real_root}\n") if content == "pass" else content
    (venv / we.VENDORED_ROOT_MARKER).write_text(body, encoding="utf-8")
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    if expected_note is None:
        assert (anchored, note) == (real_root, None)
    else:
        assert anchored is None
        assert expected_note in note


def test_naming_marker_naming_a_non_root_is_inert_and_says_why(tmp_path, monkeypatch):
    """The stale arm IN-PROCESS: the gate's coverage counts this branch, the CLI cannot."""
    _root, venv = _install_root(tmp_path)
    retired = tmp_path / "retired-ciu-root"
    retired.mkdir()
    (venv / we.VENDORED_ROOT_MARKER).write_text(f"{retired}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert anchored is None
    assert f"names {retired}, which is not a CIU root" in note


def test_naming_marker_that_is_not_a_regular_file_is_inert(tmp_path, monkeypatch):
    _root, venv = _install_root(tmp_path)
    (venv / we.VENDORED_ROOT_MARKER).mkdir()
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert anchored is None
    assert "is not a regular file" in note


def test_naming_marker_that_is_unreadable_is_inert(tmp_path, monkeypatch):
    _root, venv = _install_root(tmp_path)
    (venv / we.VENDORED_ROOT_MARKER).write_bytes(b"\xff\xfe\x00binary")
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert anchored is None
    assert "unreadable" in note


def test_install_root_that_is_itself_the_ci_root(tmp_path, monkeypatch):
    """A bundle whose CIU project IS its install root needs no child at all."""
    root, venv = _install_root(tmp_path)
    _write_ci_root(root)
    monkeypatch.setattr(sys, "prefix", str(venv))
    assert we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS) == (root, None)


def test_install_root_with_two_ci_roots_is_not_guessed(tmp_path, monkeypatch):
    """An ambiguous install root is inert, and says so: never pick one of two."""
    root, venv = _install_root(tmp_path)
    _write_ci_root(root / "stack")
    _write_ci_root(root / "other")
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert anchored is None
    assert "holds 2 CIU roots" in note


def test_install_root_with_no_ci_root_is_inert(tmp_path, monkeypatch):
    root, venv = _install_root(tmp_path)
    (root / "shared").mkdir()
    monkeypatch.setattr(sys, "prefix", str(venv))
    anchored, note = we.vendored_anchor_root(deploy.GLOBAL_CONFIG_DEFAULTS)
    assert anchored is None
    assert f"the install root {root} holds no CIU root" in note


def test_the_walk_without_an_anchor_is_the_only_other_start(tmp_path):
    """A root ABOVE the caller is still found by the walk when no anchor exists."""
    held = tmp_path / "held-root"
    _write_ci_root(held)
    below = held / "stack-dir" / "deep"
    below.mkdir(parents=True)
    assert resolve_ciu_root(below) == held
    with pytest.raises(CiuWorkspaceError) as refused:
        resolve_ciu_root(tmp_path / "unrooted")
    assert "[no-ciu-root]" in str(refused.value)
