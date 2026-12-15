"""The live effort-introspection adapter (AGC-6, DESIGN §5.4 source 2).

Every case here is about ONE decision: does this module report what the harness actually
said, and does it refuse to invent an answer when the harness said nothing usable. The
`run` seam is used throughout -- a witness that spawned a real `pi` would depend on a
credential, a network and a subscription, which is the opposite of a test.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from agctl import pi_rpc


def _response(request_id: str, command: str, **fields) -> str:
    return json.dumps(
        {"id": request_id, "type": "response", "command": command, **fields},
        sort_keys=True,
    )


def _good_answer(levels: list[str] | None = None) -> str:
    """The measured shape of a real `gpt-6-luna` answer (pi 1.10.0, 2026-12-15)."""

    picked = ["off", "minimal", "low", "medium", "high", "xhigh", "max"] if levels is None else levels
    return "\n".join(
        [
            _response(pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
                      success=True, data={"levels": picked}),
            # A real pi interleaves events with responses; they must not be read as answers.
            '{"type":"thinking_level_changed","level":"medium"}',
            _response(pi_rpc.SET_MODEL_REQUEST_ID, pi_rpc.SET_MODEL, success=True, data={"id": "m"}),
        ]
    )


def _introspect(answer: str, *, run=None, agent_dir=None):
    return pi_rpc.introspect(
        "openai-codex",
        "gpt-6-luna",
        agent_dir=agent_dir if agent_dir is not None else "/tmp/agent-dir",
        env={"HOME": "/home"},
        run=run if run is not None else lambda argv, env, stdin: (0, answer),
    )


@pytest.fixture()
def agent_dir(tmp_path):
    directory = tmp_path / "agent"
    directory.mkdir()
    return directory


def _with_agent_dir(tmp_path, answer: str):
    directory = tmp_path / "agent"
    directory.mkdir()
    return pi_rpc.introspect(
        "openai-codex",
        "gpt-6-luna",
        agent_dir=str(directory),
        env={"HOME": "/home"},
        run=lambda argv, env, stdin: (0, answer),
    )


def test_a_real_answer_reports_the_harness_level_set(tmp_path):
    # The load-bearing case: pi's own words, in the order pi gave them, correlated by id
    # rather than by arrival order (the thinking-level response arrives FIRST here).
    result = _with_agent_dir(tmp_path, _good_answer())
    assert result.state == pi_rpc.KNOWN
    assert result.levels == ("off", "minimal", "low", "medium", "high", "xhigh", "max")
    assert result.detail is None


def test_a_refused_model_is_named_even_though_the_introspection_succeeded(tmp_path):
    # A subscription can ACCEPT set_model and then refuse generation, so a success is not a
    # usability claim. What is refused here is the model, and that is the answer.
    answer = "\n".join(
        [
            _response(pi_rpc.SET_MODEL_REQUEST_ID, pi_rpc.SET_MODEL,
                      success=False, error="Unknown model"),
            _response(pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
                      success=True, data={"levels": ["off"]}),
        ]
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.MODEL_REFUSED
    assert result.levels is None
    # pi's OWN error text travels, so an operator reads the harness's words.
    assert result.detail == "Unknown model"


def test_a_refused_introspection_keeps_pi_s_reason(tmp_path):
    answer = "\n".join(
        [
            _response(pi_rpc.SET_MODEL_REQUEST_ID, pi_rpc.SET_MODEL, success=True, data={"id": "m"}),
            _response(pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
                      success=False, error="Unknown command"),
        ]
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.INTROSPECTION_REFUSED
    assert result.detail == "Unknown command"


def test_a_missing_introspection_response_is_its_own_state(tmp_path):
    answer = _response(pi_rpc.SET_MODEL_REQUEST_ID, pi_rpc.SET_MODEL, success=True, data={"id": "m"})
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.INTROSPECTION_REFUSED
    assert "no thinking-level response" in result.detail


def test_no_correlated_response_at_all_is_unreadable_not_known(tmp_path):
    # Junk, unrelated events and an answer with the wrong ids: none of them is evidence.
    answer = "\n".join(
        [
            "not json at all",
            '{"type":"agent_event","id":"someone-else"}',
            '{"id":"other","type":"response","command":"get_state","success":true}',
        ]
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.UNREADABLE
    assert result.levels is None


def test_a_levels_payload_that_is_not_a_list_is_unreadable(tmp_path):
    answer = _response(
        pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
        success=True, data={"levels": "off,high"},
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.UNREADABLE
    assert "no usable `levels` list" in result.detail


def test_a_levels_payload_with_a_non_string_level_is_unreadable(tmp_path):
    answer = _response(
        pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
        success=True, data={"levels": ["off", 3]},
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.UNREADABLE


def test_a_level_outside_the_closed_vocabulary_is_refused_not_passed_through(tmp_path):
    # pi and this module disagreeing about the vocabulary is a fact to surface. Reporting
    # "ultra" as supported would let a route name it and a launch refuse it later.
    answer = _response(
        pi_rpc.THINKING_LEVELS_REQUEST_ID, pi_rpc.THINKING_LEVELS,
        success=True, data={"levels": ["off", "ultra"]},
    )
    result = _with_agent_dir(tmp_path, answer)
    assert result.state == pi_rpc.UNREADABLE
    assert "ultra" in result.detail


def test_a_missing_agent_directory_is_unreachable_without_probing(tmp_path):
    calls = []

    def run(argv, env, stdin):
        calls.append(argv)
        return 0, _good_answer()

    result = pi_rpc.introspect(
        "openai-codex", "gpt-6-luna",
        agent_dir=str(tmp_path / "absent"), env={}, run=run,
    )
    assert result.state == pi_rpc.UNREACHABLE
    assert "does not exist" in result.detail
    # It must not have spent a subprocess on a path pi never reached.
    assert calls == []


def test_a_child_that_exits_nonzero_without_answering_is_unreachable(tmp_path):
    result = pi_rpc.introspect(
        "openai-codex", "gpt-6-luna",
        agent_dir=str(_dir(tmp_path)), env={}, run=lambda argv, env, stdin: (2, "   \n"),
    )
    assert result.state == pi_rpc.UNREACHABLE
    assert "exited 2 without answering" in result.detail


def _dir(tmp_path):
    directory = tmp_path / "agent"
    directory.mkdir(exist_ok=True)
    return directory


def test_a_child_that_cannot_be_run_is_unreachable(tmp_path):
    def run(argv, env, stdin):
        raise OSError("no such file or directory")

    result = pi_rpc.introspect(
        "openai-codex", "gpt-6-luna",
        agent_dir=str(_dir(tmp_path)), env={}, run=run,
    )
    assert result.state == pi_rpc.UNREACHABLE
    assert "could not be run" in result.detail


def test_a_nonzero_exit_THAT_STILL_ANSWERED_is_not_unreachable(tmp_path):
    # pi can refuse one command and still answer; the refusal is the more specific fact,
    # so an exit code must not overwrite an answer that parsed.
    result = pi_rpc.introspect(
        "openai-codex", "gpt-6-luna",
        agent_dir=str(_dir(tmp_path)), env={},
        run=lambda argv, env, stdin: (1, _good_answer()),
    )
    assert result.state == pi_rpc.KNOWN


def test_the_argv_and_the_environment_name_pi_and_never_home():
    # AGC-8's measured wrong method, at the RPC layer: HOME is passed through unchanged and
    # the agent directory travels in PI_CODING_AGENT_DIR.
    env = pi_rpc.environment("/agent", {"HOME": "/home", "PI_CODING_AGENT_DIR": "/stale"})
    assert env == {"HOME": "/home", "PI_CODING_AGENT_DIR": "/agent"}
    assert pi_rpc.probe_argv() == ["pi", "--mode", "rpc", "--no-mcp", "--no-skills"]


def test_the_requests_are_the_exact_records_pi_parses():
    assert pi_rpc.request_set_model("openai-codex", "gpt-6-luna", "x") == {
        "type": "set_model", "provider": "openai-codex", "modelId": "gpt-6-luna", "id": "x",
    }
    assert pi_rpc.request_thinking_levels("y") == {
        "type": "get_available_thinking_levels", "id": "y",
    }


def test_the_stdin_carries_both_requests_as_lf_terminated_json(tmp_path):
    captured = {}

    def run(argv, env, stdin):
        captured["stdin"] = stdin
        return 0, _good_answer()

    pi_rpc.introspect(
        "openai-codex", "gpt-6-luna",
        agent_dir=str(_dir(tmp_path)), env={}, run=run,
    )
    lines = captured["stdin"].splitlines()
    assert [json.loads(line)["type"] for line in lines] == [
        pi_rpc.SET_MODEL, pi_rpc.THINKING_LEVELS,
    ]
    assert captured["stdin"].endswith("\n")


def test_the_payload_and_the_human_view_state_a_reason_for_every_unknown(tmp_path):
    known = _with_agent_dir(tmp_path, _good_answer())
    refused = pi_rpc.interpret(
        _response(pi_rpc.SET_MODEL_REQUEST_ID, pi_rpc.SET_MODEL, success=False, error="no"),
        provider="p", model="m", agent_dir=None,
    )
    payload = pi_rpc.payload([known, refused])
    assert payload["schema"] == "agctl-pi-effort/1"
    assert payload["models"][0]["levels"] == ["off", "minimal", "low", "medium", "high", "xhigh", "max"]
    assert payload["models"][1]["levels"] is None

    rendered = pi_rpc.render([known, refused])
    assert "openai-codex/gpt-6-luna  off, minimal" in rendered
    # An unknown row's reason is the whole value of it, so it is never omitted.
    assert "unknown (model-refused): no" in rendered
    assert pi_rpc.render([]) == "no model was asked about"


def test_the_real_runner_reports_a_child_it_cannot_start_as_a_fact(monkeypatch):
    # `_run_probe` is the one place a subprocess is actually spawned, so its failure branch
    # is witnessed by making the standard library refuse to spawn -- never by running a real
    # `pi`, which would need a credential and a network.
    import subprocess

    def refuse(*args, **kwargs):
        raise OSError("spawn refused")

    monkeypatch.setattr(pi_rpc.subprocess, "run", refuse)
    exit_code, answer = pi_rpc._run_probe(["pi"], {}, "")
    assert exit_code == -1
    assert "could not be run" in answer


def test_the_real_runner_reports_a_timeout_as_a_fact(monkeypatch):
    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="pi", timeout=pi_rpc.PROBE_TIMEOUT_S)

    monkeypatch.setattr(pi_rpc.subprocess, "run", slow)
    exit_code, answer = pi_rpc._run_probe(["pi"], {}, "")
    assert exit_code == -1
    assert "could not be run" in answer


def test_the_real_runner_passes_the_requests_on_stdin(monkeypatch):
    # The child is shut down by CLOSING stdin (the documented way), so the caller's text must
    # reach `input=`; a probe that forgot it would leave the child waiting on a tty.
    import subprocess

    seen = {}

    class Done:
        returncode = 0
        stdout = "{}"

    def record(argv, **kwargs):
        seen["argv"] = argv
        seen["input"] = kwargs.get("input")
        seen["timeout"] = kwargs.get("timeout")
        return Done()

    monkeypatch.setattr(pi_rpc.subprocess, "run", record)
    exit_code, answer = pi_rpc._run_probe(["pi", "--mode", "rpc"], {"A": "1"}, "REQ\n")
    assert exit_code == 0 and answer == "{}"
    assert seen == {"argv": ["pi", "--mode", "rpc"], "input": "REQ\n",
                    "timeout": pi_rpc.PROBE_TIMEOUT_S}


def test_responses_ignores_non_response_lines_and_unparseable_ones():
    found = pi_rpc.responses(
        "\n".join(
            [
                "",
                "  ",
                "{not json",
                '{"type":"agent_event","id":"e"}',
                '{"id":7,"type":"response"}',
                _response("kept", "get_state", success=True),
            ]
        )
    )
    assert list(found) == ["kept"]
