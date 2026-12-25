"""The delegated CLI reads named files, emits stable schemas and writes nothing."""

from __future__ import annotations

import io
import json
import socket
from argparse import Namespace
from pathlib import Path

import pytest
from cli_extended import CliIdentity

from agctl import config as ag_config
from agctl.cli import build_cli
from agctl.context.pi_session import read_pi_session_events
from agctl.context.verbs import _advice_inputs, load_scenarios


def _app():
    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _run(app, argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    status = app.run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def test_analyze_emits_the_reference_batch_schema_and_numbers(context_examples, isolated_controller_home, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    app = _app()
    status, stdout, stderr = _run(
        app,
        ["context", "analyze", "--scenario", str(context_examples / "scenarios.json"), "--json"],
    )

    report = json.loads(stdout)
    assert status == 0 and stderr == ""
    assert report["schema"] == "compaction-batch/1"
    assert len(report["results"]) == 3
    assert report["results"][0]["orientation"]["ready_context"] == 70000
    assert report["results"][0]["orientation"]["cost_usd"] == pytest.approx(0.02313)
    assert report["results"][0]["schema"] == "compaction-simulation/1"
    assert list(isolated_controller_home.iterdir()) == []


def test_analyze_json_is_byte_identical_at_repeated_runs(context_examples, isolated_controller_home):
    argv = ["context", "analyze", "--scenario", str(context_examples / "scenarios.json"), "--json"]
    first = _run(_app(), argv)
    second = _run(_app(), argv)

    assert first[0] == second[0] == 0
    assert first[1] == second[1]
    assert first[2] == second[2] == ""


def test_analyze_single_scenario_interval_sweep_renders_feasible_and_infeasible_rows(context_examples, tmp_path):
    one = json.loads((context_examples / "scenarios.json").read_text(encoding="utf-8"))["scenarios"][0]
    path = tmp_path / "one-scenario.json"
    path.write_text(json.dumps(one), encoding="utf-8")
    status, stdout, stderr = _run(
        _app(), ["context", "analyze", "--scenario", str(path), "--interval", "1", "--interval", "10000"]
    )

    assert status == 0 and stderr == ""
    assert "interval=1: $" in stdout
    assert "interval=10000: infeasible (" in stdout


def test_load_scenarios_refuses_empty_or_extra_batch_keys(tmp_path):
    for data in ({"scenarios": []}, {"scenarios": [], "other": 1}):
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(ValueError, match="nonempty scenarios array"):
            load_scenarios(path)


def test_load_scenarios_accepts_single_and_batch_files(context_examples, tmp_path):
    batch = load_scenarios(context_examples / "scenarios.json")
    single_data = json.loads((context_examples / "scenarios.json").read_text(encoding="utf-8"))["scenarios"][0]
    single_path = tmp_path / "single.json"
    single_path.write_text(json.dumps(single_data), encoding="utf-8")
    single = load_scenarios(single_path)

    assert [scenario.name for scenario in batch] == [
        "controller (illustrative)",
        "implementer (synthetic)",
        "reviewer (synthetic)",
    ]
    assert len(single) == 1 and single[0].name == batch[0].name


def test_advise_emits_reference_advice_and_is_deterministic(
    context_examples, isolated_controller_home, monkeypatch
):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    argv = [
        "context",
        "advise",
        "--config",
        str(context_examples / "advice.json"),
        "--events",
        str(context_examples / "events.jsonl"),
        "--session",
        "impl-live",
        "--json",
    ]
    first = _run(_app(), argv)
    second = _run(_app(), argv)
    report = json.loads(first[1])

    assert first[0] == second[0] == 0
    assert first[1] == second[1]
    assert report["schema"] == "compaction-advice/1"
    assert report["urgency"] == "yield_at_boundary"
    assert report["growth"]["mean"] == 2640
    assert report["growth"]["p90"] == 4200
    assert report["successor"]["ready_context"] == 45000
    assert report["renewal"]["threshold_tokens"] == 171720
    assert report["session"]["availability"]["growth"]["state"] == "available"
    assert list(isolated_controller_home.iterdir()) == []


def test_advise_pi_session_matches_normalized_events_and_keeps_schema(
    context_examples, isolated_controller_home, tmp_path
):
    pi_session = Path(__file__).parent / "fixtures" / "pi-session-v3.jsonl"
    normalized_events = tmp_path / "normalized-events.jsonl"
    events = read_pi_session_events(pi_session, "implementer")
    normalized_events.write_text(
        "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events),
        encoding="utf-8",
    )
    common = [
        "context",
        "advise",
        "--config",
        str(context_examples / "advice-pi.json"),
        "--json",
    ]

    pi_first = _run(
        _app(), [*common, "--pi-session", str(pi_session), "--role", "implementer"]
    )
    pi_second = _run(
        _app(), [*common, "--pi-session", str(pi_session), "--role", "implementer"]
    )
    pi_with_matching_id = _run(
        _app(),
        [
            *common,
            "--pi-session",
            str(pi_session),
            "--role",
            "implementer",
            "--session",
            "synthetic-pi-session",
        ],
    )
    explicit = _run(
        _app(), [*common, "--events", str(normalized_events), "--session", "synthetic-pi-session"]
    )

    assert pi_first == pi_second == pi_with_matching_id == explicit
    assert json.loads(pi_first[1])["schema"] == "compaction-advice/1"
    assert json.loads(pi_first[1])["session"]["phase"] == "productive"


def test_advise_pi_session_role_and_source_options_are_validated(
    context_examples, isolated_controller_home
):
    common = ["context", "advise", "--config", str(context_examples / "advice.json")]
    status, _, error = _run(_app(), [*common, "--pi-session", "missing-role.json"])
    assert status == 2
    assert "--role" in error and "--pi-session" in error and "required" in error
    assert "missing-role.json" in error

    status, _, error = _run(
        _app(), [*common, "--events", str(context_examples / "events.jsonl"), "--role", "reviewer"]
    )
    assert status == 2 and "--role requires --pi-session or --claude-session" in error

    status, _, error = _run(_app(), [*common, "--events", str(context_examples / "events.jsonl")])
    assert status == 2 and "--session is required with --events" in error

    status, _, error = _run(_app(), common)
    assert status == 2 and "one of the arguments --events --pi-session --claude-session is required" in error

    pi_session = Path(__file__).parent / "fixtures" / "pi-session-v3.jsonl"
    status, _, error = _run(
        _app(),
        [
            *common,
            "--pi-session",
            str(pi_session),
            "--role",
            "implementer",
            "--session",
            "different-session",
        ],
    )
    assert status == 2 and "not 'different-session'" in error
    assert pi_session.name in error

    status, _, error = _run(
        _app(),
        [
            *common,
            "--events",
            str(context_examples / "events.jsonl"),
            "--pi-session",
            "also-session.jsonl",
            "--role",
            "reviewer",
        ],
    )
    assert status == 2 and "not allowed with argument" in error


def test_advise_pi_session_refusals_keep_file_line_and_exit_two(
    context_examples, isolated_controller_home
):
    common = ["context", "advise", "--config", str(context_examples / "advice.json")]
    cases = (
        ("pi-session-unknown-version.jsonl", 1, "unsupported session version 99"),
        (
            "pi-session-missing-model.jsonl",
            2,
            "no model_change before the first assistant request",
        ),
    )
    fixture_dir = Path(__file__).parent / "fixtures"
    for name, line_number, message in cases:
        path = fixture_dir / name
        status, _, error = _run(
            _app(),
            [
                *common,
                "--pi-session",
                str(path),
                "--role",
                "implementer",
            ],
        )
        assert status == 2
        assert f"{path}:line {line_number}:" in error
        assert message in error


def test_advise_uses_selected_agctl_role_profile_for_missing_facts(context_examples, isolated_controller_home):
    (isolated_controller_home / ag_config.TOML_NAME).write_text(
        "[context]\nmin_growth_samples = 5\n"
        "[[role_profile]]\n"
        'id = "impl"\nrole = "implementer"\nmodel = "illustrative-deepseek"\n'
        'effort = "high"\ncontext_window = 320000\noutput_reserve = 8000\n'
        "fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n"
        "history_miss_fraction = 0\n",
        encoding="utf-8",
    )
    advice_config = isolated_controller_home / "advice.json"
    advice_config.write_text(
        json.dumps({"successor": {"ready_context": 45000, "orientation_cost_usd": 0.015}}),
        encoding="utf-8",
    )

    status, stdout, stderr = _run(
        _app(),
        [
            "context",
            "advise",
            "--config",
            str(advice_config),
            "--events",
            str(context_examples / "events.jsonl"),
            "--session",
            "impl-live",
            "--profile",
            "impl",
            "--json",
        ],
    )
    report = json.loads(stdout)

    assert status == 0 and stderr == ""
    assert report["profile"] == {
        "id": "impl",
        "role": "implementer",
        "model": "illustrative-deepseek",
        "effort": "high",
    }
    assert report["urgency"] == "yield_at_boundary"


def test_profile_fills_missing_pricing_fields_and_explicit_json_wins(context_examples, isolated_controller_home):
    (isolated_controller_home / ag_config.TOML_NAME).write_text(
        '[[role_profile]]\n'
        'id = "impl"\nrole = "implementer"\nmodel = "illustrative-deepseek"\n'
        'effort = "high"\ncontext_window = 320000\noutput_reserve = 8000\n'
        'fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n'
        'history_miss_fraction = 0\n',
        encoding="utf-8",
    )
    config_path = isolated_controller_home / "advice.json"
    config_path.write_text(
        json.dumps({"pricing": {"fresh": 0.31}, "context_window": 300000}),
        encoding="utf-8",
    )

    values, _, profile = _advice_inputs(
        Namespace(config=str(config_path), profile="impl"),
        env={"CONTROLLER_HOME": str(isolated_controller_home)},
    )

    assert profile is not None
    assert values["pricing"] == {"fresh": 0.31, "cache_read": 0.006, "output": 1.20}
    assert values["context_window"] == 300000
    assert values["output_reserve"] == 8000


def test_profile_pricing_resolves_from_the_shipped_model_table_with_factor(
    context_examples, isolated_controller_home, isolated_user_home
):
    # DEC-016: a profile names the model only; its price is the table's effective rate. The
    # eco model carries factor 0.27, so 0.30/1.20/0.006 effective to 0.081/0.324/0.00162.
    live = isolated_user_home / ".config" / ag_config.CONFIG_DIR_NAME
    live.mkdir(parents=True)
    (live / "models.toml").write_text(
        'schema_version = 1\n'
        '[model."deepseek-v4.1-flash-eco-1214"]\n'
        "input = 0.30\noutput = 1.20\ncache_read = 0.006\nfactor = 0.27\n",
        encoding="utf-8",
    )
    (isolated_controller_home / ag_config.TOML_NAME).write_text(
        '[[role_profile]]\n'
        'id = "impl"\nrole = "implementer"\nmodel = "deepseek-v4.1-flash-eco-1214"\n'
        'effort = "high"\ncontext_window = 320000\noutput_reserve = 8000\n'
        "history_miss_fraction = 0\n",
        encoding="utf-8",
    )
    config_path = isolated_controller_home / "advice.json"
    config_path.write_text(json.dumps({}), encoding="utf-8")

    values, _, profile = _advice_inputs(
        Namespace(config=str(config_path), profile="impl"),
        env={"CONTROLLER_HOME": str(isolated_controller_home)},
    )

    assert profile is not None
    assert values["pricing"] == pytest.approx(
        {"fresh": 0.081, "cache_read": 0.00162, "output": 0.324}
    )
    # Explicit JSON pricing still wins over the table-derived profile price.
    config_path.write_text(json.dumps({"pricing": {"fresh": 0.5}}), encoding="utf-8")
    explicit, _, _ = _advice_inputs(
        Namespace(config=str(config_path), profile="impl"),
        env={"CONTROLLER_HOME": str(isolated_controller_home)},
    )
    assert explicit["pricing"]["fresh"] == 0.5
    assert explicit["pricing"]["output"] == pytest.approx(0.324)


def test_advise_profile_mismatch_and_unknown_session_refuse_with_exit_two(context_examples, isolated_controller_home):
    (isolated_controller_home / ag_config.TOML_NAME).write_text(
        "[[role_profile]]\n"
        'id = "other"\nrole = "reviewer"\nmodel = "different-model"\n'
        'effort = "medium"\ncontext_window = 320000\noutput_reserve = 8000\n'
        "fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n"
        "history_miss_fraction = 0\n",
        encoding="utf-8",
    )
    advice_config = context_examples / "advice.json"
    common = [
        "context", "advise", "--config", str(advice_config),
        "--events", str(context_examples / "events.jsonl"), "--json",
    ]

    status, _, error = _run(_app(), [*common, "--session", "impl-live", "--profile", "missing"])
    assert status == 2
    assert "role_profile" in error and "missing" in error
    status, _, error = _run(_app(), [*common, "--session", "impl-live", "--profile", "other"])
    assert status == 2
    assert "role_profile" in error and "different-model" in error
    status, _, error = _run(_app(), [*common, "--session", "absent", "--profile", "other"])
    assert status == 2
    assert "unknown session 'absent'" in error


def test_replay_json_and_human_outputs_name_the_schema_and_infeasibility(
    context_examples, isolated_controller_home, monkeypatch, tmp_path
):
    run_cwd = tmp_path / "run-cwd"
    run_cwd.mkdir()
    monkeypatch.chdir(run_cwd)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    config = str(context_examples / "replay.json")
    first = _run(_app(), ["context", "replay", "--config", config, "--json"])
    second = _run(_app(), ["context", "replay", "--config", config, "--json"])
    status, stdout, stderr = first
    report = json.loads(stdout)
    assert status == 0 and stderr == ""
    assert first == second
    assert report["schema"] == "compaction-boundary-replay/1"
    assert report["policies"]["never"]["feasible"] is False
    assert report["policies"]["never"]["reason"]

    status, human, stderr = _run(_app(), ["context", "replay", "--config", config])
    assert status == 0 and stderr == ""
    assert "never: infeasible (" in human
    assert "hindsight_oracle: $" in human
    assert list(run_cwd.iterdir()) == []
    assert list(isolated_controller_home.iterdir()) == []


def test_cli_help_registers_the_three_read_only_verbs():
    status, output, error = _run(_app(), ["context", "--help"])

    assert status == 0 and error == ""
    assert "analyze" in output and "advise" in output and "replay" in output
    for command in ("analyze", "advise", "replay"):
        status, output, error = _run(_app(), ["context", command, "--help"])
        assert status == 0 and error == ""
        assert "--json" in output


def test_context_verbs_return_usage_errors_for_invalid_advice_replay_and_interval_inputs(
    context_examples, tmp_path
):
    status, _, error = _run(
        _app(),
        [
            "context", "analyze", "--scenario", str(context_examples / "scenarios.json"),
            "--interval", "0",
        ],
    )
    assert status == 2
    assert "interval must be positive" in error

    advice_path = tmp_path / "not-an-object.json"
    advice_path.write_text("[]", encoding="utf-8")
    status, _, error = _run(
        _app(),
        [
            "context", "advise", "--config", str(advice_path),
            "--events", str(context_examples / "events.jsonl"), "--session", "impl-live",
        ],
    )
    assert status == 2
    assert "advice config must be an object" in error

    replay_path = tmp_path / "invalid-replay.json"
    replay_path.write_text("{}", encoding="utf-8")
    status, _, error = _run(_app(), ["context", "replay", "--config", str(replay_path)])
    assert status == 2
    assert "invalid replay config" in error


def _profile_toml(tmp_path: Path, *, hint: str = "compact_hint_percent = 60") -> Path:
    path = tmp_path / "agctl.toml"
    path.write_text(
        "[[role_profile]]\n"
        'id = "impl-deepseek"\n'
        'role = "implementer"\n'
        'model = "illustrative-deepseek"\n'
        'effort = "high"\n'
        "context_window = 320000\n"
        "output_reserve = 8000\n"
        "fresh = 0.30\n"
        "cache_read = 0.006\n"
        "output = 1.20\n"
        "history_miss_fraction = 0\n"
        f"{hint}\n",
        encoding="utf-8",
    )
    return path


def test_hint_json_reports_the_declared_profile_percent_and_tokens(tmp_path, monkeypatch):
    path = _profile_toml(tmp_path)
    monkeypatch.setenv("AGCTL_TOML", str(path))
    app = _app()
    status, stdout, stderr = _run(app, ["context", "hint", "--profile", "impl-deepseek", "--json"])

    assert status == 0 and stderr == ""
    hint = json.loads(stdout)
    assert hint["schema"] == "context-hint/1"
    assert hint["percent"] == 60
    assert hint["tokens"] == 192000
    assert hint["source"] == "role_profile"
    assert hint["profile"] == "impl-deepseek"


def test_hint_env_prints_one_eval_able_assignment(tmp_path, monkeypatch):
    monkeypatch.setenv("AGCTL_TOML", str(_profile_toml(tmp_path)))
    status, stdout, stderr = _run(_app(), ["context", "hint", "--profile", "impl-deepseek", "--env"])

    assert status == 0 and stderr == ""
    assert stdout == "AGCTL_CTX_COMPACT_HINT=60\n"


def test_hint_without_json_or_env_names_the_profile_and_its_source(tmp_path, monkeypatch):
    # Three output modes exist and the human one is the DEFAULT; a caller that
    # pipes `--json` or `--env` everywhere never exercises it.
    monkeypatch.setenv("AGCTL_TOML", str(_profile_toml(tmp_path)))
    status, stdout, stderr = _run(_app(), ["context", "hint", "--profile", "impl-deepseek"])

    assert status == 0 and stderr == ""
    assert "compact hint 60% = 192000 of 320000 tokens" in stdout
    assert "impl-deepseek" in stdout
    assert "source role_profile" in stdout


def test_hint_refuses_an_unknown_profile_and_a_profile_without_a_hint(tmp_path, monkeypatch):
    monkeypatch.setenv("AGCTL_TOML", str(_profile_toml(tmp_path)))
    status, stdout, stderr = _run(_app(), ["context", "hint", "--profile", "nope"])

    assert status == 2 and stdout == ""
    assert "does not declare profile" in stderr

    monkeypatch.setenv("AGCTL_TOML", str(_profile_toml(tmp_path, hint="")))
    status, stdout, stderr = _run(_app(), ["context", "hint", "--profile", "impl-deepseek"])

    assert status == 2 and stdout == ""
    assert "declares no compact_hint_percent" in stderr


def test_hint_refuses_a_percent_that_crosses_the_output_reserve(tmp_path, monkeypatch):
    path = _profile_toml(tmp_path, hint="compact_hint_percent = 99")
    monkeypatch.setenv("AGCTL_TOML", str(path))
    status, stdout, stderr = _run(_app(), ["context", "hint", "--profile", "impl-deepseek"])

    assert status == 2 and stdout == ""
    assert "above the usable window" in stderr


def test_a_superscript_start_point_reaches_the_options_own_message(context_examples,
                                                                  isolated_controller_home):
    """AGC-58 item 8: ``str.isdigit`` accepts characters ``int`` cannot read.

    A caller passing a Unicode digit the ``int`` constructor rejects (``'²'``) used to reach a
    bare ``int()`` ValueError, surfaced as ``invalid literal for int() with base 10`` -- a
    message about Python's constructor, not about ``--start-point``. The predicate is now
    ``isdecimal`` (exactly "int() will accept it"), so the value travels to the adapter as a
    uuid and the refusal is the adapter's own sentence.
    """

    fixture = Path(__file__).parent / "fixtures" / "claude-session-clean.jsonl"
    common = ["context", "advise", "--config", str(context_examples / "advice.json"),
              "--claude-session", str(fixture), "--role", "reviewer"]
    status, stdout, stderr = _run(_app(), [*common, "--start-point", "²"])

    assert status == 2 and stdout == ""
    assert "matches no entry in the transcript" in stderr
    assert "invalid literal for int()" not in stderr
