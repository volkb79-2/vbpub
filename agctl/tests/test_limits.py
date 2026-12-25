"""AGC-11: `limits` reports a class for every account and never invents a figure."""

from __future__ import annotations

import json
from pathlib import Path

from agctl import accounts, limits

HEADER = "schema_version = 1\n"


def element(label: str, *, id: str, harness: str, provider: str, extra: str = "") -> str:
    return (
        "[[account]]\n"
        f'label = "{label}"\n'
        f'id = "{id}"\n'
        f'harness = "{harness}"\n'
        f'provider = "{provider}"\n' + (extra + "\n" if extra else "")
    )


def registry_of(tmp_path: Path, *elements: str) -> accounts.AccountRegistry:
    """Build a registry, with every LIVE account's home CREATED under `tmp_path`.

    The homes must exist on the machine that runs this, not on the machine that wrote it:
    `~/.codex-github2` exists on a developer's host and not in the gate container, and the reader
    skips the injected query for a missing home — so a tilde fixture silently stopped
    exercising the code it exists to prove (the agctl lane caught exactly that).
    """

    home = tmp_path / "codex-home"
    home.mkdir(exist_ok=True)
    path = tmp_path / "accounts.toml"
    path.write_text(
        HEADER + "".join(elements).replace("~/.codex-github2", str(home)), encoding="utf-8"
    )
    return accounts.load(path)


def answer(result: dict | None = None, error: str | None = None) -> list[dict]:
    """The two shapes the app-server returns for one method call."""

    if error is not None:
        return [{"id": 2, "error": {"code": -32603, "message": error}}]
    return [{"id": 2, "result": result}]


def rate_limits(primary: dict | None, secondary: dict | None, plan: str = "plus") -> dict:
    return {"rateLimits": {"planType": plan, "primary": primary, "secondary": secondary}}


CODEX = element(
    "codex:github2", id="github2", harness="pi", provider="openai-codex",
    extra='auth_home = "~/.codex-github2"',
)
ANTHROPIC = element(
    "anthropic:subscription", id="subscription", harness="claude", provider="anthropic",
    extra='auth_home = "~/.claude"',
)


