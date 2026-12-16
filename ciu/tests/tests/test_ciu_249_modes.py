"""CIU-249 carve (a) — a named MODE is *which files get rendered*.

The consumer declares named modes in its OWN committed global config
(``[deploy.modes.<name>]``), names the mode on the command line
(``ciu up --mode <name>``), and ciu renders the base template plus that mode's
declared override template(s) as REAL Compose overlays. A bare ``ciu up``
renders the consumer's declared ``[deploy] default_mode``; an unknown mode name
refuses and names the modes the consumer declared.

Scope (carve (a) only, CIU-249's own carve note):

* NO mode memory in ``.ciu`` and no refusal for re-entering a completed mode
  (that is carve (b) — ``repeat = "refuse"`` is DECLARED and validated here,
  exposed as ``ciu.mode.repeat``, and not yet enforced).
* NO residue/``--remove-orphans`` ownership on a transition (carve (c)).

The oracles below compare the ACTUAL rendered Compose output for each mode
(the base render and the mode overlay ciu writes), not merely that a different
template name was passed.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import composefile, config_model, deploy, engine  # noqa: E402
from tests.test_ciu_render_selection_context import (  # noqa: E402
    _add_stack,
    _build_repo,
)

# ---------------------------------------------------------------------------
# Fixture: a consumer root that declares three modes in its OWN config
# ---------------------------------------------------------------------------

MODES_TABLES = (
    "\n[deploy.modes.normal]\n"
    "compose_templates = []\n"
    "\n[deploy.modes.init]\n"
    'compose_templates = ["ciu.compose.init.yml.j2"]\n'
    'env_overrides = { CIU_MODE_INSTALL = "1" }\n'
    'repeat = "refuse"\n'
    "\n[deploy.modes.configure]\n"
    'compose_templates = ["ciu.compose.configure.yml.j2"]\n'
)

# The mode's override templates live in the STACK's own directory, next to the
# base template. They are Jinja templates rendered with the guarded config, so
# they can branch on ``ciu.mode`` exactly like the base template can.
INIT_TEMPLATE = (
    "services:\n"
    "  installer:\n"
    "    image: busybox:1.36\n"
    '    command: ["sh", "-c", "echo {{ env.CIU_MODE_INSTALL }} {{ ciu.mode.name }}"]\n'
    "    labels:\n"
    '      ciu.mode: "{{ ciu.mode.name }}"\n'
    '      ciu.mode.repeat: "{{ ciu.mode.repeat }}"\n'
)

CONFIGURE_TEMPLATE = (
    "services:\n"
    "  configurator:\n"
    "    image: busybox:1.36\n"
    '    command: ["sh", "-c", "echo configure"]\n'
)

_UNSET = object()


@pytest.fixture
def repo(tmp_path, monkeypatch, shared_test_repo_read_lock):
    monkeypatch.setenv("CIU_SECRET_LICENSE", "demo")
    monkeypatch.delenv("CIU_SERVICES_PROFILE", raising=False)
    root = _build_repo(tmp_path, monkeypatch)
    return root


def _declare_modes(repo_root: Path) -> Path:
    """Declare the modes in the CONSUMER's committed global config."""
    path = repo_root / "ciu.global.defaults.toml.j2"
    text = path.read_text(encoding="utf-8")
    assert 'log_level = "INFO"' in text, "fixture global config shape changed"
    text = text.replace(
        'log_level = "INFO"',
        'log_level = "INFO"\n# CIU-249: the consumer declares its modes and its default.\n'
        'default_mode = "normal"',
        1,
    )
    path.write_text(text + MODES_TABLES, encoding="utf-8")
    return path


def _stack_with_mode_templates(repo_root: Path) -> Path:
    stack = _add_stack(repo_root)
    (stack / "ciu.compose.init.yml.j2").write_text(INIT_TEMPLATE, encoding="utf-8")
    (stack / "ciu.compose.configure.yml.j2").write_text(
        CONFIGURE_TEMPLATE, encoding="utf-8"
    )
    return stack


