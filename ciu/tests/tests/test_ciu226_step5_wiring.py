"""CIU-226 -- engine Step-5 wiring of ``[<root>.required_hooks]`` (S9.1a).

`config_model.validate_required_hooks` is CALLED from `engine.main_execution`'s
Step 5, beside CIU-215's table, so a malformed declaration refuses a real
prepare on every checkout -- not only `ciu check`'s static stages. The
check-side and three-direction witnesses live in
`tests/tests/test_ciu226_required_hooks.py`; this module is the engine arm, and
it runs the REAL pipeline (`engine.prepare_stack` -> `main_execution`) against
a tiny on-disk repository rather than calling the validator directly.

What each arm pins:

* a VALID declaration passes Step 5, and the pre_secrets hook it names is the
  one the run actually declares (so the passing arm is not passing because
  nothing was declared);
* an unknown hook point, a duplicate name within one point, and a non-list
  value each REFUSE at Step-5 time with the `[S9.1a]` tag -- the tag is
  asserted so the test cannot pass on some other refusal;
* ABSENT and `{}` are both no-ops. A shape check that refused an empty table
  would break every existing project, so these two directions are pinned here
  and not left to the gate's coverage floor.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import engine  # noqa: E402

GLOBAL_DEFAULTS = """\
[ciu]
require_fqdn = false
require_certs = false
auto_connect_network = false

[deploy]
project_name = "ciu226-wiring"
environment_tag = "test"
log_level = "INFO"

[deploy.env.shared]
CONTAINER_UID = "$CONTAINER_UID"
CONTAINER_GID = "$CONTAINER_GID"
DOCKER_GID = "$DOCKER_GID"
"""

STACK_DEFAULTS = """\
[demo]
name = "demo"
image = "alpine:3"

[demo.hooks]
pre_secrets = ["hooks/validate.py"]
"""

COMPOSE = """\
services:
  {{ demo.name }}:
    image: {{ demo.image }}
"""

VALIDATOR_HOOK = """\
def run(config, ctx):
    return {}
"""

# The `[demo.required_hooks]` declaration each arm appends to STACK_DEFAULTS.
VALID = """\


[demo.required_hooks]
pre_secrets = ["hooks/validate.py"]
"""

ABSENT = ""

EMPTY_TABLE = """\


[demo.required_hooks]
"""

UNKNOWN_POINT = """\


[demo.required_hooks]
whenever = ["hooks/validate.py"]
"""

DUPLICATE_NAME = """\


[demo.required_hooks]
pre_secrets = ["hooks/validate.py", "hooks/validate.py"]
"""

NON_LIST = """\


