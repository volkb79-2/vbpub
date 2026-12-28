"""The configuration boundary: every path resolved from the environment or `agctl.toml`.

No test here touches the real estate: `$CONTROLLER_HOME`, the runs directories and the state
directories are all built inside `tmp_path`, and nothing is read outside it.
"""

from __future__ import annotations

import pytest

from agctl import config as ag_config

# --- config: defaults, environment, agctl.toml ---------------------------------------------


def test_an_unset_environment_resolves_the_documented_defaults(tmp_path, monkeypatch):
    # The default is `~/controller`, so the test must own `$HOME`: an operator's real
    # `$CONTROLLER_HOME/agctl.toml` would otherwise be read here (it is where DESIGN 8a puts
    # `[context.*]`), and the strict unknown-key refusal would make this test fail for a
    # reason unrelated to the change.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CONTROLLER_HOME", raising=False)

    resolved = ag_config.load({}, cwd=tmp_path)

    home = tmp_path / "controller"
    assert resolved.home == home
    assert resolved.runs_dirs[0] == home / "runs"
    assert tmp_path / "c5-runs" in resolved.runs_dirs
    # The peers home is derived from CONTROLLER_HOME, never hard-coded to $HOME.
    assert resolved.peers_dir == home.parent / ag_config.PEERS_DIRNAME
    assert resolved.repo_state_dir is None
    assert resolved.repo is None
    assert resolved.state_dirs == (resolved.peers_dir,)
    assert resolved.toml_state == "absent"


def test_a_relative_home_resolves_against_the_caller_cwd(tmp_path):
    resolved = ag_config.load({"CONTROLLER_HOME": "ctl-home"}, cwd=tmp_path)

    assert resolved.home == tmp_path / "ctl-home"
    assert resolved.toml_path == tmp_path / "ctl-home" / ag_config.TOML_NAME


def test_a_configured_runs_dir_leads_and_the_default_is_kept(tmp_path):
    resolved = ag_config.load(
        {"CONTROLLER_HOME": str(tmp_path / "home"), "CONTROLLER_RUNS_DIR": str(tmp_path / "runs")},
        cwd=tmp_path,
    )

    assert resolved.runs_dirs[0] == tmp_path / "runs"
    assert tmp_path / "home" / "runs" in resolved.runs_dirs


def test_the_repository_state_dir_is_read_only_reported_when_the_repo_is_named(tmp_path):
    resolved = ag_config.load(
        {"CONTROLLER_HOME": str(tmp_path / "home"), "CONTROLLER_REPO": str(tmp_path)}, cwd=tmp_path
    )

    assert resolved.repo_state_dir == tmp_path / ".controller-state"
    assert resolved.state_dirs == (resolved.repo_state_dir, resolved.peers_dir)
    # The declared repository is carried for the git reader, which takes it FIRST and the
    # caller's cwd second. It is never the controller home.
    assert resolved.repo == str(tmp_path)


def test_a_relative_declared_repository_is_resolved_against_the_caller_cwd(tmp_path):
    resolved = ag_config.load({"CONTROLLER_HOME": str(tmp_path / "home"), "CONTROLLER_REPO": "repo"}, cwd=tmp_path)

    assert resolved.repo == "repo"
    assert resolved.repo_state_dir == tmp_path / "repo" / ag_config.REPO_STATE_DIR


def test_the_gate_paths_default_to_the_controller_home(tmp_path):
    resolved = ag_config.load({"CONTROLLER_HOME": str(tmp_path / "home")}, cwd=tmp_path)

    # `remote-gate.sh` writes its locks under the home and its results under the home too
    # (184/225); the override is the one variable the script itself honours.
    assert resolved.gate_lock_dir == tmp_path / "home" / ag_config.GATE_LOCK_DIR
    assert resolved.remote_gate_out == tmp_path / "home" / ag_config.GATE_OUT_DIR


def test_a_configured_gate_result_directory_replaces_the_default(tmp_path):
    resolved = ag_config.load(
        {"CONTROLLER_HOME": str(tmp_path / "home"), "CONTROLLER_REMOTE_OUT": "gates"}, cwd=tmp_path
    )

    assert resolved.remote_gate_out == tmp_path / "gates"


