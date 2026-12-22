"""Strict context settings and role-profile loading from agctl.toml."""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl import config as ag_config


PROFILE = '''
[[role_profile]]
id = "impl-deepseek"
role = "implementer"
model = "illustrative-deepseek"
effort = "high"
context_window = 320000
output_reserve = 8000
fresh = 0.30
cache_read = 0.006
output = 1.20
history_miss_fraction = 0
'''


def _load(tmp_path, text: str, *, explicit: bool = False):
    path = tmp_path / "selected.toml" if explicit else tmp_path / "home" / ag_config.TOML_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    env = {"AGCTL_TOML": str(path)} if explicit else {"CONTROLLER_HOME": str(path.parent)}
    return ag_config.load(env, cwd=tmp_path), path


def test_an_absent_context_table_uses_the_documented_sampling_defaults(tmp_path):
    resolved, _ = _load(tmp_path, "[runs]\nlegacy_dirs = []\n")

    assert resolved.context == ag_config.ContextSettings(5, 30, 3)
    assert resolved.context.as_dict() == {
        "min_growth_samples": 5,
        "recent_requests": 30,
        "min_reset_samples": 3,
    }
    assert resolved.role_profiles == ()


def test_context_settings_and_role_profile_load_from_agctl_toml(tmp_path):
    resolved, path = _load(
        tmp_path,
        "[context]\nmin_growth_samples = 8\nrecent_requests = 12\nmin_reset_samples = 4\n" + PROFILE,
        explicit=True,
    )

    assert resolved.toml_path == path
    assert resolved.context == ag_config.ContextSettings(8, 12, 4)
    (profile,) = resolved.role_profiles
    assert (profile.id, profile.role, profile.model, profile.effort) == (
        "impl-deepseek",
        "implementer",
        "illustrative-deepseek",
        "high",
    )
    assert profile.advice_values() == {
        "pricing": {"fresh": 0.30, "cache_read": 0.006, "output": 1.20},
        "context_window": 320000,
        "output_reserve": 8000,
        "history_miss_fraction": 0.0,
    }


def test_role_profile_accepts_explicit_cache_write_tariff_pair(tmp_path):
    resolved, _ = _load(
        tmp_path,
        PROFILE + "cache_write = 0.4\nwrite_fraction = 0.5\n",
    )

    profile = resolved.role_profiles[0]
    assert profile.cache_write == 0.4
    assert profile.write_fraction == 0.5
    assert profile.advice_values()["pricing"] == {
        "fresh": 0.30,
        "cache_read": 0.006,
        "output": 1.20,
        "cache_write": 0.4,
        "write_fraction": 0.5,
    }


def test_direct_profile_keeps_unpaired_write_fraction_visible():
    profile = ag_config.RoleProfile(
        id="manual",
        role="implementer",
        model="example",
        effort="high",
        context_window=1000,
        output_reserve=100,
        fresh=0.3,
        cache_read=0.006,
        output=1.2,
        history_miss_fraction=0,
        write_fraction=0.5,
    )

    assert profile.advice_values()["pricing"]["write_fraction"] == 0.5


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[mystery]\nvalue = 1\n", "top level names unknown key.*mystery"),
        ("[context]\nmisspelled = 1\n", r"\[context\].*unknown key.*misspelled"),
        ("context = 1\n", r"\[context\] must be a table"),
        ("[context]\nrecent_requests = 0\n", r"\[context\].recent_requests.*positive integer"),
        ("[context]\nmin_reset_samples = true\n", r"\[context\].min_reset_samples.*positive integer"),
        ("role_profile = {}\n", r"\[\[role_profile\]\].*array of tables"),
        ("role_profile = [1]\n", r"\[\[role_profile\]\] entry 1 must be a table"),
        (PROFILE.replace('effort = "high"', 'effort = "turbo"'), r"\[\[role_profile\]\].*\.effort.*turbo"),
        (PROFILE.replace('id = "impl-deepseek"', 'id = "   "'), r"\[\[role_profile\]\].*\.id.*non-empty string"),
        (PROFILE.replace('role = "implementer"', 'role = 7'), r"\[\[role_profile\]\].*\.role.*non-empty string"),
        (PROFILE.replace("context_window = 320000", "context_window = 0"), r"\[\[role_profile\]\].*\.context_window.*positive integer"),
        (PROFILE.replace("output_reserve = 8000", "output_reserve = 320000"), r"\[\[role_profile\]\].*\.output_reserve.*less than context_window"),
        (PROFILE.replace("history_miss_fraction = 0", "history_miss_fraction = 1.1"), r"\[\[role_profile\]\].*\.history_miss_fraction.*between 0 and 1"),
        (PROFILE + "\n" + PROFILE, r"\[\[role_profile\]\].id duplicates profile id"),
        (PROFILE.replace("output = 1.20\n", "output = 1.20\nunknown_price = 9\n"), r"\[\[role_profile\]\] entry 1.*unknown key.*unknown_price"),
        (PROFILE.replace("history_miss_fraction = 0\n", ""), r"\[\[role_profile\]\] entry 1.*history_miss_fraction"),
        (PROFILE.replace("history_miss_fraction = 0", "history_miss_fraction = -0.1"), r"\[\[role_profile\]\].*\.history_miss_fraction.*non-negative"),
        (PROFILE + "cache_write = 0.4\n", r"\[\[role_profile\]\].*\.write_fraction is required when cache_write is set"),
        (PROFILE + "write_fraction = 0.5\n", r"\[\[role_profile\]\].*\.write_fraction requires cache_write"),
        # A hint above 100 % is not "above the usable window" — it is a percentage
        # error, and the refusal must say so rather than silently accepting 150 %.
        (PROFILE + "compact_hint_percent = 101\n", r"\[\[role_profile\]\].*\.compact_hint_percent must be at most 100"),
    ],
)
def test_malformed_context_and_profile_values_refuse_with_file_table_and_key(tmp_path, text, message):
    path = tmp_path / "home" / ag_config.TOML_NAME
    with pytest.raises(ag_config.ConfigError, match=message) as caught:
        _load(tmp_path, text)
    assert str(path) in str(caught.value)
    assert caught.value.exit_code == 2


def test_agctl_toml_environment_selection_still_applies_to_context(tmp_path):
    path = tmp_path / "external.toml"
    path.write_text("[context]\nrecent_requests = 17\n", encoding="utf-8")

    resolved = ag_config.load({"AGCTL_TOML": str(path)}, cwd=tmp_path)

    assert resolved.toml_path == path
    assert resolved.context.recent_requests == 17
    assert resolved.context.min_growth_samples == 5


def test_context_config_fragment_in_consumer_guide_loads_with_the_shipped_loader(tmp_path):
    docs = Path(__file__).resolve().parents[2] / "docs/CONSUMERS.md"
    section = docs.read_text(encoding="utf-8").split("## 8. Configure and run context economics", 1)[1]
    block = section.split("```text\n", 1)[1].split("\n```", 1)[0]
    path = tmp_path / "consumer-agctl.toml"
    path.write_text(block, encoding="utf-8")

    resolved = ag_config.load({"AGCTL_TOML": str(path)}, cwd=tmp_path)

    assert resolved.context == ag_config.ContextSettings(5, 30, 3)
    assert resolved.role_profiles[0].id == "impl-example"