[demo.required_hooks]
pre_secrets = "hooks/validate.py"
"""


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch):
    """Keep git hermetic and its automatic maintenance synchronous-free (N4, CIU-223)."""
    for key, value in (
        ("GIT_CONFIG_GLOBAL", "/dev/null"), ("GIT_CONFIG_NOSYSTEM", "1"),
        ("GIT_CONFIG_COUNT", "2"),
        ("GIT_CONFIG_KEY_0", "gc.auto"), ("GIT_CONFIG_VALUE_0", "0"),
        ("GIT_CONFIG_KEY_1", "maintenance.auto"), ("GIT_CONFIG_VALUE_1", "false"),
        ("GIT_AUTHOR_NAME", "T"), ("GIT_AUTHOR_EMAIL", "t@e.x"),
        ("GIT_COMMITTER_NAME", "T"), ("GIT_COMMITTER_EMAIL", "t@e.x"),
    ):
        monkeypatch.setenv(key, value)


def _repo(tmp_path, monkeypatch, table=VALID):
    """A tiny real repository whose stack defaults carry *table*."""
    monkeypatch.setenv("REPO_ROOT", str(tmp_path))
    monkeypatch.setenv("PHYSICAL_REPO_ROOT", str(tmp_path))
    monkeypatch.setenv("DOCKER_NETWORK_INTERNAL", "ciu226-wiring-net")
    for key in ("CONTAINER_UID", "CONTAINER_GID", "DOCKER_GID"):
        monkeypatch.setenv(key, str(os.getuid() if key == "CONTAINER_UID" else os.getgid()))
    monkeypatch.setenv("SKIP_DEPENDENCY_CHECK", "1")
    monkeypatch.setenv("CIU_SKIP_DOOD_PREFLIGHT", "1")
    (tmp_path / "ciu.global.defaults.toml.j2").write_text(GLOBAL_DEFAULTS)
    keys = ("REPO_ROOT", "PHYSICAL_REPO_ROOT", "DOCKER_NETWORK_INTERNAL",
            "CONTAINER_UID", "CONTAINER_GID", "DOCKER_GID")
    (tmp_path / "ciu.env").write_text(
        "\n".join(f'export {k}="{os.environ[k]}"' for k in keys) + "\n")
    (tmp_path / ".gitignore").write_text("**/.ciu/\n")
    stack = tmp_path / "applications" / "demo"
    stack.mkdir(parents=True)
    (stack / "ciu.defaults.toml.j2").write_text(STACK_DEFAULTS + table)
    (stack / "ciu.compose.yml.j2").write_text(COMPOSE)
    (stack / "hooks").mkdir()
    (stack / "hooks" / "validate.py").write_text(VALIDATOR_HOOK)
    for argv in (["git", "init", "-b", "main"], ["git", "add", "."],
                 ["git", "-c", "user.name=T", "-c", "user.email=t@e.x", "commit", "-m", "x"]):
        subprocess.run(argv, cwd=tmp_path, capture_output=True, check=True)
    monkeypatch.setattr(engine, "ensure_workspace_network", lambda *a, **k: None)
    return stack


def _prepare(stack, tmp_path):
    """A real Step-5 run: `prepare_stack` drives `main_execution`."""
    return engine.prepare_stack(working_dir=stack, define_root=tmp_path, skip_hostdir_check=True)


def test_a_valid_required_hooks_declaration_passes_step_5(tmp_path, monkeypatch, capsys):
    stack = _repo(tmp_path, monkeypatch, VALID)

    prepared = _prepare(stack, tmp_path)

    out = capsys.readouterr().out
    assert "[STEP 5/17]" in out
    # The requirement's own hook is the one this run declared and ran, so the
    # passing arm is not passing because nothing was declared.
    assert "[STEP 9/17] Running 1 pre_secrets hook(s)" in out
    assert prepared.file_args == ["-f", engine.CIU_COMPOSE_OUTPUT]


def test_an_absent_required_hooks_table_passes_step_5(tmp_path, monkeypatch):
    stack = _repo(tmp_path, monkeypatch, ABSENT)

    assert _prepare(stack, tmp_path).file_args == ["-f", engine.CIU_COMPOSE_OUTPUT]


def test_an_empty_required_hooks_table_passes_step_5(tmp_path, monkeypatch):
    """`[demo.required_hooks]` with no entries requires nothing."""
    stack = _repo(tmp_path, monkeypatch, EMPTY_TABLE)

    assert _prepare(stack, tmp_path).file_args == ["-f", engine.CIU_COMPOSE_OUTPUT]


def test_an_unknown_hook_point_is_refused_at_step_5(tmp_path, monkeypatch):
    stack = _repo(tmp_path, monkeypatch, UNKNOWN_POINT)

    with pytest.raises(ValueError, match=r"\[S9\.1a\]") as excinfo:
        _prepare(stack, tmp_path)
    assert "unknown hook point 'whenever'" in str(excinfo.value)


def test_a_duplicate_hook_name_in_one_point_is_refused_at_step_5(tmp_path, monkeypatch):
    stack = _repo(tmp_path, monkeypatch, DUPLICATE_NAME)

    with pytest.raises(ValueError, match=r"\[S9\.1a\]") as excinfo:
        _prepare(stack, tmp_path)
    assert "repeats the hook name 'hooks/validate.py'" in str(excinfo.value)


def test_a_non_list_required_hook_value_is_refused_at_step_5(tmp_path, monkeypatch):
    stack = _repo(tmp_path, monkeypatch, NON_LIST)

    with pytest.raises(ValueError, match=r"\[S9\.1a\]") as excinfo:
        _prepare(stack, tmp_path)
    assert "required_hooks.pre_secrets must be a list of hook names" in str(excinfo.value)