def _rendered(stack: Path, name: str) -> Path:
    return stack / ".ciu" / "rendered" / name


def _deploy(monkeypatch, repo_root: Path, names, *, mode=_UNSET) -> int:
    """Profile-mode ``ciu up`` for one stack — the NORMAL configured path."""
    global_cfg = deploy.load_global_config(repo_root, write_rendered=False)
    profile = deploy.resolve_profiles(global_cfg, names)
    monkeypatch.setattr(deploy, "profile_env", lambda _p: {})
    entry = {
        "path": "applications/app-config", "name": "app-config",
        "phase_key": "phase_1", "phase_num": 1,
        "service": {
            "path": "applications/app-config", "name": "app-config", "enabled": True,
        },
    }
    kwargs = {} if mode is _UNSET else {"mode_name": mode}
    return deploy.action_deploy(
        repo_root, profile, [entry], dry_run=True, ignore_errors=False,
        health_after_phase=False, update_cert_permission=False, rendered={},
        no_preflight=False, **kwargs,
    )


# ---------------------------------------------------------------------------
# The declaration: [deploy.modes.<name>] (the consumer's own vocabulary)
# ---------------------------------------------------------------------------


def test_resolve_mode_returns_the_declared_default(repo):
    """A bare `ciu up` renders the CONSUMER's declared default mode."""
    _declare_modes(repo)
    global_cfg = config_model.render_global_chain(repo, repo, write_rendered=False)
    mode = config_model.resolve_mode(global_cfg)
    assert mode is not None
    assert mode.name == "normal"
    assert mode.compose_templates == ()
    assert mode.repeat == "allow"


def test_resolve_mode_without_any_declaration_is_no_mode_at_all(repo):
    """A root that declares no modes keeps today's render byte-identical."""
    global_cfg = config_model.render_global_chain(repo, repo, write_rendered=False)
    assert config_model.resolve_mode(global_cfg) is None


def test_resolve_mode_exposes_the_precondition_axis_to_templates(repo):
    """carve (b) ENFORCES it; carve (a) must not make it impossible to DECLARE."""
    _declare_modes(repo)
    global_cfg = config_model.render_global_chain(repo, repo, write_rendered=False)
    init = config_model.resolve_mode(global_cfg, "init")
    assert init is not None
    assert init.compose_templates == ("ciu.compose.init.yml.j2",)
    assert init.env_overrides == {"CIU_MODE_INSTALL": "1"}
    assert init.repeat == "refuse"
    assert init.render_context() == {"name": "init", "repeat": "refuse"}


def test_an_unknown_mode_names_every_mode_the_consumer_declared(repo):
    _declare_modes(repo)
    global_cfg = config_model.render_global_chain(repo, repo, write_rendered=False)
    with pytest.raises(ValueError) as excinfo:
        config_model.resolve_mode(global_cfg, "reinstall")
    message = str(excinfo.value)
    assert "reinstall" in message
    for declared in ("normal", "init", "configure"):
        assert f"'{declared}'" in message


