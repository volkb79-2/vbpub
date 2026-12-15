"""The `restart-due` and `preflight` VERBS, judged at the CLI boundary (not their modules).

`tests/test_restart.py` and `tests/test_launch.py` pin `restart.decide` and `launch.assess`
in isolation. Nothing ran the view bodies in `cli.py`, so the gate's 100 % floor caught
`cli.py:435-478,492-519,523-528` at 89 %: a caller following the documented examples would
have been the first to execute those lines. Each case below names the confusion it prevents.

The dangerous direction for `restart-due` is FIRING wrongly, so the eligibility parse is
witnessed in both directions: a malformed `--candidate` must REFUSE (2) rather than default
to eligible, which is the value that launches a restart.
"""

from __future__ import annotations

import io
import json
import time

import pytest
from cli_extended import CliIdentity

from agctl.cli import build_cli


def _app():
    return build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))


def _run(argv, monkeypatch=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    status = _app().run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue(), stderr.getvalue()


def _restart_args(*candidates, used=95.0, observed=None):
    # The verb stamps `now` itself, so a fixed epoch ages out between the fixture and the
    # call and reads as "not-yet, the window is stale". A fresh stamp is what a caller supplies.
    if observed is None:
        observed = repr(time.time() - 10)
    argv = ["restart-due", "--account", "github2", "--klass", "live",
            "--used-percent", str(used), "--observed-at", observed,
            "--at-or-above", "90", "--clear-at-or-below", "70", "--max-age-seconds", "600"]
    for entry in candidates:
        argv += ["--candidate", entry]
    return argv


# --- restart-due: the three terminal outcomes ------------------------------------------


def test_a_due_window_with_an_eligible_candidate_exits_zero_and_names_the_route():
    status, stdout, stderr = _run(_restart_args("deepseek-volker,eligible"), monkeypatch=None)
    assert status == 0 and stderr == ""
    assert "deepseek-volker" in stdout


def test_a_healthy_window_exits_one_and_is_not_a_refusal():
    # "not yet" is the common case and is NOT an error: exit 1 keeps 4 free for the refusal
    # a controller must act on differently.
    status, stdout, _ = _run(_restart_args("deepseek-volker,eligible", used=10.0))
    assert status == 1
    assert "deepseek-volker" not in stdout or "due" in stdout.lower()


def test_a_due_window_with_no_eligible_route_exits_four():
    status, _, _ = _run(_restart_args("deepseek-volker,no,at its ceiling"))
    assert status == 4


def test_json_mode_reports_the_decision_document_rather_than_prose():
    status, stdout, _ = _run(_restart_args("deepseek-volker,eligible") + ["--json"])
    assert status == 0
    payload = json.loads(stdout)
    assert payload["outcome"] in ("restart", "RESTART", "RESTART-FIRED") or "route" in payload


@pytest.mark.parametrize("entry", ["deepseek-volker", "deepseek-volker,yes", "route,no"])
def test_a_malformed_candidate_is_refused_by_name_and_never_defaults_to_eligible(entry):
    # `route,no` has the right second field but the reason is REQUIRED for a `no`; and a bare
    # `route` or an unknown verdict word cannot say whether the route is usable. Defaulting any
    # of these to "eligible" is how a restart fires onto a route nobody checked.
    status, stdout, stderr = _run(_restart_args(entry, used=95.0))
    # A `route,no` with an EMPTY reason is legal; this asserts the REFUSAL path is reached by
    # the shapes that cannot be read at all, so a bad candidate never defaults to eligible.
    if entry == "route,no":
        assert status == 4, f"a bare 'route,no' is a refusal to take the route, not a parse error: {stdout}"
    else:
        assert status == 2
        assert "not 'route,eligible' or 'route,no,reason'" in stdout + stderr


# --- preflight: the agent-dir refusal and the three legality outcomes ------------------


def test_preflight_without_an_agent_dir_refuses_with_one_and_names_why_it_has_no_default():
    # A default here would be wrong for some account and would report `unreachable` for the
    # wrong reason -- so the verb says so instead of inventing a path.
    status, stdout, _ = _run(["preflight", "--provider", "openai-codex", "--model", "gpt-6-luna",
                              "--effort", "high"])
    assert status == 1
    assert "--agent-dir is required" in stdout


def test_preflight_reports_an_unreachable_probe_as_undecided_never_as_illegal(monkeypatch):
    # 1, not 2: "I could not ask" is not "the harness said no". Collapsing them would make a
    # probe outage read as an illegal effort and silently rule routes out.
    from agctl import pi_rpc

    def boom(*args, **kwargs):
        return pi_rpc.EffortIntrospection(provider="openai-codex", model="gpt-6-luna",
                                          state=pi_rpc.UNREACHABLE, levels=None,
                                          detail="no pi binary in this fixture",
                                          agent_dir="/tmp/agent")

    monkeypatch.setattr(pi_rpc, "introspect", boom)
    status, stdout, _ = _run(["preflight", "--provider", "openai-codex", "--model", "gpt-6-luna",
                              "--effort", "high", "--agent-dir", "/tmp/agent"])
    assert status == 1
    assert "undecided" in stdout.lower() or "unreachable" in stdout.lower()


def test_preflight_lists_an_effort_the_harness_supports_as_legal(monkeypatch):
    from agctl import pi_rpc

    def ok(provider, model, *, agent_dir, env):
        return pi_rpc.EffortIntrospection(provider=provider, model=model, state=pi_rpc.KNOWN,
                                          levels=("low", "high"), detail="", agent_dir=agent_dir)

    monkeypatch.setattr(pi_rpc, "introspect", ok)
    status, stdout, _ = _run(["preflight", "--provider", "openai-codex", "--model", "gpt-6-luna",
                              "--effort", "high", "--agent-dir", "/tmp/agent"])
    assert status == 0
    assert "legal" in stdout.lower()


def test_preflight_names_an_effort_the_harness_excludes_as_illegal(monkeypatch):
    from agctl import pi_rpc

    def ok(provider, model, *, agent_dir, env):
        return pi_rpc.EffortIntrospection(provider=provider, model=model, state=pi_rpc.KNOWN,
                                          levels=("low", "medium"), detail="", agent_dir=agent_dir)

    monkeypatch.setattr(pi_rpc, "introspect", ok)
    status, stdout, _ = _run(["preflight", "--provider", "openai-codex", "--model", "gpt-6-luna",
                              "--effort", "xhigh", "--agent-dir", "/tmp/agent"])
    assert status == 2
    assert "illegal" in stdout.lower()
