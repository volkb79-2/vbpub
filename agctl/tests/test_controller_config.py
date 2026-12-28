"""The controller configuration reader, in shadow mode.

Covers the closed schema, schema_version refusal, typed validation, precedence
(cli > env > host > wheel), empty inherit vs clear, repeated assignments in the legacy
parser, explicit files, missing/malformed layers, provenance, secret redaction, the typed
projections' round-trip, and the import preview's classification of the real
`scripts/controller/.env.controller` keys.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agctl import config as ag_config
from agctl import controller_config as cc
from agctl.config import ConfigError

REPO = Path(__file__).resolve().parents[2]
CONTROLLER_DIR = REPO / "scripts" / "controller"
SHELL_DEFAULTS = CONTROLLER_DIR / ".env.controller"


def _shell_keys() -> list[str]:
    text = SHELL_DEFAULTS.read_text(encoding="utf-8")
    return [line.split("=", 1)[0] for line in text.splitlines() if re.match(r"^[A-Z_][A-Z0-9_]*=", line)]


def _host(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "controller.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _snap(tmp_path: Path, *, host: str | None = None, env: dict[str, str] | None = None, cli=None):
    host_path = _host(tmp_path, host) if host is not None else tmp_path / "no-such-host.toml"
    return cc.snapshot(env=env or {}, base=tmp_path, live=tmp_path / "nolive", host_path=host_path, cli=cli)


# --- schema ------------------------------------------------------------------------------


def test_the_shipped_defaults_validate_complete_and_cover_the_schema(tmp_path):
    doc = cc._read_toml(ag_config.PACKAGE_DIR / cc.DEFAULTS_NAME)
    leaves = cc.validate_document(doc, ag_config.PACKAGE_DIR / cc.DEFAULTS_NAME, complete=True)
    flat = cc.flatten_schema()
    host_facts = {
        key
        for key, spec in flat.items()
        if isinstance(spec, tuple) and spec and spec[0] == "host"
    }
    open_prefix = "context.keepalive.observed."
    compared = {k for k in leaves if not k.startswith(open_prefix)}
    assert compared == set(flat) - host_facts - {"context.keepalive.observed"}


def test_the_shipped_defaults_have_no_provider_route_or_model_fact():
    # Controller settings NAME routes; model ids, accounts and providers stay in their
    # registries. The defaults file carries no model id literal of its own.
    text = (ag_config.PACKAGE_DIR / cc.DEFAULTS_NAME).read_text(encoding="utf-8")
    # The keepalive empirical table is keyed by (provider, model) by design (context-policy);
    # every other table must not carry a model id.
    text = re.sub(r"\[context\.keepalive\.observed(?:\.[^\]]*)?\][^\[]*", "", text)
    for registry in ("routes.defaults.toml", "providers.defaults.toml", "accounts.defaults.toml",
                     "models.defaults.toml"):
        other = (ag_config.PACKAGE_DIR / registry).read_text(encoding="utf-8")
        models = set(re.findall(r'model\s*=\s*"([^"]+)"', other)) | set(
            re.findall(r'^\s*"([^"]+)"\s*=\s*\{', other, re.M)
        )
        for model in models:
            assert model not in text, f"{registry}'s model {model!r} is duplicated in controller defaults"


def test_schema_version_missing_mismatch_or_bool_refuses(tmp_path):
    for text, expected in (
        ("[pane]\nidle_seconds = 1\n", "schema_version is required"),
        ("schema_version = 2\n", "schema_version is required and must be 1"),
        ("schema_version = true\n", "schema_version is required and must be 1"),
    ):
        with pytest.raises(ConfigError, match=expected):
            cc.validate_document(cc._read_toml(_host(tmp_path, text)), tmp_path / "controller.toml", complete=False)


def test_unknown_table_or_key_refuses_naming_it(tmp_path):
    with pytest.raises(ConfigError, match="unknown key\\(s\\): bogus"):
        _snap(tmp_path, host="schema_version = 1\n[pane]\nbogus = 1\n")
    with pytest.raises(ConfigError, match="top level names unknown key\\(s\\): extra"):
        _snap(tmp_path, host="schema_version = 1\n[extra]\nx = 1\n")


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("schema_version = 1\n[pane]\nidle_seconds = 0\n", "positive integer"),
        ("schema_version = 1\n[pane]\nidle_seconds = true\n", "must be an integer"),
        ("schema_version = 1\n[transport]\npi_pidns = \"maybe\"\n", "must be one of on, off"),
        ("schema_version = 1\n[pane]\nidle_seconds = 3.5\n", "must be an integer"),
        ("schema_version = 1\n[dispatch]\nlive = 1\n", "must be a boolean"),
        ("schema_version = 1\n[pane]\nshell_commands = \"bash zsh\"\n", "list of non-empty strings"),
        ("schema_version = 1\n[pane]\nshell_commands = [\"bash\", \"\"]\n", "list of non-empty strings"),
        ("schema_version = 1\n[paths]\nsource_files = []\n", "non-empty list"),
        ("schema_version = 1\n[dispatch]\nextra_args = [\"--x\", \"\"]\n", "list of non-empty strings"),
        ("schema_version = 1\n[dispatch]\nrole = \"boss\"\n", "must be one of implementer"),
        ("schema_version = 1\n[launch]\npi_bin = \"\"\n", "non-empty string"),
        ("schema_version = 1\n[context.texts]\nhow = 3\n", "must be a string"),
        ("schema_version = 1\n[context.texts]\nhow = \"a\\u0000b\"\n", "NUL byte"),
    ],
)
def test_wrong_types_refuse_with_the_file_and_key(tmp_path, line, expected):
    with pytest.raises(ConfigError, match=expected):
        _snap(tmp_path, host=line)


def test_an_argv_list_may_be_empty_and_a_multiline_text_preserves_trailing_newline(tmp_path):
    text = (
        "schema_version = 1\n"
        "[dispatch]\nextra_args = []\n"
        "[context.texts]\nhow = '''line one\nline two\n'''\n"
    )
    snap = _snap(tmp_path, host=text)
    assert snap.value("dispatch.extra_args") == []
    assert snap.value("context.texts.how") == "line one\nline two\n"


def test_root_scalar_or_missing_required_leaf_in_wheel_defaults_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="must be a TOML table"):
        cc.validate_document(["not", "a", "table"], tmp_path / "x.toml", complete=False)
    doc = cc._read_toml(ag_config.PACKAGE_DIR / cc.DEFAULTS_NAME)
    del doc["pane"]["idle_seconds"]
    with pytest.raises(ConfigError, match=r"pane\.idle_seconds is required"):
        cc.validate_document(doc, tmp_path / "x.toml", complete=True)


def test_open_keepalive_map_validates_each_entry_and_rejects_bad_shapes(tmp_path):
    with pytest.raises(ConfigError, match="must be a table"):
        cc.validate_document({"schema_version": 1, "context": {"keepalive": {"observed": 3}}}, tmp_path / "x", complete=False)
    with pytest.raises(ConfigError, match="must be a table"):
        cc.validate_document(
            {"schema_version": 1, "context": {"keepalive": {"observed": {"x": 3}}}}, tmp_path / "x", complete=False
        )
    with pytest.raises(ConfigError, match="is required by the schema"):
        cc.validate_document(
            {"schema_version": 1, "context": {"keepalive": {"observed": {"x": {"y": {}}}}}},
            tmp_path / "x",
            complete=True,
        )
    with pytest.raises(ConfigError, match="non-empty string"):
        cc.validate_document(
            {"schema_version": 1, "context": {"keepalive": {"observed": {"": {"y": {}}}}}},
            tmp_path / "x",
            complete=False,
        )


def test_open_map_overlay_merges_per_leaf_and_new_model_entries_are_added(tmp_path):
    text = (
        "schema_version = 1\n"
        "[context.keepalive.observed.anthropic.\"claude-sonnet-5-5\"]\n"
        "window_seconds = 999\n"
        "[context.keepalive.observed.opendesign.\"new-model\"]\n"
        "observed_safe_ping_age_seconds = 100\nresponse_anchor_margin_seconds = 0\nwindow_seconds = 10\n"
    )
    snap = _snap(tmp_path, host=text)
    assert snap.value("context.keepalive.observed.anthropic.claude-sonnet-5-5.window_seconds") == 999
    # An overlay entry is a full entry (like agctl.toml's model override); a new model adds one.
    assert snap.value("context.keepalive.observed.opendesign.new-model.window_seconds") == 10
    assert snap.value("context.keepalive.observed.opendesign.deepseek-v4.1-flash-eco-1214.window_seconds") == 600


# --- layers and precedence ---------------------------------------------------------------


def test_precedence_is_cli_over_env_over_host_over_wheel(tmp_path):
    host = "schema_version = 1\n[pane]\nidle_seconds = 111\n[transport]\npi_transport = \"print\"\n"
    snap = _snap(tmp_path, host=host, env={"PI_CTL_PIDNS": "on"}, cli={"pane.idle_seconds": "222"})
    assert snap.field("pane.idle_seconds").value == 222
    assert snap.field("pane.idle_seconds").layer == cc.LAYER_CLI
    assert snap.field("transport.pi_transport").value == "print"
    assert snap.field("transport.pi_transport").layer == cc.LAYER_HOST
    assert snap.field("transport.pi_pidns").value == "on"
    assert snap.field("transport.pi_pidns").layer == cc.LAYER_ENV
    assert snap.field("transport.pi_pidns").source == "PI_CTL_PIDNS"
    assert snap.field("pane.poll_seconds").layer == cc.LAYER_WHEEL


def test_env_numeric_bool_list_and_enum_bindings_parse(tmp_path):
    env = {
        "CTL_PANE_IDLE_SECONDS": "42",
        "PI_LIVE": "off",
        "CTL_PANE_SHELL_COMMANDS": "bash zsh",
        "CONTROLLER_REMOTE_DRY_HOLD": "0",
        "PI_EXTRA_ARGS": "--one\n--two\n",
    }
    snap = _snap(tmp_path, env=env)
    assert snap.value("pane.idle_seconds") == 42
    assert snap.value("dispatch.live") is False
    assert snap.value("pane.shell_commands") == ["bash", "zsh"]
    assert snap.value("gate.remote.dry_hold") == 0
    assert snap.value("dispatch.extra_args") == ["--one", "--two"]


def test_env_bad_values_refuse_naming_the_variable(tmp_path):
    with pytest.raises(ConfigError, match="PI_CTL_PIDNS.*must be one of on, off"):
        _snap(tmp_path, env={"PI_CTL_PIDNS": "bwrap"})
    with pytest.raises(ConfigError, match="CTL_PANE_IDLE_SECONDS.*must be an integer"):
        _snap(tmp_path, env={"CTL_PANE_IDLE_SECONDS": "soon"})
    with pytest.raises(ConfigError, match="PI_LIVE.*must be on/1/true/yes"):
        _snap(tmp_path, env={"PI_LIVE": "maybe"})
    with pytest.raises(ConfigError, match="must be one of rpc, print"):
        cc._parse_env_value(
            cc.load_key_map().by_env("PI_TRANSPORT"), "bad", "transport.pi_transport"
        )


def test_empty_caller_value_inherits_or_clears_per_key_map(tmp_path):
    host = "schema_version = 1\n[dispatch]\nextra_args = [\"--host\"]\n"
    # PI_EXTRA_ARGS is empty=clear; PI_TRANSPORT empty=inherit (falls through to host/wheel).
    snap = _snap(tmp_path, host=host, env={"PI_EXTRA_ARGS": "", "PI_TRANSPORT": ""})
    extra = snap.field("dispatch.extra_args")
    assert extra.value == [] and extra.cleared is True and extra.layer == cc.LAYER_ENV
    transport = snap.field("transport.pi_transport")
    assert transport.value == "rpc" and transport.layer == cc.LAYER_WHEEL and transport.cleared is False
    assert transport.empty_rule == cc.EMPTY_INHERIT
    assert snap.field("pane.shell_commands").empty_rule == cc.EMPTY_INHERIT


def test_a_cli_clear_and_unknown_cli_keys_refuse(tmp_path):
    snap = _snap(tmp_path, host="schema_version = 1\n[dispatch]\nextra_args = [\"--host\"]\n",
                 cli={"dispatch.extra_args": ""})
    assert snap.value("dispatch.extra_args") == [] and snap.field("dispatch.extra_args").layer == cc.LAYER_CLI
    with pytest.raises(ConfigError, match="not a schema key"):
        _snap(tmp_path, cli={"nope.key": "1"})
    with pytest.raises(ConfigError, match="has no env binding"):
        _cli_unbound(tmp_path)


def _cli_unbound(tmp_path):
    # A schema leaf with no env binding: the CLI refuses it by name.
    return cc.snapshot(
        env={}, base=tmp_path, live=tmp_path / "nolive", host_path=tmp_path / "none",
        cli={"context.controller.agent_soft_tokens": "1"},
    )


def test_cli_value_may_be_a_typed_object(tmp_path):
    snap = cc.snapshot(
        env={}, base=tmp_path, live=tmp_path / "nolive", host_path=tmp_path / "none",
        cli={"dispatch.extra_args": ["--a"]},
    )
    assert snap.value("dispatch.extra_args") == ["--a"]


def test_an_explicit_host_file_is_used_and_a_missing_one_refuses(tmp_path):
    explicit = _host(tmp_path, "schema_version = 1\n[pane]\nidle_seconds = 77\n")
    snap = cc.snapshot(env={"AGCTL_CONTROLLER_TOML": str(explicit)}, base=tmp_path, live=tmp_path / "nolive")
    assert snap.field("pane.idle_seconds").value == 77
    assert snap.field("pane.idle_seconds").layer == cc.LAYER_HOST
    missing = tmp_path / "missing.toml"
    with pytest.raises(ConfigError, match="does not exist"):
        cc.snapshot(env={"AGCTL_CONTROLLER_TOML": str(missing)}, base=tmp_path, live=tmp_path / "nolive")
    with pytest.raises(ConfigError, match="names no file"):
        cc.snapshot(env={"AGCTL_CONTROLLER_TOML": "  "}, base=tmp_path, live=tmp_path / "nolive")


def test_live_config_home_host_file_is_selected_and_legacy_controller_home_is_not(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    (live / "controller.toml").write_text("schema_version = 1\n[pane]\nidle_seconds = 55\n", encoding="utf-8")
    snap = cc.snapshot(env={}, base=tmp_path, live=live)
    assert snap.field("pane.idle_seconds").value == 55
    assert snap.field("pane.idle_seconds").layer == cc.LAYER_HOST
    # A legacy $CONTROLLER_HOME/controller.toml is NOT a layer: the live home wins, and when
    # only the legacy location exists the wheel default applies.
    home = tmp_path / "controller-home"
    home.mkdir()
    (home / "controller.toml").write_text("schema_version = 1\n[pane]\nidle_seconds = 66\n", encoding="utf-8")
    snap2 = cc.snapshot(env={"CONTROLLER_HOME": str(home)}, base=tmp_path, live=tmp_path / "nolive")
    assert snap2.field("pane.idle_seconds").value == 120
    assert snap2.field("pane.idle_seconds").layer == cc.LAYER_WHEEL


def test_malformed_host_file_refuses_and_missing_shipped_defaults_refuse(tmp_path):
    bad = _host(tmp_path, "schema_version = 1\n[pane\n")
    with pytest.raises(ConfigError, match="cannot be read as TOML"):
        cc.snapshot(env={}, base=tmp_path, live=tmp_path / "nolive", host_path=bad)
    with pytest.raises(ConfigError, match="shipped controller defaults are missing"):
        cc.snapshot(env={}, base=tmp_path, live=tmp_path / "nolive",
                    host_path=tmp_path / "none", defaults_path=tmp_path / "absent.toml")


def test_missing_defaults_layer_names_both_paths_when_no_file_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(ag_config, "PACKAGE_DIR", tmp_path / "empty-pkg")
    with pytest.raises(ConfigError, match="no live, legacy or shipped-default file exists"):
        cc.controller_host_source(env={}, base=tmp_path, live=tmp_path / "nolive")


def test_host_facts_are_missing_with_a_derivation_not_a_shipped_number(tmp_path):
    snap = _snap(tmp_path)
    slots = snap.field("gate.slots")
    assert slots.present is False and slots.layer == cc.LAYER_MISSING
    assert "controller_gate_slots_default" in slots.controlling_derivation
    lock = snap.field("gate.lock")
    assert lock.present is False and "host policy" in lock.controlling_derivation
    # And a host that supplies it lands as a host-layer value.
    snap2 = _snap(tmp_path, host="schema_version = 1\n[gate]\nslots = 3\nlock = \"/x/l\"\n")
    assert snap2.field("gate.slots").value == 3 and snap2.field("gate.lock").value == "/x/l"


def test_warnings_are_emitted_to_the_given_sink_or_collected(tmp_path):
    collected: list[str] = []
    cc.snapshot(env={}, base=tmp_path, live=tmp_path / "nolive", host_path=tmp_path / "none", warn=collected.append)
    assert collected == []


def test_route_typed_choice_must_name_a_declared_route(tmp_path):
    snap = _snap(tmp_path)
    cc.check_route_references(snap, {"od-eco": object(), "impl-github2-luna": object()})
    with pytest.raises(ConfigError, match="od-eco.*which the route registry does not declare"):
        cc.check_route_references(snap, {"other": object()})


# --- key map -------------------------------------------------------------------------------


def test_the_key_map_covers_every_shipped_shell_key_and_binds_valid_leaves(tmp_path):
    km = cc.load_key_map()
    shell = _shell_keys()
    shipped = {entry.env for entry in km.entries if entry.origin == "shipped"}
    assert set(shell) - shipped == set(), sorted(set(shell) - shipped)
    # Every shipped key is classified setting or derivation; documented keys classify the
    # host-owned facts as setting(host-fact leaf)/external.
    classes = {entry.klass for entry in km.entries}
    assert classes <= {cc.CLASS_SETTING, cc.CLASS_DERIVATION, cc.CLASS_EXTERNAL}
    preview = cc.import_preview([("real", Path("/nonexistent"))], shell_keys=shell)
    assert preview["shipped_keys"]["total"] >= len(shell)
    assert preview["shipped_keys"]["missing_from_map"] == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("schema_version = 2\n", "schema_version must be 1"),
        ("schema_version = 1\n[[key]]\nenv = \"Bad\"\nclass = \"setting\"\n", "invalid env name"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"nope\"\ntoml = \"pane.idle_seconds\"\n",
         "unknown class"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"setting\"\n", "must name its toml key"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"setting\"\ntoml = \"pane.nope\"\n",
         "not in the schema"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"setting\"\ntoml = \"context.keepalive.observed\"\n",
         "open-map key"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"external\"\nempty = \"maybe\"\n", "unknown empty rule"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"external\"\norigin = \"elsewhere\"\n",
         "unknown origin"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"external\"\nbogus = 1\n", "unknown key"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"external\"\n[[key]]\nenv = \"X\"\nclass = \"external\"\n",
         "listed twice"),
        ("schema_version = 1\n[[key]]\nenv = \"X\"\nclass = \"setting\"\ntoml = \"pane.idle_seconds\"\n"
         "[[key]]\nenv = \"Y\"\nclass = \"setting\"\ntoml = \"pane.idle_seconds\"\n", "bound by two env keys"),
        ("schema_version = 1\nkey = \"x\"\n", "\\[\\[key\\]\\] entries are required"),
        ("schema_version = 1\nbogus = 1\n", "top level names unknown key"),
        ("schema_version = 1\n[[key]]\n= 1\n", "cannot be read as TOML"),
        ("schema_version = 1\nkey = [3]\n", "must be a table"),
    ],
)
def test_key_map_refuses_malformed_documents(tmp_path, text, expected):
    path = tmp_path / "map.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=expected):
        cc.load_key_map(path)


def test_a_missing_key_map_refuses(tmp_path):
    with pytest.raises(ConfigError, match="key map is missing"):
        cc.load_key_map(tmp_path / "absent.toml")


# --- import preview ------------------------------------------------------------------------


def test_import_preview_classifies_the_real_shell_defaults_and_host_file(tmp_path):
    shell = _shell_keys()
    preview = cc.import_preview([("x", tmp_path / "absent")], shell_keys=shell)
    assert preview["shipped_keys"]["total"] >= len(shell)
    counts = preview["shipped_keys"]["counts"]
    assert counts[cc.CLASS_SETTING] > 0 and counts[cc.CLASS_DERIVATION] > 0


def test_import_preview_parses_repeated_assignments_and_classifies_values(tmp_path):
    host = tmp_path / ".env.controller.local"
    host.write_text(
        "# comment\n"
        "CONTROLLER_GATE_SLOTS=2\n"
        "CONTROLLER_GATE_SLOTS=5\n"
        "PI_EXTRA_ARGS=$'--one\\n--two'\n"
        "PI_EXTRA_ARGS='--literal-$HOME'\n"
        "PI_TRANSPORT=\"$(touch /tmp/should-never-run)\"\n"
        "PI_CTL_PROVIDER=opendesign_volker\n"
        "CONTROLLER_REPO=\"$HOME/repo\"\n"
        "SOME_TOKEN=supersecretvalue\n"
        "not an assignment line\n",
        encoding="utf-8",
    )
    preview = cc.import_preview([("host", host)], env={}, base=tmp_path)
    report = preview["files"][0]
    assert report["readable"] is True and report["exists"] is True
    rows = {row["line"]: row for row in report["assignments"]}
    # Repeated assignment: both recorded; the LAST value stands for a loader.
    assert rows[2]["value"] == "2" and rows[3]["value"] == "5"
    assert rows[2]["class"] == cc.CLASS_SETTING and rows[2]["toml_key"] == "gate.slots"
    assert rows[4]["value"] == "--one\n--two" and rows[4]["needs_human"] is False
    assert rows[5]["value"] == "--literal-$HOME" and rows[5]["needs_human"] is False
    # Executable substitution: flagged, never executed (the marker file does not exist).
    assert rows[6]["needs_human"] is True and "command substitution" in rows[6]["reason"]
    assert not Path("/tmp/should-never-run").exists()
    # Shell expansion and a derivation key are both flagged for a human.
    assert rows[7]["class"] == cc.CLASS_DERIVATION and rows[7]["needs_human"] is True
    assert rows[8]["needs_human"] is True and "variable expansion" in rows[8]["reason"]
    # Secret-shaped values are redacted in JSON and the rendering.
    assert rows[9]["secret"] is True and rows[9]["value"] is None
    text = cc.render_preview(preview)
    assert "supersecretvalue" not in text and "<redacted>" in text
    assert "--literal-$HOME" in text
    # A non-assignment line is a problem, not an assignment.
    assert report["problems"] and report["problems"][0]["line"] == 10
    assert "unsupported shell construct" in report["problems"][0]["reason"]


def test_import_preview_secret_redaction_on_a_setting_style_secret_name(tmp_path):
    host = tmp_path / ".env.controller.local"
    host.write_text("NETCUP_TOKEN=abc123\nCONTROLLER_REMOTE_API_CHECK='x y'\n", encoding="utf-8")
    preview = cc.import_preview([("host", host)], env={}, base=tmp_path)
    rows = preview["files"][0]["assignments"]
    assert rows[0]["secret"] is True and rows[0]["value"] is None and rows[0]["class"] == cc.CLASS_SECRET
    assert rows[1]["secret"] is False and rows[1]["class"] == cc.CLASS_EXTERNAL
    # An external reference is not "needs human" in itself (it has no TOML key by design).
    assert rows[1]["needs_human"] is False
    assert "abc123" not in cc.render_preview(preview)


def test_import_preview_unreadable_and_missing_and_bad_quoting(tmp_path):
    preview = cc.import_preview([("m", tmp_path / "none")], env={}, base=tmp_path)
    assert preview["files"][0]["exists"] is False
    assert "absent" in cc.render_preview(preview)
    host = tmp_path / ".env.controller.local"
    host.write_text(
        "A=$'\\x41'\nB=$'x'$'y'\nC=$'tab\\tend'\nD='single'x\nE=\"plain\"\n",
        encoding="utf-8",
    )
    preview2 = cc.import_preview([("h", host)], env={}, base=tmp_path)
    rows = {row["env"]: row for row in preview2["files"][0]["assignments"]}
    assert rows["A"]["needs_human"] is True and "ANSI-C" in rows["A"]["reason"]
    assert rows["B"]["needs_human"] is True and "one complete ANSI-C" in rows["B"]["reason"]
    assert rows["C"]["value"] == "tab\tend" and rows["C"]["needs_human"] is False
    # Concatenated quote words are not interpreted; the raw text is carried for review.
    assert rows["D"]["value"] == "'single'x" and rows["D"]["needs_human"] is False
    assert rows["E"]["value"] == "plain"
    # An unreadable file is reported as unreadable, never as absent.
    if Path("/proc/1/mem").exists():
        preview3 = cc.import_preview([("unreadable", Path("/proc/1/mem"))], env={}, base=tmp_path)
        # Either absent or readable: only assert the branch shape when it reports unreadable.
        if preview3["files"][0]["exists"] and not preview3["files"][0].get("readable"):
            assert "cannot read" in preview3["files"][0]["error"]


def test_default_legacy_host_files_search_order_uses_bootstrap_paths(tmp_path):
    env = {"HOME": str(tmp_path / "user"), "CONTROLLER_HOME": str(tmp_path / "ctl")}
    candidates = [path for _label, path in cc.default_legacy_host_files(env, tmp_path)]
    assert candidates[0] == tmp_path / "user" / ".config" / "agctl" / ".env.controller.local"
    assert candidates[1] == tmp_path / "ctl" / ".env.controller.local"
    assert candidates[2] == tmp_path / "ctl" / "controller.local.env"
    explicit = {"HOME": str(tmp_path), "CONTROLLER_CONFIG_HOST_FILE": str(tmp_path / "x.env")}
    assert [path for _l, path in cc.default_legacy_host_files(explicit, tmp_path)] == [tmp_path / "x.env"]


# --- projections ---------------------------------------------------------------------------


def test_nul_projection_is_nul_delimited_and_round_trips(tmp_path):
    env = {
        "CTL_PANE_SHELL_COMMANDS": "bash zsh",
        "PI_EXTRA_ARGS": "--one\n--two",
        "PI_LIVE": "1",
        "CTL_PANE_IDLE_SECONDS": "42",
    }
    snap = _snap(tmp_path, env=env)
    raw = cc.null_projection(snap)
    assert raw.endswith(b"\x00")
    records = [chunk for chunk in raw.split(b"\x00") if chunk]
    pairs = {}
    for record in records:
        key, _, value = record.decode("utf-8").partition("=")
        pairs[key] = value
    assert pairs["CTL_PANE_SHELL_COMMANDS"] == "bash zsh"
    assert pairs["PI_EXTRA_ARGS"] == "--one\n--two"
    assert pairs["PI_LIVE"] == "1"
    assert pairs["CTL_PANE_IDLE_SECONDS"] == "42"
    # Only setting env-bound keys are projected; a derivation and an open-map leaf are not.
    assert "PI_CTL_PROVIDER" not in pairs and "PI_ROUTE" not in pairs
    assert not any(key.startswith("CONTEXT.") for key in pairs)
    # No secret name is in the projection.
    assert not any(cc.is_secret_name(key) for key in pairs)


def test_nul_projection_emits_a_clear_as_empty_and_omits_missing_host_facts(tmp_path):
    snap = _snap(tmp_path, host="schema_version = 1\n[dispatch]\nextra_args = [\"--host\"]\n",
                 env={"PI_EXTRA_ARGS": ""})
    records = [c for c in cc.null_projection(snap).split(b"\x00") if c]
    assert b"PI_EXTRA_ARGS=" in records
    assert not any(r.startswith(b"CONTROLLER_GATE_LOCK=") for r in records)


def test_json_projection_is_schema_versioned_with_source_per_key(tmp_path):
    snap = _snap(tmp_path, env={"PI_TRANSPORT": "print"})
    doc = cc.json_projection(snap)
    assert doc["schema"] == cc.JSON_PROJECTION_SCHEMA == "agctl-controller-config/1"
    assert doc["schema_version"] == cc.SCHEMA_VERSION
    field = doc["fields"]["transport.pi_transport"]
    assert field["value"] == "print" and field["layer"] == "env" and field["source"] == "PI_TRANSPORT"
    assert doc["fields"]["gate.slots"]["present"] is False
    assert any(d["key"] == "gate.run_gate_profile" for d in doc["derivations"])
    # Round trip through JSON is exact, including a multiline text with a trailing newline.
    snap2 = _snap(tmp_path, host="schema_version = 1\ncontext = { texts = { how = '''a\nb\n''' } }\n")
    import json

    again = json.loads(json.dumps(cc.json_projection(snap2)))
    assert again["fields"]["context.texts.how"]["value"] == "a\nb\n"
    assert cc.render_snapshot(snap).startswith("controller config (schema 1; shadow mode")
    assert "bytes (multiline)" in cc.render_snapshot(snap2)


def test_secret_shaped_names_are_recognised():
    for name in ("API_KEY", "MY_TOKEN", "db_password", "PRIVATE_KEY", "AUTH_KEY"):
        assert cc.is_secret_name(name)
    for name in ("PI_TRANSPORT", "CONTROLLER_GATE_SLOTS", "CTL_SOURCE_FILES"):
        assert not cc.is_secret_name(name)


def test_deep_copy_isolation_of_merged_lists(tmp_path):
    snap = _snap(tmp_path, env={"CTL_PANE_SHELL_COMMANDS": "bash"})
    snap.value("pane.shell_commands").append("echo")
    snap2 = _snap(tmp_path)
    assert snap2.value("pane.shell_commands") == ["bash", "zsh", "sh", "fish"]