@pytest.mark.parametrize(
    "tables,promise",
    [
        # a mode table that is not a table at all
        ("\n[deploy]\ndefault_mode = 'normal'\n[deploy.modes]\nnormal = 3\n",
         "must be a table"),
        # an unknown key would otherwise be silently ignored
        ("\n[deploy]\ndefault_mode = 'normal'\n[deploy.modes.normal]\nrepeats = 'allow'\n",
         "unknown key"),
        # a closed vocabulary is refused rather than reinterpreted
        ("\n[deploy]\ndefault_mode = 'normal'\n[deploy.modes.normal]\nrepeat = 'never'\n",
         "repeat"),
        # compose_templates must be a list of relative file names
        ("\n[deploy]\ndefault_mode = 'normal'\n"
         "[deploy.modes.normal]\ncompose_templates = 'ciu.compose.x.yml.j2'\n",
         "list"),
        ("\n[deploy]\ndefault_mode = 'normal'\n"
         "[deploy.modes.normal]\ncompose_templates = ['/etc/passwd.yml']\n",
         "relative"),
        ("\n[deploy]\ndefault_mode = 'normal'\n"
         "[deploy.modes.normal]\ncompose_templates = ['../escape.yml']\n",
         "relative"),
        # env_overrides mirrors S7.4's shape
        ("\n[deploy]\ndefault_mode = 'normal'\n[deploy.modes.normal]\nenv_overrides = 5\n",
         "env_overrides"),
        ("\n[deploy]\ndefault_mode = 'normal'\n"
         "[deploy.modes.normal.env_overrides]\nK = 5\n", "env_overrides"),
        # a mode name is used in a rendered artifact's file name
        ("\n[deploy]\ndefault_mode = 'normal'\n[deploy.modes.'bad name']\n", "mode name"),
        # a declared default that names no declared mode is a dangling reference
        ("\n[deploy]\ndefault_mode = 'missing'\n[deploy.modes.normal]\n", "default_mode"),
        # a default with NO modes table at all is the same dangling reference
        ("\n[deploy]\ndefault_mode = 'missing'\n", "default_mode"),
        # modes that are not a table cannot be indexed by name
        ("\n[deploy]\nmodes = 4\n", "[deploy.modes]"),
    ],
)
def test_a_malformed_mode_declaration_refuses(repo, tables, promise):
    path = repo / "ciu.global.defaults.toml.j2"
    path.write_text(path.read_text(encoding="utf-8") + tables, encoding="utf-8")
    global_cfg = config_model.render_global_chain(repo, repo, write_rendered=False)
    with pytest.raises(ValueError) as excinfo:
        config_model.validate_declared_features(global_cfg, {})
    assert promise in str(excinfo.value), str(excinfo.value)


# ---------------------------------------------------------------------------
# PROFILE-mode `ciu up` — the normal configured path — renders the mode
# ---------------------------------------------------------------------------


def test_profile_mode_up_renders_the_declared_default_mode(repo, monkeypatch):
    """A bare `ciu up` = the declared default (`normal`) = the base file only."""
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    assert _deploy(monkeypatch, repo, None) == 0
    base = (stack / "ciu.compose.yml").read_text(encoding="utf-8")
    assert "app:" in base
    assert not _rendered(stack, "ciu.compose.init.yml").exists()
    assert not _rendered(stack, "ciu.compose.configure.yml").exists()


def test_profile_mode_up_init_renders_the_init_file_set(repo, monkeypatch):
    """THE ORACLE: `--mode init` renders a DIFFERENT file set, through PROFILE mode.

    The content assertions are the point: the rendered overlay carries a service
    the base render does not have, the mode's ``env_overrides`` value reached
    the template, and ``ciu.mode`` facts were visible to it.
    """
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    assert _deploy(monkeypatch, repo, None, mode="init") == 0
    base = (stack / "ciu.compose.yml").read_text(encoding="utf-8")
    assert "installer" not in base
    overlay = _rendered(stack, "ciu.compose.init.yml").read_text(encoding="utf-8")
    assert "installer:" in overlay
    assert "echo 1 init" in overlay          # env_overrides reached the render
    assert 'ciu.mode: "init"' in overlay      # ciu.mode facts reached the render
    assert 'ciu.mode.repeat: "refuse"' in overlay
    assert not _rendered(stack, "ciu.compose.configure.yml").exists()


def test_profile_mode_up_configure_renders_a_different_set_again(repo, monkeypatch):
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    assert _deploy(monkeypatch, repo, None, mode="configure") == 0
    overlay = _rendered(stack, "ciu.compose.configure.yml").read_text(encoding="utf-8")
    assert "configurator:" in overlay
    assert "installer" not in overlay
    assert not _rendered(stack, "ciu.compose.init.yml").exists()


def test_profile_mode_up_refuses_an_unknown_mode_naming_the_declared_ones(repo, monkeypatch):
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    with pytest.raises(ValueError) as excinfo:
        _deploy(monkeypatch, repo, None, mode="reinstall")
    message = str(excinfo.value)
    for declared in ("normal", "init", "configure"):
        assert declared in message
    assert not (stack / "ciu.compose.yml").exists()