def test_agctl_toml_extends_the_legacy_runs_dirs(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text(
        '[runs]\nlegacy_dirs = ["../other-runs", "/tmp/absolute-runs"]\n', encoding="utf-8"
    )

    resolved = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert resolved.toml_state == "loaded"
    assert resolved.toml_legacy_dirs == (tmp_path / "other-runs", ag_config.Path("/tmp/absolute-runs"))
    assert resolved.runs_dirs[-2:] == resolved.toml_legacy_dirs


def test_an_explicitly_named_but_absent_agctl_toml_is_a_configuration_error(tmp_path):
    with pytest.raises(ag_config.ConfigError, match="does not exist"):
        ag_config.load({"AGCTL_TOML": str(tmp_path / "nope.toml")}, cwd=tmp_path)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[runs\n", "cannot be read as TOML"),
        ('[runs]\nlegacy_dir = ["x"]\n', "unknown key"),
        ('[runs]\nlegacy_dirs = "x"\n', "list of path strings"),
        ('legacy_dirs = ["x"]\n', "top level names unknown key"),
        ("runs = 3\n", r"\[runs\] must be a table"),
    ],
)
def test_a_malformed_agctl_toml_refuses_and_names_the_problem(tmp_path, text, expected):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text(text, encoding="utf-8")

    with pytest.raises(ag_config.ConfigError, match=expected):
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)


def test_an_empty_path_value_refuses_instead_of_resolving_to_the_cwd():
    with pytest.raises(ag_config.ConfigError, match="names no directory"):
        ag_config.expand("   ", ag_config.Path("/tmp"))


def test_a_config_refusal_carries_the_documented_exit_code_of_two():
    # README, CHANGES and DESIGN section 4 all document 2; cli-extended reads
    # `getattr(exc, "exit_code", 1)`, so an exception without the attribute would print 1.
    assert ag_config.ConfigError.exit_code == 2
    assert isinstance(ag_config.ConfigError("x"), ag_config.ConfigError)


def test_a_toml_that_is_not_utf8_is_refused_with_the_decode_reason(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_bytes(b"\xff\xfe[runs]\n")

    with pytest.raises(ag_config.ConfigError, match="cannot be read as TOML"):
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)


def test_an_explicitly_named_existing_agctl_toml_is_loaded(tmp_path):
    named = tmp_path / "explicit.toml"
    named.write_text('[runs]\nlegacy_dirs = ["runs-extra"]\n', encoding="utf-8")

    resolved = ag_config.load({"AGCTL_TOML": str(named)}, cwd=tmp_path)

    assert resolved.toml_path == named
    assert resolved.toml_state == "loaded"
    assert resolved.toml_legacy_dirs == (tmp_path / "runs-extra",)


def test_a_relative_path_with_a_dotdot_is_resolved_to_one_spelling(tmp_path):
    resolved = ag_config.load({"CONTROLLER_HOME": str(tmp_path / "home")}, cwd=tmp_path)

    (home,) = [path for path in resolved.runs_dirs if path.name == "runs"]
    assert ".." not in str(home)