def test_both_windows_are_reported_and_the_worst_one_is_the_single_figure(tmp_path: Path):
    """A response measured primary 0 % beside secondary 72 % must not read as "untouched".

    This is the counterfactual for the defect this module had: reporting only `primary`
    rendered a nearly-exhausted account as 0 % used.
    """

    reg = registry_of(tmp_path, CODEX)
    query = lambda home, *msgs: answer(  # noqa: E731 - one expression is the point
        rate_limits(
            {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": 100},
            {"usedPercent": 72, "windowDurationMins": 10080, "resetsAt": 200},
        )
    )
    viewed = limits.view(reg, env={}, query=query, clock=lambda: 5.0)
    observation = viewed.observations[0]
    assert observation.primary is not None and observation.primary.used_percent == 0
    assert observation.secondary is not None and observation.secondary.used_percent == 72
    assert observation.used_percent == 72, "the single figure must be the WORST window"
    assert observation.primary.window_minutes == 300
    assert observation.secondary.resets_at == 200


def test_a_secondary_only_response_is_live(tmp_path: Path):
    """A `free` plan answers with no primary window; the secondary still makes it live."""

    reg = registry_of(tmp_path, CODEX)
    query = lambda home, *msgs: answer(  # noqa: E731
        rate_limits(None, {"usedPercent": 22, "windowDurationMins": 43200, "resetsAt": 7})
    )
    viewed = limits.view(reg, env={}, query=query, clock=lambda: 1.0)
    observation = viewed.observations[0]
    assert observation.used_percent == 22
    assert observation.primary is None


def test_an_error_from_the_server_is_unknown_and_keeps_the_servers_own_words(tmp_path: Path):
    """A 401 is Pi's auth in a Codex home; the detail must let an operator tell that apart."""

    reg = registry_of(tmp_path, CODEX)
    query = lambda home, *msgs: answer(  # noqa: E731
        error="failed to fetch codex rate limits: GET https://chatgpt.com/backend-api/wham/usage "
        "failed: 401 Unauthorized"
    )
    viewed = limits.view(reg, env={}, query=query, clock=lambda: 1.0)
    observation = viewed.observations[0]
    assert observation.used_percent is None, "an error must never be rendered as a figure"
    assert "401" in (observation.detail or "")


def test_no_answer_and_no_rate_limits_object_are_both_unknown(tmp_path: Path):
    """Three shapes the app-server can produce: silence, a bare result, a non-plan login."""

    reg = registry_of(tmp_path, CODEX)
    shapes = [
        ([], "the app-server returned no answer for the method"),
        ([{"id": 2, "result": {}}], "without a rateLimits object"),
        (answer(rate_limits(None, None)), "without a window carrying a used percentage"),
        (answer(rate_limits({"usedPercent": 0}, None, plan="gateway")), "not a Codex subscription"),
    ]
    for objects, expected in shapes:
        viewed = limits.view(reg, env={}, query=lambda home, *msgs: objects, clock=lambda: 1.0)
        observation = viewed.observations[0]
        assert observation.used_percent is None
        assert expected in (observation.detail or "")


def test_a_missing_codex_home_is_unknown_without_asking(tmp_path: Path):
    """No home, no call: the reader must not start a process to learn nothing."""

    reg = registry_of(
        tmp_path,
        element(
            "codex:gone", id="gone", harness="pi", provider="openai-codex",
            extra='auth_home = "~/.nowhere-at-all"',
        ),
    )
    calls: list[tuple] = []

    def query(*args):
        calls.append(args)
        return []

    viewed = limits.view(reg, env={}, query=query, clock=lambda: 1.0)
    assert calls == []
    assert "does not exist" in (viewed.observations[0].detail or "")


def test_every_non_codex_provider_is_unknown_and_says_which(tmp_path: Path):
    """Open Design and Anthropic have no live reader in this milestone, and say so."""

    reg = registry_of(tmp_path, ANTHROPIC)
    viewed = limits.view(reg, env={}, query=lambda *a: [], clock=lambda: 1.0)
    observation = viewed.observations[0]
    assert observation.used_percent is None
    assert "anthropic" in observation.source


def test_hints_come_from_the_open_design_state_and_never_become_a_percentage(tmp_path: Path):
    """A local block orders candidates; it is a separate field, with its own time."""

    state = tmp_path / "opendesign-accounts.json"
    state.write_text(
        json.dumps(
            {
                "github2": {"last_used_epoch": 0, "blocked_until_epoch": 0},
                "volker": {"blocked_until_epoch": 900, "window_end_epoch": 1200},
                "threads": {"t1": "volker"},
            }
        ),
        encoding="utf-8",
    )
    reg = registry_of(tmp_path, ANTHROPIC)
    viewed = limits.view(
        reg, env={"CONTROLLER_OD_STATE": str(state)}, query=lambda *a: [], clock=lambda: 3.0
    )
    assert [hint.account for hint in viewed.hints] == ["volker"]
    assert viewed.hints[0].blocked_until_epoch == 900
    rendered = limits.render(viewed)
    assert "hint" in rendered and "402" in rendered
    assert "volker" not in rendered.split("hint")[1].split("(")[0].replace("hint", "").replace(
        "blocked_until_epoch=900", ""
    ), "a hint must not appear as a used_percent row"


def test_the_runs_dir_default_and_no_state_at_all(tmp_path: Path):
    """`$CONTROLLER_OD_STATE` first, then `$CONTROLLER_RUNS_DIR`, then no hint source."""

    reg = registry_of(tmp_path, ANTHROPIC)
    assert limits.state_path(env={"CONTROLLER_OD_STATE": "~/x.json"}) == Path.home() / "x.json"
    assert (
        limits.state_path(env={"CONTROLLER_RUNS_DIR": "/tmp/runs"})
        == Path("/tmp/runs/opendesign-accounts.json")
    )
    assert limits.state_path(env={}) is None
    viewed = limits.view(reg, env={}, query=lambda *a: [], clock=lambda: 1.0)
    assert viewed.hints == []


def test_a_corrupt_state_file_yields_no_hints_rather_than_failing_the_view(tmp_path: Path):
    """A hint is a convenience; a corrupt convenience file must not break a read-only view."""

    reg = registry_of(tmp_path, ANTHROPIC)
    for body in ("{not json", "", "[1, 2]", '"scalar"'):
        state = tmp_path / "state.json"
        state.write_text(body, encoding="utf-8")
        viewed = limits.view(
            reg, env={"CONTROLLER_OD_STATE": str(state)}, query=lambda *a: [], clock=lambda: 1.0
        )
        assert viewed.hints == [], f"body {body!r} produced hints"


def test_an_unreadable_state_path_yields_no_hints(tmp_path: Path):
    reg = registry_of(tmp_path, ANTHROPIC)
    viewed = limits.view(
        reg,
        env={"CONTROLLER_OD_STATE": str(tmp_path / "absent.json")},
        query=lambda *a: [],
        clock=lambda: 1.0,
    )
    assert viewed.hints == []


def test_render_and_payload_agree_on_every_class(tmp_path: Path):
    """The human row and the JSON carry the same class, the same times and the same Nones."""

    reg = registry_of(
        tmp_path,
        CODEX,
        ANTHROPIC,
    )
    query = lambda home, *msgs: answer(  # noqa: E731
        rate_limits(
            {"usedPercent": 5, "windowDurationMins": 300, "resetsAt": 10},
            None,
        )
    )
    viewed = limits.view(reg, env={}, query=query, clock=lambda: 4.0)
    document = limits.payload(viewed)
    assert document["schema"] == "agctl-limits/1"
    rows = {row["account"]: row for row in document["observations"]}
    assert rows["codex:github2"]["class"] == limits.LIVE
    assert rows["codex:github2"]["primary"] == {
        "used_percent": 5.0,
        "window_minutes": 300.0,
        "resets_at": 10.0,
    }
    assert rows["anthropic:subscription"]["class"] == limits.UNKNOWN
    assert rows["anthropic:subscription"]["used_percent"] is None
    text = limits.render(viewed)
    assert "codex:github2 live primary_used_percent=5" in text
    assert "anthropic:subscription unknown" in text


def test_render_with_no_accounts_says_so(tmp_path: Path):
    reg = accounts.AccountRegistry(path=tmp_path / "accounts.toml", accounts={})
    assert limits.render(limits.view(reg, env={}, query=lambda *a: [], clock=lambda: 1.0)) == (
        "no account is declared"
    )


def test_a_window_without_a_percentage_is_ignored(tmp_path: Path):
    """A malformed window is not a 0: it is not a figure at all."""

    reg = registry_of(tmp_path, CODEX)
    viewed = limits.view(
        reg,
        env={},
        query=lambda home, *msgs: answer(rate_limits({"usedPercent": "0"}, {"usedPercent": True})),
        clock=lambda: 1.0,
    )
    assert viewed.observations[0].used_percent is None


class _FakeProc:
    """A stand-in for `Popen` that produces whatever the caller's case needs."""

    def __init__(self, *, stdout: str = "", write_error: Exception | None = None):
        self.stdout = _FakeStream(stdout)
        self.stdin = _FakeStdin(write_error)
        self.killed = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed = True


class _FakeStream:
    def __init__(self, body: str):
        self.body = body

    def read(self) -> str:
        return self.body


class _FakeStdin:
    def __init__(self, error: Exception | None):
        self.error = error

    def write(self, message: str) -> None:
        if self.error is not None:
            raise self.error

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None


def test_the_transport_parses_only_json_objects_and_names_its_two_failures(monkeypatch):
    """The one real-process line: its refusal, its broken pipe, and its line filter."""

    def fake_popen(*args, **kwargs):
        return _FakeProc(stdout='{"id": 2}\nnot json\n[1, 2]\n\n')

    monkeypatch.setattr(limits.subprocess, "Popen", fake_popen)
    pauses: list[float] = []
    monkeypatch.setattr(limits, "_pause", lambda seconds: pauses.append(seconds))
    # TWO messages, so the between-messages pause is taken: a single pre-joined payload
    # never reaches that branch, and the gate environment measured the gap as a MISSED line.
    objects = limits._app_server_query("/tmp", '{"a": 1}\n', '{"b": 2}\n')
    assert objects == [{"id": 2}], "a non-JSON line and a JSON array are both skipped"
    assert pauses == [1.0, 3.0], "one pause between messages, one after the last"

    def broken_popen(*args, **kwargs):
        return _FakeProc(write_error=BrokenPipeError("closed"))

    monkeypatch.setattr(limits.subprocess, "Popen", broken_popen)
    objects = limits._app_server_query("/tmp", '{"a": 1}\n', '{"b": 2}\n')
    assert "closed its stdin" in objects[0]["__error"]

    def refusing_popen(*args, **kwargs):
        raise OSError("no codex")

    monkeypatch.setattr(limits.subprocess, "Popen", refusing_popen)
    objects = limits._app_server_query("/tmp", '{"a": 1}\n')
    assert "could not be started" in objects[0]["__error"]


def test_the_path_default_is_used_when_the_environment_has_none(monkeypatch):
    monkeypatch.delenv("PATH", raising=False)
    assert limits._path() == "/usr/bin:/bin"


def test_a_window_with_an_unparseable_reset_keeps_its_percentage(tmp_path: Path):
    """A bad reset is not a reason to drop a percentage the provider did state."""

    reg = registry_of(tmp_path, CODEX)
    viewed = limits.view(
        reg,
        env={},
        query=lambda home, *msgs: answer(
            rate_limits({"usedPercent": 4, "windowDurationMins": 300, "resetsAt": "later"}, None)
        ),
        clock=lambda: 1.0,
    )
    observation = viewed.observations[0]
    assert observation.primary is not None
    assert observation.primary.used_percent == 4
    assert observation.primary.resets_at is None


def test_the_real_pause_reaches_the_clock(monkeypatch):
    """`_pause` is the one real wait, and it is asserted here rather than by a timed test.

    Its body is a single `sleep`; replacing the clock proves the call is routed to it
    without making the suite spend a second per invocation.
    """

    calls: list[float] = []
    monkeypatch.setattr(limits, "_time", type("T", (), {"sleep": staticmethod(calls.append)}))
    limits._pause(0.25)
    assert calls == [0.25]