def test_a_mode_overlay_is_opt_in_per_stack_and_its_absence_is_announced(
    repo, monkeypatch, capsys
):
    """A mode template is opt-in PER STACK: its absence is announced, not silent."""
    _declare_modes(repo)
    stack = _add_stack(repo)                       # no mode templates at all
    assert _deploy(monkeypatch, repo, None, mode="init") == 0
    assert not _rendered(stack, "ciu.compose.init.yml").exists()
    out = capsys.readouterr().out
    assert "[CIU-249]" in out and "ciu.compose.init.yml.j2" in out


# ---------------------------------------------------------------------------
# `ciu up --dir` — the SINGLE-STACK path — renders the same mode
# ---------------------------------------------------------------------------


def test_dir_path_up_renders_the_init_file_set(repo, monkeypatch):
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    monkeypatch.chdir(stack)
    rc = engine.main(["-d", str(stack), "--mode", "init", "--dry-run"])
    assert rc == 0
    overlay = _rendered(stack, "ciu.compose.init.yml").read_text(encoding="utf-8")
    assert "installer:" in overlay
    assert "echo 1 init" in overlay


def test_dir_path_up_refuses_an_unknown_mode(repo, monkeypatch, capsys):
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    monkeypatch.chdir(stack)
    rc = engine.main(["-d", str(stack), "--mode", "reinstall", "--dry-run"])
    assert rc == 2
    out = capsys.readouterr()
    assert "reinstall" in (out.out + out.err)
    for declared in ("normal", "init", "configure"):
        assert declared in (out.out + out.err)


def test_dir_path_without_mode_flag_renders_the_declared_default(repo, monkeypatch):
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    monkeypatch.chdir(stack)
    assert engine.main(["-d", str(stack), "--dry-run"]) == 0
    assert not _rendered(stack, "ciu.compose.init.yml").exists()


def test_shipped_mode_combination_refuses_rather_than_ignoring_the_flag(tmp_path, capsys):
    """`--shipped` renders no CIU template, so a mode has nothing to add."""
    rc = engine.main(["-d", str(tmp_path), "--shipped", "--mode", "init"])
    assert rc == 2
    captured = capsys.readouterr()
    assert "--mode" in (captured.out + captured.err)


def test_prepare_stack_carries_the_mode_file_set(repo, monkeypatch):
    """The `-f` chain is the mechanism: base, then the mode's overlays, then CIU's."""
    _declare_modes(repo)
    stack = _stack_with_mode_templates(repo)
    monkeypatch.chdir(stack)
    prepared = engine.prepare_stack(stack, mode_name="init")
    assert prepared.file_args[:2] == ["-f", "ciu.compose.yml"]
    assert prepared.file_args[2:4] == ["-f", ".ciu/rendered/ciu.compose.init.yml"]


def test_compose_file_args_inserts_mode_overlays_between_base_and_ciu_overlays():
    """CIU's own generated overlays must win over a consumer's mode overlay."""
    args = composefile.compose_file_args(
        Path("/tmp/x"), Path("/tmp/x/.ciu/ciu.compose.overlay.yml"),
        mode_overlays=[".ciu/rendered/ciu.compose.init.yml",
                       ".ciu/rendered/ciu.compose.configure.yml"],
    )
    assert args == [
        "-f", "ciu.compose.yml",
        "-f", ".ciu/rendered/ciu.compose.init.yml",
        "-f", ".ciu/rendered/ciu.compose.configure.yml",
        "-f", ".ciu/ciu.compose.overlay.yml",
    ]


def test_mode_overlay_target_names_a_rendered_artifact_beside_the_base():
    assert composefile.mode_overlay_target("ciu.compose.init.yml.j2") == (
        ".ciu/rendered/ciu.compose.init.yml"
    )
    assert composefile.mode_overlay_target("sub/ciu.compose.init.yml") == (
        ".ciu/rendered/ciu.compose.init.yml"
    )
