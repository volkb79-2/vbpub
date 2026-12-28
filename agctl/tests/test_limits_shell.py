"""CTL-238 slice 2: the document join (`ctl-limits.sh --json` -> `agctl-limits/1`).

The converter is PURE: every test hands it an in-memory document or a file and asserts the
observations/hints/unmapped it yields. The one CLI seam (`agctl limits --from-shell`) is
exercised through `limits_view` with a forbidden app-server query, proving the join starts
no provider channel.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from agctl import accounts, cli as agcli, config as ag_config
from agctl import limits_shell as shell
from agctl import config as ag_config_mod

HEADER = "schema_version = 1\n"
GENERATED = "2026-12-28T12:00:00Z"
GENERATED_EPOCH = 1798459200.0  # 2026-12-28T12:00:00Z

CODEX = (
    '[[account]]\nlabel = "codex:github2"\nid = "github2"\nharness = "pi"\n'
    'provider = "openai-codex"\nauth_home = "~/.codex-github2"\n'
)
OD = (
    '[[account]]\nlabel = "opendesign:volker"\nid = "volker"\nharness = "pi"\n'
    'provider = "opendesign"\nkey_var = "OD_KEY"\n'
)
OD_CODEX = (
    '[[account]]\nlabel = "codex:opendesign-volker"\nid = "opendesign-volker"\nharness = "pi"\n'
    'provider = "opendesign"\nkey_var = "OD_KEY"\nauth_home = "~/.codex-opendesign-volker"\n'
)
NO_HOME = (
    '[[account]]\nlabel = "anthropic:subscription"\nid = "subscription"\nharness = "claude"\n'
    'provider = "anthropic"\nauth_home = "~/.claude"\ncredential_file = ".credentials.json"\n'
)


def registry_of(tmp_path: Path, *elements: str) -> accounts.AccountRegistry:
    path = tmp_path / "accounts.toml"
    path.write_text(HEADER + "".join(elements), encoding="utf-8")
    return accounts.load(path)


def window(percent=None, reset=None, renewed=None):
    return {"used_percent": percent, "resets_at": None, "resets_at_epoch": reset, "renewed": renewed}


def row(home="~/.codex-github2", *, route="luna", label="luna", five=None, weekly=None,
        age=None, stale=None, blocked=None, blocked_epoch=None, extra=None):
    body = {
        "route": route, "label": label, "codex_home": home, "age_hours": age, "stale": stale,
        "five_hour": five if five is not None else window(),
        "weekly": weekly if weekly is not None else window(),
    }
    if blocked is not None:
        body["blocked"] = blocked
    if blocked_epoch is not None:
        body["blocked_until_epoch"] = blocked_epoch
    if extra:
        body.update(extra)
    return body


def document(*rows, generated=GENERATED):
    return {"generated_at": generated, "routes": list(rows)}


def test_a_live_row_maps_by_home_into_one_observation_with_both_windows(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(
            row(
                five=window(0.0, 1798477308.0, False),
                weekly=window(3.0, 1799022492.0, False),
            )
        ),
        reg,
    )
    assert joined.unmapped == ()
    assert len(joined.observations) == 1
    observation = joined.observations[0]
    assert observation.account == "codex:github2"
    assert observation.source == "ctl-limits.sh"
    assert observation.observed_at == GENERATED_EPOCH
    assert observation.primary.window_minutes == 300.0
    assert observation.primary.used_percent == 0.0
    assert observation.secondary.window_minutes == 10080.0
    assert observation.secondary.resets_at == 1799022492.0
    assert observation.detail is None


def test_the_home_match_expands_the_tilde_so_both_spellings_compare_equal(tmp_path: Path):
    # One side spells the home with `~`, the other with an absolute path: the SAME home.
    reg = registry_of(tmp_path, CODEX)
    expanded = str(Path("~/.codex-github2").expanduser())
    joined = shell.from_shell(
        document(row(home=expanded, five=window(5.0, 100.0, False))), reg
    )
    assert [o.account for o in joined.observations] == ["codex:github2"]
    assert joined.unmapped == ()


def test_one_home_shared_by_two_labels_emits_an_observation_under_each(tmp_path: Path):
    shared = (
        '[[account]]\nlabel = "codex:shared"\nid = "shared"\nharness = "pi"\n'
        'provider = "openai-codex"\nauth_home = "~/.codex-shared"\n'
        '[[account]]\nlabel = "opendesign:shared"\nid = "shared"\nharness = "pi"\n'
        'provider = "opendesign"\nauth_home = "~/.codex-shared"\n'
    )
    reg = registry_of(tmp_path, shared)
    joined = shell.from_shell(
        document(row(home="~/.codex-shared", five=window(1.0, 200.0, False))), reg
    )
    assert [o.account for o in joined.observations] == [
        "codex:shared", "opendesign:shared"
    ]
    assert all(o.primary.used_percent == 1.0 for o in joined.observations)


def test_an_account_without_a_home_is_never_matched(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX, OD, NO_HOME)
    # `opendesign:volker` declares no home at all: a row naming its would-be home
    # cannot match it, and `~/.codex-nobody` matches nothing declared.
    joined = shell.from_shell(
        document(row(home="~/.codex-nobody", five=window(1.0, 5.0, False))), reg
    )
    assert joined.observations == ()
    assert joined.unmapped and "no declared account's auth_home" in joined.unmapped[0]


def test_a_renewed_window_does_not_carry_the_previous_windows_percentage(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(row(five=window(99.0, 200.0, True))), reg
    )
    observation = joined.observations[0]
    # The past window's 99% must NOT be read as current usage; the future reset stays.
    assert observation.primary.used_percent is None
    assert observation.primary.resets_at == 200.0
    assert observation.used_percent is None
    assert observation.detail is None, "a stated-window row is not a no-figure row"


def test_a_renewed_window_with_no_reset_is_not_a_window_at_all(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(document(row(five=window(99.0, None, True))), reg)
    observation = joined.observations[0]
    assert observation.primary is None
    assert observation.used_percent is None
    assert "states no window percentage" in observation.detail


def test_a_row_with_no_figure_is_unknown_with_a_detail_never_a_zero(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(row(age=10.5, stale=True, five=window(), weekly=window())), reg
    )
    observation = joined.observations[0]
    assert observation.used_percent is None
    assert observation.primary is None and observation.secondary is None
    assert "stale" in observation.detail and "10.5h" in observation.detail
    payload = joined.payload(registry=reg.path)
    assert payload["observations"][0]["class"] == "unknown"
    assert payload["observations"][0]["used_percent"] is None


def test_a_no_figure_row_that_is_not_stale_says_so_in_its_detail(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(document(row(age=1.0, stale=False)), reg)
    assert "states no window percentage" in joined.observations[0].detail


def test_a_window_that_is_not_a_dict_is_ignored_and_a_non_number_percentage_is_ignored(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(row(five="broken", weekly={"used_percent": True, "resets_at_epoch": None})),
        reg,
    )
    observation = joined.observations[0]
    assert observation.primary is None and observation.secondary is None
    assert observation.used_percent is None


def test_a_reset_only_window_is_carried_with_no_percentage(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(document(row(five=window(None, 400.0, None))), reg)
    observation = joined.observations[0]
    assert observation.primary is not None
    assert observation.primary.used_percent is None
    assert observation.primary.resets_at == 400.0
    assert observation.detail is None


def test_an_unmapped_row_is_reported_not_dropped(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(row(home="~/.codex-unknown", route="deepseek-volker")), reg
    )
    assert joined.observations == ()
    assert len(joined.unmapped) == 1
    assert "deepseek-volker" in joined.unmapped[0]
    assert "no declared account's auth_home" in joined.unmapped[0]


def test_an_unmapped_row_without_a_home_or_route_names_what_is_missing(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    for body, expected in (
        (row(home="", route="x"), "no codex_home"),
        ({"codex_home": None}, "route ?: the row declares no codex_home"),
        (row(home="   "), "no codex_home"),
    ):
        joined = shell.from_shell({"routes": [body]}, reg)
        assert joined.unmapped, body
        assert expected in joined.unmapped[0], (expected, joined.unmapped)


def test_an_unparseable_or_absent_generated_at_is_zero_not_a_crash(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    for generated in (None, "not-a-time", "   ", "2026-12-28 12:00:00"):
        joined = shell.from_shell(document(row(five=window(1.0, 2.0, False)), generated=generated),
                                  reg)
        # The first spelling parses as naive local time only if it has no offset; ours is
        # accepted by fromisoformat and compared as-is, so just assert the others are 0.
        if generated in (None, "not-a-time", "   "):
            assert joined.observations[0].observed_at == 0.0
        else:
            assert isinstance(joined.observations[0].observed_at, float)


def test_a_future_block_is_a_hint_and_a_past_or_unset_block_is_not(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX)
    joined = shell.from_shell(
        document(
            row(blocked=True, blocked_epoch=GENERATED_EPOCH + 300.0),
            row(route="other", blocked=False, blocked_epoch=GENERATED_EPOCH + 300.0),
            row(route="third", blocked=True, blocked_epoch=GENERATED_EPOCH - 300.0),
            row(route="fourth", blocked=True),
            row(route="fifth", blocked=True, blocked_epoch="later"),
        ),
        reg,
    )
    assert len(joined.hints) == 1
    hint = joined.hints[0]
    assert hint.account == "codex:github2"
    assert hint.blocked_until_epoch == GENERATED_EPOCH + 300.0
    assert hint.window_end_epoch is None
    assert hint.observed_at == GENERATED_EPOCH
    payload = joined.payload(registry=reg.path)
    assert payload["hints"][0]["account"] == "codex:github2"


def test_an_account_sharing_the_key_variable_is_carried_under_the_same_observation(tmp_path: Path):
    # A Codex-home OD row (~/.codex-opendesign-volker, label codex:opendesign-volker) is the
    # SAME Open Design account as `opendesign:volker` (same key_var): the policy route's label
    # must see the window. Facts only: same declared key variable.
    reg = registry_of(
        tmp_path, OD,
        '[[account]]\nlabel = "codex:opendesign-volker"\nid = "opendesign-volker"\n'
        'harness = "pi"\nprovider = "opendesign"\nkey_var = "OD_KEY"\n'
        'auth_home = "~/.codex-opendesign-volker"\n',
    )
    joined = shell.from_shell(
        document(row(home="~/.codex-opendesign-volker", five=window(5.0, 600.0, False))), reg
    )
    assert sorted(o.account for o in joined.observations) == [
        "codex:opendesign-volker", "opendesign:volker"
    ]


def test_hints_are_emitted_for_every_label_sharing_a_home(tmp_path: Path):
    shared = (
        '[[account]]\nlabel = "codex:shared"\nid = "shared"\nharness = "pi"\n'
        'provider = "openai-codex"\nauth_home = "~/.codex-shared"\n'
        '[[account]]\nlabel = "opendesign:shared"\nid = "shared"\nharness = "pi"\n'
        'provider = "opendesign"\nauth_home = "~/.codex-shared"\n'
    )
    reg = registry_of(tmp_path, shared)
    joined = shell.from_shell(
        document(row(home="~/.codex-shared", blocked=True,
                     blocked_epoch=GENERATED_EPOCH + 10.0)),
        reg,
    )
    assert sorted(hint.account for hint in joined.hints) == ["codex:shared", "opendesign:shared"]


@pytest.mark.parametrize(
    ("document_body", "expected"),
    (
        ([], "must be a JSON object"),
        ({}, "no 'routes' list"),
        ({"routes": "no"}, "no 'routes' list"),
        ({"routes": [1]}, "routes[0] must be an object"),
    ),
)
def test_a_malformed_document_is_refused_and_names_the_file(tmp_path: Path, document_body, expected):
    reg = registry_of(tmp_path, CODEX)
    with pytest.raises(ag_config_mod.ConfigError) as raised:
        shell.from_shell(document_body, reg, path=Path("/tmp/shell.json"))
    assert "/tmp/shell.json" in str(raised.value)
    assert expected in str(raised.value)


def test_the_payload_carries_both_windows_and_the_sorted_rows(tmp_path: Path):
    reg = registry_of(tmp_path, CODEX, OD_CODEX)
    joined = shell.from_shell(
        document(
            row(home="~/.codex-github2", five=window(1.0, 2.0, False),
                weekly=window(3.0, 4.0, False)),
            row(home="~/.codex-opendesign-volker", route="deepseek-volker",
                five=window(5.0, 6.0, False)),
        ),
        reg,
    )
    payload = joined.payload(registry=reg.path)
    assert payload["schema"] == "agctl-limits/1"
    assert [item["account"] for item in payload["observations"]] == [
        "codex:github2", "codex:opendesign-volker"
    ]
    first = payload["observations"][0]
    assert first["class"] == "live"
    assert first["used_percent"] == 3.0
    assert first["primary"] == {"used_percent": 1.0, "window_minutes": 300.0, "resets_at": 2.0}
    assert first["secondary"] == {
        "used_percent": 3.0, "window_minutes": 10080.0, "resets_at": 4.0
    }
    second = payload["observations"][1]
    assert second["primary"]["used_percent"] == 5.0
    assert second["secondary"] is None


def test_load_shell_json_refuses_an_unreadable_or_non_object_file(tmp_path: Path):
    missing = tmp_path / "absent.json"
    with pytest.raises(ag_config_mod.ConfigError) as raised:
        shell.load_shell_json(missing)
    assert str(missing) in str(raised.value)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ag_config_mod.ConfigError) as raised:
        shell.join_file(bad, registry_of(tmp_path, CODEX))
    assert "cannot be read" in str(raised.value)
    scalar = tmp_path / "scalar.json"
    scalar.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ag_config_mod.ConfigError) as raised:
        shell.load_shell_json(scalar)
    assert "must be a JSON object" in str(raised.value)


class Output:
    def __init__(self) -> None:
        self.last = None

    def primary(self, value) -> None:  # noqa: ANN001 - cli-extended's Output shape
        self.last = value


class FakeRuntime:
    def __init__(self, json_mode: bool = False) -> None:
        self.json_mode = json_mode
        self.output = Output()


def args_of(**overrides) -> argparse.Namespace:
    values: dict[str, object] = {"registry": None, "from_shell": None}
    values.update(overrides)
    return argparse.Namespace(**values)


def config_setup(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    accounts_path = home / "accounts.toml"
    accounts_path.write_text(HEADER + CODEX, encoding="utf-8")
    config = ag_config.load({"CONTROLLER_HOME": str(home)}, cwd=tmp_path)
    return home, config


SHELL_DOCUMENT = {
    "generated_at": GENERATED,
    "routes": [
        {
            "route": "luna", "label": "luna", "codex_home": "~/.codex-github2",
            "age_hours": 1.0, "stale": None,
            "five_hour": {"used_percent": 4.0, "resets_at": None, "resets_at_epoch": 1798477308.0,
                          "renewed": False},
            "weekly": {"used_percent": 3.0, "resets_at": None, "resets_at_epoch": 1799022492.0,
                       "renewed": False},
        },
        {
            "route": "deepseek-volker", "label": "deepseek-volker",
            "codex_home": "~/.codex-opendesign-volker", "blocked": True,
            "blocked_until_epoch": GENERATED_EPOCH + 60.0,
            "five_hour": {"used_percent": None, "resets_at": None, "resets_at_epoch": None,
                          "renewed": None},
            "weekly": {"used_percent": None, "resets_at": None, "resets_at_epoch": None,
                       "renewed": None},
        },
    ],
}


def test_the_limits_view_from_shell_never_queries_a_provider_and_renders_both_forms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    home, config = config_setup(tmp_path)
    shell_path = tmp_path / "shell.json"
    shell_path.write_text(json.dumps(SHELL_DOCUMENT), encoding="utf-8")
    from agctl import limits as limits_reader

    def forbidden(*args, **kwargs):  # pragma: no cover - reached only on a regression
        raise AssertionError("--from-shell must not start a provider query")

    monkeypatch.setattr(limits_reader, "_app_server_query", forbidden)
    runtime = FakeRuntime()
    assert agcli.limits_view(
        args_of(from_shell=shell_path), runtime, config=config, env={}
    ) == 0
    text = runtime.output.last
    assert "codex:github2 live primary_used_percent=4" in text
    assert "unmapped route deepseek-volker" in text
    json_runtime = FakeRuntime(json_mode=True)
    assert agcli.limits_view(
        args_of(from_shell=shell_path), json_runtime, config=config, env={}
    ) == 0
    payload = json_runtime.output.last
    assert payload["schema"] == "agctl-limits/1"
    assert payload["unmapped"] and "deepseek-volker" in payload["unmapped"][0]
