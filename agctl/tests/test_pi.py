"""AGC-8: one closed readiness vocabulary, probed with PI_CODING_AGENT_DIR and never HOME."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agctl import accounts, pi
from agctl.config import ConfigError

HEADER = "schema_version = 1\n"


def element(label: str, *, harness: str = "pi", provider: str = "openai-codex", home: str) -> str:
    return (
        "[[account]]\n"
        f'label = "{label}"\n'
        f'id = "{label.split(":", 1)[1]}"\n'
        f'harness = "{harness}"\n'
        f'provider = "{provider}"\n'
        f'auth_home = "{home}"\n'
    )


def registry_of(tmp_path: Path, *elements: str) -> accounts.AccountRegistry:
    path = tmp_path / "accounts.toml"
    path.write_text(HEADER + "".join(elements), encoding="utf-8")
    return accounts.load(path)


def answer(status: str, **extra) -> str:
    return json.dumps({"status": status, "provider": "openai-codex", **extra})


@pytest.mark.parametrize(
    ("body", "exit_code", "status", "auth_type", "detail"),
    [
        (
            # The measured ready answer, verbatim in shape from pi 1.10.0.
            '{"status":"ready","provider":"openai-codex","authType":"oauth"}',
            0,
            pi.READY,
            "oauth",
            None,
        ),
        (
            '{"status":"ready","provider":"openai-codex","authType":"api-key"}',
            0,
            pi.READY,
            "api-key",
            None,
        ),
        (
            '{"status":"invalid","provider":"openai-codex","reason":"invalid_state"}',
            2,
            pi.INVALID,
            None,
            "invalid_state",
        ),
        (
            # `not-configured` and `invalid` are SEPARATE: folding them was the measured harm.
            '{"status":"not_ready","provider":"openai-codex","reason":"credentials_not_configured"}',
            1,
            pi.NOT_CONFIGURED,
            None,
            "credentials_not_configured",
        ),
        (
            '{"status":"not_ready","provider":"openai-codex","reason":"expired"}',
            1,
            pi.NOT_READY_OTHER,
            None,
            "expired",
        ),
        ('{"status":"not_ready"}', 1, pi.NOT_READY_OTHER, None, None),
        ('{"status":"invented"}', 0, pi.UNREACHABLE, None, "unknown status"),
        ("", 0, pi.UNREACHABLE, None, "answered nothing"),
        ("not json at all", 0, pi.UNREACHABLE, None, "not JSON"),
        ("[1, 2]", 0, pi.UNREACHABLE, None, "not a JSON object"),
    ],
)
def test_every_answer_maps_to_exactly_one_closed_status(body, exit_code, status, auth_type, detail):
    """The JSON answer is the authority; the exit code is only quoted in the detail."""

    got_status, got_type, got_detail = pi.interpret(body, exit_code=exit_code)
    assert got_status == status
    assert got_type == auth_type
    if detail is not None:
        assert detail in (got_detail or ""), f"{detail!r} must survive in {got_detail!r}"


def test_a_ready_answer_without_an_auth_type_is_still_ready():
    """`authType` is evidence, not a precondition: a ready answer is ready."""

    assert pi.interpret('{"status":"ready"}', exit_code=0) == (pi.READY, None, None)


def test_the_probe_passes_pi_coding_agent_dir_and_never_rewrites_home(tmp_path: Path):
    """AGC-8's measured defect: a HOME-only probe reports a healthy account as not-configured.

    The environment is the thing that carries the method, so the assertion is on it — and on
    the ABSENCE of a rewritten `HOME`, which is what made pi answer the wrong question.
    """

    reg = registry_of(tmp_path, element("pi:a", home=str(tmp_path / "agent")))
    (tmp_path / "agent").mkdir()
    seen: list[dict[str, str]] = []

    def run(argv, env):
        seen.append(dict(env))
        assert argv == pi.probe_argv(str(tmp_path / "agent"), "openai-codex")
        assert "HOME" not in " ".join(argv)
        return 0, answer("ready", authType="oauth")

    rows = pi.all_accounts(reg, env={"HOME": "/home/someone", "PATH": "/usr/bin"}, run=run)
    assert len(rows) == 1 and rows[0].status == pi.READY
    assert seen[0]["PI_CODING_AGENT_DIR"] == str(tmp_path / "agent")
    assert seen[0]["HOME"] == "/home/someone", "HOME must be passed through, never rewritten"
    assert seen[0]["PATH"] == "/usr/bin", "the probe needs PATH to find pi"


def test_environment_replaces_a_stale_pi_coding_agent_dir(tmp_path: Path):
    env = pi.environment(str(tmp_path / "agent"), {"PI_CODING_AGENT_DIR": "/stale", "HOME": "/h"})
    assert env["PI_CODING_AGENT_DIR"] == str(tmp_path / "agent")
    assert "HOME" in env


def test_a_missing_agent_directory_is_not_configured_without_running_pi(tmp_path: Path):
    """No directory, no probe: 'it does not exist' is sharper than a not-configured answer."""

    reg = registry_of(tmp_path, element("pi:gone", home=str(tmp_path / "absent")))
    calls: list[list[str]] = []

    def run(argv, env):
        calls.append(argv)
        return 0, answer("ready")

    row = pi.check(reg.accounts["pi:gone"], env={}, run=run)
    assert calls == [], "a missing directory must not start pi"
    assert row.status == pi.NOT_CONFIGURED
    assert "does not exist" in (row.detail or "")


def test_a_non_pi_account_is_refused_rather_than_probed(tmp_path: Path):
    """Asking pi about a Claude account answers not-configured, which reads like a dead route."""

    reg = registry_of(
        tmp_path, element("anthropic:subscription", harness="claude", provider="anthropic",
                         home=str(tmp_path / "claude"))
    )
    with pytest.raises(ConfigError, match="harness"):
        pi.check(reg.accounts["anthropic:subscription"], env={}, run=lambda *a: (0, answer("ready")))


def test_an_account_without_an_agent_directory_is_refused(tmp_path: Path):
    """A registry account may carry only a key_var; pi has no directory to probe then."""

    path = tmp_path / "accounts.toml"
    path.write_text(
        HEADER
        + "[[account]]\nlabel = \"pi:keyed\"\nid = \"keyed\"\nharness = \"pi\"\n"
        "provider = \"opendesign\"\nkey_var = \"SOME_KEY\"\n",
        encoding="utf-8",
    )
    reg = accounts.load(path)
    with pytest.raises(ConfigError, match="auth_home"):
        pi.check(reg.accounts["pi:keyed"], env={}, run=lambda *a: (0, ""))


def test_all_accounts_skips_non_pi_accounts_so_the_fleet_is_reported(tmp_path: Path):
    """A registry with a Claude account must still report the Pi fleet, not fail on it."""

    reg = registry_of(
        tmp_path,
        element("pi:a", home=str(tmp_path / "a")),
        element("anthropic:s", harness="claude", provider="anthropic", home=str(tmp_path / "c")),
    )
    (tmp_path / "a").mkdir()
    rows = pi.all_accounts(reg, env={}, run=lambda *a: (2, answer("invalid", reason="invalid_state")))
    assert [row.account for row in rows] == ["pi:a"]
    assert rows[0].status == pi.INVALID


def test_the_probe_is_run_once_and_its_failure_is_unreachable(tmp_path: Path):
    """No retry loop, and an unrunnable probe is its own state rather than a guess."""

    reg = registry_of(tmp_path, element("pi:a", home=str(tmp_path / "a")))
    (tmp_path / "a").mkdir()
    calls: list[tuple] = []

    def run(argv, env):
        calls.append((argv, env))
        return -1, "pi could not be run (no such file)"

    row = pi.check(reg.accounts["pi:a"], env={}, run=run)
    assert len(calls) == 1, "the probe must run exactly once per account"
    assert row.status == pi.UNREACHABLE
    assert "could not be run" in (row.detail or "")


def test_the_runner_uses_the_default_provider_and_honours_an_override(tmp_path: Path):
    """An Open Design pi account resolves a different provider, so the caller decides it."""

    reg = registry_of(
        tmp_path,
        element("pi:od", provider="opendesign", home=str(tmp_path / "od")),
    )
    (tmp_path / "od").mkdir()
    seen: list[list[str]] = []
    pi.check(
        reg.accounts["pi:od"],
        provider="opendesign",
        env={},
        run=lambda argv, env: (seen.append(argv), (0, answer("ready", authType="api-key")))[1],
    )
    assert seen[0][seen[0].index("--provider") + 1] == "opendesign"


def test_payload_and_render_carry_the_status_and_only_the_evidence_that_exists(tmp_path: Path):
    """A not-ready row prints no `auth_type`, because pi reported none."""

    rows = [
        pi.Readiness("pi:a", pi.READY, "oauth", None, str(tmp_path)),
        pi.Readiness("pi:b", pi.INVALID, None, "invalid_state", str(tmp_path / "b")),
        pi.Readiness("pi:c", pi.NOT_CONFIGURED, None, None, None),
    ]
    document = pi.payload(rows)
    assert document["schema"] == "agctl-pi-check/1"
    assert [row["status"] for row in document["accounts"]] == [pi.READY, pi.INVALID, pi.NOT_CONFIGURED]
    text = pi.render(rows)
    assert "pi:a ready auth_type=oauth" in text
    assert "pi:b invalid" in text and "auth_type" not in text.split("pi:b")[1].split("\n")[0]
    assert "pi:c not-configured" in text and "agent_dir" not in text.split("pi:c")[1]


def test_render_with_no_rows_says_so():
    assert pi.render([]) == "no pi account is declared"


def test_the_real_runner_names_its_own_failure_when_pi_is_absent(monkeypatch):
    """`_run` is the ONE process line; its refusal must be an answer, not an exception."""

    def refusing(*args, **kwargs):
        raise OSError("No such file or directory: 'pi'")

    monkeypatch.setattr(pi.subprocess, "run", refusing)
    assert pi._run(["pi"], {}) == (-1, "pi could not be run (No such file or directory: 'pi')")


def test_the_real_runner_passes_the_environment_through(monkeypatch):
    captured: dict = {}

    def fake_run(argv, **kwargs):
        captured.update(argv=argv, env=kwargs.get("env"), check=kwargs.get("check"))

        class Done:
            returncode = 0
            stdout = answer("ready", authType="oauth")

        return Done()

    monkeypatch.setattr(pi.subprocess, "run", fake_run)
    assert pi._run(["pi", "auth", "check"], {"PI_CODING_AGENT_DIR": "/x"})[0] == 0
    assert captured["env"] == {"PI_CODING_AGENT_DIR": "/x"}
    assert captured["check"] is False, "a refusal must be read, not raised"