def test_a_toml_without_a_runs_table_contributes_no_legacy_dirs(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text("", encoding="utf-8")

    resolved = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert resolved.toml_state == "loaded"
    assert resolved.toml_legacy_dirs == ()


def test_a_selection_policy_is_validated_at_load(tmp_path):
    # AGC-12's policy is read by EVERY verb that loads agctl.toml, so a malformed floor must
    # refuse at LOAD rather than only at the one verb that happens to select.
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text(
        '[[selection]]\nrole = "impl"\nroutes = ["a"]\nmin_effort = "high"\n',
        encoding="utf-8",
    )

    resolved = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    (policy,) = resolved.selection
    assert policy.role == "impl"
    assert policy.routes == ("a",)
    assert policy.min_effort == "high"


def test_a_selection_entry_that_is_not_a_table_is_refused(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    # `selection = [...]` with a scalar element: the array parses but the element does not.
    (home / ag_config.TOML_NAME).write_text(
        'selection = [42]\n', encoding="utf-8"
    )

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert "must be a table" in str(raised.value)
    assert str(home / ag_config.TOML_NAME) in str(raised.value)


def test_two_policies_for_one_role_are_refused(tmp_path):
    # `select()` takes a role; two policies for one role would force it to guess which the
    # controller meant, so the duplicate is refused at the file rather than at the verb.
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text(
        '[[selection]]\nrole = "impl"\nroutes = ["a"]\n\n'
        '[[selection]]\nrole = "impl"\nroutes = ["b"]\n',
        encoding="utf-8",
    )

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert "duplicates the policy role 'impl'" in str(raised.value)


def test_a_selection_that_is_not_an_array_of_tables_is_refused(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text('[selection]\nrole = "impl"\n', encoding="utf-8")

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert "[[selection]] must be an array of tables" in str(raised.value)


# --- CTL-238: the selection policies resolve from their own defaults file --------------------


def test_with_no_agctl_toml_the_shipped_selection_defaults_supply_the_policies(tmp_path):
    # A fresh install has no `agctl.toml`; `agctl select --role <role>` still resolves the
    # placement roles the shipped `selection.defaults.toml` declares.
    resolved = ag_config.load({}, cwd=tmp_path)

    roles = {policy.role: policy for policy in resolved.selection}
    assert sorted(roles) == ["controller", "implementer", "reviewer", "series-reviewer"]
    assert roles["implementer"].routes == ("impl-github2-luna", "impl-volker-luna")
    assert resolved.selection_layer == ag_config.LAYER_DEFAULT
    assert resolved.selection_path.name == "selection.defaults.toml"
    # The warning is HELD, not printed at load: a verb that never selects stays silent.
    assert "SHIPPED DEFAULT" in resolved.selection_warning


def test_agctl_toml_selection_replaces_the_defaults_file_whole(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ag_config.TOML_NAME).write_text(
        '[[selection]]\nrole = "impl"\nroutes = ["a"]\n', encoding="utf-8"
    )

    resolved = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert [policy.role for policy in resolved.selection] == ["impl"]
    assert resolved.selection_path is None
    assert resolved.selection_layer == ag_config.LAYER_NONE


def test_a_live_selection_file_wins_over_legacy_and_defaults(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    live = tmp_path / "xdg" / ag_config.CONFIG_DIR_NAME
    live.mkdir(parents=True)
    (live / "selection.toml").write_text(
        'schema_version = 1\n[[selection]]\nrole = "impl"\nroutes = ["a"]\n', encoding="utf-8"
    )

    resolved = ag_config.load(
        {"CONTROLLER_HOME": str(home), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}, cwd=tmp_path
    )

    assert [policy.role for policy in resolved.selection] == ["impl"]
    assert resolved.selection_layer == ag_config.LAYER_CONFIG
    assert resolved.selection_warning is None


def test_selection_policies_warns_only_when_the_policies_are_consulted(tmp_path, monkeypatch):
    resolved = ag_config.load({}, cwd=tmp_path)
    printed: list[str] = []
    monkeypatch.setattr(ag_config, "warn_to_stderr", printed.append)

    assert ag_config.selection_policies(resolved) == resolved.selection
    assert len(printed) == 1 and printed[0] == resolved.selection_warning


@pytest.mark.parametrize(
    ("text", "needle"),
    (
        ('schema_version = 1\nextra = true\n[[selection]]\nrole = "a"\nroutes = ["r"]\n',
         "unknown key(s): extra"),
        ('schema_version = 2\n[[selection]]\nrole = "a"\nroutes = ["r"]\n',
         "schema_version must be 1"),
        ('schema_version = true\n[[selection]]\nrole = "a"\nroutes = ["r"]\n',
         "schema_version must be 1"),
        ('schema_version = 1\nselection = 3\n', "[[selection]] must be an array of tables"),
        ('schema_version = 1\n[[selection]]\nrole = "a"\nroutes = ["r"]\n'
         '[[selection]]\nrole = "a"\nroutes = ["s"]\n', "duplicates the policy role 'a'"),
        ('schema_version = 1\n', "declares no [[selection]] policy"),
        ('schema_version = 1\nnot toml', "cannot be read as TOML"),
    ),
)
def test_a_malformed_selection_file_refuses_naming_it(tmp_path, text, needle):
    home = tmp_path / "home"
    home.mkdir()
    (home / "selection.toml").write_text(text, encoding="utf-8")

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)

    assert needle in str(raised.value)
    assert str(home / "selection.toml") in str(raised.value)


# --- the live-config resolver: `~/.config/agctl/` first, then legacy, then the shipped default


def test_live_config_dir_prefers_xdg_then_the_user_home(tmp_path):
    # `$XDG_CONFIG_HOME/agctl/` when the caller sets it (the XDG rule, not a fallback), and
    # `~/.config/agctl/` otherwise.
    assert ag_config.live_config_dir(
        {"XDG_CONFIG_HOME": str(tmp_path / "xdg"), "HOME": str(tmp_path / "user")}, tmp_path
    ) == tmp_path / "xdg" / ag_config.CONFIG_DIR_NAME
    assert ag_config.live_config_dir(
        {"XDG_CONFIG_HOME": "", "HOME": str(tmp_path / "user")}, tmp_path
    ) == tmp_path / "user" / ".config" / ag_config.CONFIG_DIR_NAME


def _layers(tmp_path, *, config_text=None, legacy_text=None):
    """A fixture HOME: `~/.config/agctl/<name>` and `$CONTROLLER_HOME/<name>` as asked.

    `XDG_CONFIG_HOME` is always set (to an empty directory when no live file is asked for), so
    the fixture's live home is this test's, not the process `$HOME/.config/agctl/`.
    """

    live = tmp_path / "xdg" / ag_config.CONFIG_DIR_NAME
    live.mkdir(parents=True)
    home = tmp_path / "controller"
    home.mkdir()
    if config_text is not None:
        (live / "providers.toml").write_text(config_text, encoding="utf-8")
    if legacy_text is not None:
        (home / "providers.toml").write_text(legacy_text, encoding="utf-8")
    env = {
        "HOME": str(tmp_path / "user"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "CONTROLLER_HOME": str(home),
    }
    return env, home, live


LIVE_TEXT = 'schema_version = 2\n# the operator\'s live file\n'
LEGACY_TEXT = 'schema_version = 2\n# the legacy copy\n'


def test_a_config_dir_file_WINS_over_a_disagreeing_legacy_file_and_the_legacy_hit_WARNS(
    tmp_path,
):
    # AGC-45, witness 1. Both files exist and DISAGREE. Before this change nothing in
    # `src/agctl/` read `~/.config/agctl/` at all, so the legacy file decided and the operator's
    # live value was ignored in silence. The config file must win, and the legacy copy must be
    # named — a shadowed value nobody is told about is the same silent-ignore defect, mirrored.
    env, home, live = _layers(tmp_path, config_text=LIVE_TEXT, legacy_text=LEGACY_TEXT)
    warnings: list[str] = []

    source = ag_config.resolve(
        "providers.toml", env=env, base=tmp_path, warn=warnings.append
    )

    assert source.layer == ag_config.LAYER_CONFIG
    assert source.path == live / "providers.toml"
    assert source.path.read_text(encoding="utf-8") == LIVE_TEXT
    assert len(warnings) == 1
    assert str(home / "providers.toml") in warnings[0], "the warning must NAME the legacy file"
    assert str(live / "providers.toml") in warnings[0]


def test_a_config_dir_file_alone_is_read_without_a_warning(tmp_path):
    # The live-config home is the answer, not a migration step, so a host that has migrated
    # must see no noise at all.
    env, _home, live = _layers(tmp_path, config_text=LIVE_TEXT)
    warnings: list[str] = []

    source = ag_config.resolve(
        "providers.toml", env=env, base=tmp_path, warn=warnings.append
    )

    assert (source.layer, source.path, warnings) == (
        ag_config.LAYER_CONFIG,
        live / "providers.toml",
        [],
    )


def test_a_legacy_file_alone_is_read_with_a_WARNING_naming_it(tmp_path):
    env, home, _live = _layers(tmp_path, legacy_text=LEGACY_TEXT)
    warnings: list[str] = []

    source = ag_config.resolve(
        "providers.toml", env=env, base=tmp_path, warn=warnings.append
    )

    assert source.layer == ag_config.LAYER_LEGACY
    assert source.path == home / "providers.toml"
    assert len(warnings) == 1
    assert str(home / "providers.toml") in warnings[0]
    assert "LEGACY" in warnings[0]


def test_only_the_shipped_default_is_read_and_the_warning_NAMES_it(tmp_path, monkeypatch):
    # AGC-45, witness 2. A fresh install: no live file, no legacy file. The shipped
    # `providers.defaults.toml` is the last layer, and the warning says which default was used.
    monkeypatch.setattr(ag_config, "PACKAGE_DIR", tmp_path / "package")
    (tmp_path / "package").mkdir()
    (tmp_path / "package" / "providers.defaults.toml").write_text(LIVE_TEXT, encoding="utf-8")
    env, _home, live = _layers(tmp_path)
    warnings: list[str] = []

    source = ag_config.resolve(
        "providers.toml", env=env, base=tmp_path, warn=warnings.append
    )

    assert source.layer == ag_config.LAYER_DEFAULT
    assert source.path == tmp_path / "package" / "providers.defaults.toml"
    assert len(warnings) == 1
    assert str(source.path) in warnings[0], "the warning must NAME the shipped default"
    assert "SHIPPED DEFAULT" in warnings[0]
    assert str(live / "providers.toml") in warnings[0], "the warning names the file to write"


def test_no_layer_holding_the_file_is_a_refusal_listing_every_path_tried(tmp_path, monkeypatch):
    # The refusal keeps its value: an install whose package data is broken must say WHICH
    # places were looked in, not print the legacy path as if that were the only candidate.
    monkeypatch.setattr(ag_config, "PACKAGE_DIR", tmp_path / "package-with-nothing")
    env, home, live = _layers(tmp_path)

    with pytest.raises(ag_config.ConfigError) as raised:
        ag_config.resolve("providers.toml", env=env, base=tmp_path, warn=lambda _: None)

    text = str(raised.value)
    for path in (live / "providers.toml", home / "providers.toml"):
        assert str(path) in text
    assert str(tmp_path / "package-with-nothing" / "providers.defaults.toml") in text
    assert raised.value.exit_code == 2


def test_an_explicit_value_beats_the_config_dir(tmp_path):
    # L8, kept: the caller's own `--registry`/`AGCTL_TOML` value is not a layer to weigh.
    env, _home, _live = _layers(tmp_path, config_text=LIVE_TEXT)
    named = tmp_path / "named.toml"
    named.write_text(LIVE_TEXT, encoding="utf-8")

    source = ag_config.resolve(
        "providers.toml", env=env, base=tmp_path, explicit=str(named), warn=lambda _: None
    )

    assert (source.layer, source.path) == (ag_config.LAYER_EXPLICIT, named)


def test_an_empty_explicit_value_is_refused_naming_the_option(tmp_path):
    with pytest.raises(ag_config.ConfigError, match="--routes-registry"):
        ag_config.resolve(
            "routes.toml", env={}, base=tmp_path, explicit="   ", option="--routes-registry"
        )


def test_the_live_config_home_decides_agctl_toml_too(tmp_path):
    # The same resolver reads `agctl.toml`: a file in `~/.config/agctl/` is loaded, not ignored
    # in favour of the legacy `$CONTROLLER_HOME/agctl.toml` beside it.
    home = tmp_path / "controller"
    (home).mkdir()
    (home / ag_config.TOML_NAME).write_text("", encoding="utf-8")
    xdg = tmp_path / "xdg"
    (xdg / ag_config.CONFIG_DIR_NAME).mkdir(parents=True)
    (xdg / ag_config.CONFIG_DIR_NAME / ag_config.TOML_NAME).write_text(
        '[runs]\nlegacy_dirs = ["from-the-live-home"]\n', encoding="utf-8"
    )
    warnings: list[str] = []
    env = {
        "HOME": str(tmp_path / "user"),
        "XDG_CONFIG_HOME": str(xdg),
        "CONTROLLER_HOME": str(home),
    }

    resolved = ag_config.load(env, cwd=tmp_path)

    assert resolved.toml_path == xdg / ag_config.CONFIG_DIR_NAME / ag_config.TOML_NAME
    assert resolved.toml_layer == ag_config.LAYER_CONFIG
    assert resolved.toml_state == "loaded"
    # A relative `legacy_dirs` entry resolves against the file's OWN directory (`_read_toml`).
    assert resolved.toml_legacy_dirs == (xdg / ag_config.CONFIG_DIR_NAME / "from-the-live-home",)
    # AGCTL_TOML still beats it.
    named = tmp_path / "named.toml"
    named.write_text('[runs]\nlegacy_dirs = ["explicit"]\n', encoding="utf-8")
    explicit = ag_config.load({**env, "AGCTL_TOML": str(named)}, cwd=tmp_path)
    assert explicit.toml_layer == ag_config.LAYER_EXPLICIT
    assert explicit.toml_legacy_dirs == (tmp_path / "explicit",)
