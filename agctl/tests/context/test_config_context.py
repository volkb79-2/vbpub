"""Strict context settings and role-profile loading from agctl.toml."""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl import config as ag_config


PROFILE = '''
[[role_profile]]
id = "impl-deepseek"
role = "implementer"
model = "deepseek-v4.1-flash-eco-1214"
effort = "high"
context_window = 320000
output_reserve = 8000
history_miss_fraction = 0
'''

# A model the shipped table does not declare, priced inline on the profile.
EXPLICIT_PROFILE = '''
[[role_profile]]
id = "impl-illustrative"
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
        "deepseek-v4.1-flash-eco-1214",
        "high",
    )
    # DEC-016: eco's factor 0.27 multiplies ALL base rates: 0.081 / 0.324 / 0.00162 per M.
    assert profile.advice_values() == {
        "pricing": {"fresh": 0.081, "cache_read": 0.006 * 0.27, "output": 0.324},
        "context_window": 320000,
        "output_reserve": 8000,
        "history_miss_fraction": 0.0,
    }


def test_model_table_prices_each_shipped_model_and_defaults_factor_to_one(tmp_path):
    resolved, _ = _load(tmp_path, PROFILE)

    table = resolved.model_prices
    assert table is not None
    assert table.source.name == "models.defaults.toml"
    for model in ("deepseek-v4.1-flash-eco-1214", "deepseek-v4.1-flash",
                  "deepseek-v4-pro", "deepseek-v4-flash"):
        assert model in table.models
    assert table.models["deepseek-v4.1-flash"].factor == 1.0
    assert table.models["deepseek-v4.1-flash"].effective() == {
        "fresh": 0.30, "cache_read": 0.006, "output": 1.20,
    }
    assert table.models["deepseek-v4-pro"].effective() == {
        "fresh": 0.30, "cache_read": 0.006, "output": 1.20,
    }


def test_provider_override_beats_the_model_default(tmp_path):
    # DEC-016: a per-provider override (factor and/or rates) beats the model default when the
    # profile names its provider. The inline `[provider."<p>".model."<id>"]` table in agctl.toml
    # layers over the resolved models.toml.
    resolved, _ = _load(
        tmp_path,
        PROFILE.replace('effort = "high"', 'provider = "opendesign"\neffort = "high"')
        + '\n[provider."opendesign".model."deepseek-v4.1-flash-eco-1214"]\nfactor = 0.5\n',
    )

    (profile,) = resolved.role_profiles
    assert profile.provider == "opendesign"
    assert profile.advice_values()["pricing"] == {
        "fresh": 0.15, "cache_read": 0.003, "output": 0.60,
    }


def test_model_and_provider_override_in_models_toml_layer(tmp_path):
    # `~/.config/agctl/models.toml` overrides the shipped default, and its provider override
    # applies to a profile that names that provider.
    live = tmp_path / "xdg" / ag_config.CONFIG_DIR_NAME
    live.mkdir(parents=True)
    (live / "models.toml").write_text(
        'schema_version = 1\n'
        '[model."deepseek-v4.1-flash-eco-1214"]\n'
        "input = 0.30\noutput = 1.20\ncache_read = 0.006\nfactor = 0.10\n"
        '[provider."opendesign".model."deepseek-v4.1-flash-eco-1214"]\n'
        "factor = 0.5\n",
        encoding="utf-8",
    )
    path = tmp_path / "home" / ag_config.TOML_NAME
    path.parent.mkdir(parents=True)
    path.write_text(
        PROFILE.replace('effort = "high"', 'provider = "opendesign"\neffort = "high"'),
        encoding="utf-8",
    )
    env = {
        "HOME": str(tmp_path / "user"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "CONTROLLER_HOME": str(path.parent),
    }

    resolved = ag_config.load(env, cwd=tmp_path)

    table = resolved.model_prices
    assert table is not None and table.source == live / "models.toml"
    assert table.layer == ag_config.LAYER_CONFIG
    assert table.models["deepseek-v4.1-flash-eco-1214"].factor == 0.10
    assert table.resolve("deepseek-v4.1-flash-eco-1214") == table.models["deepseek-v4.1-flash-eco-1214"]
    override = table.resolve("deepseek-v4.1-flash-eco-1214", "opendesign")
    assert override is not None and override.factor == 0.5
    (profile,) = resolved.role_profiles
    assert profile.advice_values()["pricing"] == {
        "fresh": 0.15, "cache_read": 0.003, "output": 0.60,
    }


def test_unknown_model_without_explicit_price_refuses_naming_file_table_and_key(tmp_path):
    text = PROFILE.replace("deepseek-v4.1-flash-eco-1214", "mystery-model")
    path = tmp_path / "home" / ag_config.TOML_NAME
    with pytest.raises(ag_config.ConfigError) as caught:
        _load(tmp_path, text)
    message = str(caught.value)
    assert str(path) in message
    assert "mystery-model" in message
    assert 'model."mystery-model"' in message
    assert "models.toml" in message
    assert caught.value.exit_code == 2


def test_role_profile_repeating_a_table_price_refuses(tmp_path):
    # DECISION-2026-12-PRODUCT-SHAPE §4b: a profile that repeats a price the model table
    # already prices refuses; one price for one model has one home.
    path = tmp_path / "home" / ag_config.TOML_NAME
    with pytest.raises(ag_config.ConfigError) as caught:
        _load(tmp_path, PROFILE + "fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n")
    message = str(caught.value)
    assert str(path) in message
    assert "repeats price key" in message and "cache_read, fresh, output" in message


def test_unknown_model_with_explicit_prices_is_accepted_and_works(tmp_path):
    # A model the table does not declare may carry explicit prices on the profile.
    resolved, _ = _load(
        tmp_path,
        PROFILE.replace("deepseek-v4.1-flash-eco-1214", "illustrative-deepseek")
        + "fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n",
    )

    (profile,) = resolved.role_profiles
    assert profile.advice_values()["pricing"] == {
        "fresh": 0.30, "cache_read": 0.006, "output": 1.20,
    }


def test_model_table_entry_accepts_the_cache_write_tariff_pair(tmp_path):
    resolved, _ = _load(
        tmp_path,
        PROFILE
        + '\n[provider."opendesign".model."deepseek-v4.1-flash-eco-1214"]\n'
        "cache_write = 0.4\nwrite_fraction = 0.5\n",
    )

    table = resolved.model_prices
    override = table.resolve("deepseek-v4.1-flash-eco-1214", "opendesign")
    assert override.cache_write == 0.4 and override.write_fraction == 0.5
    assert override.factor == 0.27  # inherited from the model default when the override omits it


def test_model_price_effective_applies_factor_to_every_rate_and_keeps_write_pair():
    price = ag_config.ModelPrice(input=0.30, output=1.20, cache_read=0.006,
                                 cache_write=0.4, write_fraction=0.5, factor=0.27)
    assert price.effective() == {
        "fresh": 0.081, "cache_read": 0.006 * 0.27, "output": 0.324,
        "cache_write": 0.4 * 0.27, "write_fraction": 0.5,
    }
    assert ag_config.ModelPrice(input=0.3, output=1.2, cache_read=0.006).effective() == {
        "fresh": 0.3, "cache_read": 0.006, "output": 1.2,
    }


def test_explicit_cache_write_pair_on_an_unlisted_model_profile(tmp_path):
    resolved, _ = _load(
        tmp_path,
        PROFILE.replace("deepseek-v4.1-flash-eco-1214", "illustrative-deepseek")
        + "fresh = 0.30\ncache_read = 0.006\noutput = 1.20\n"
        "cache_write = 0.4\nwrite_fraction = 0.5\n",
    )

    profile = resolved.role_profiles[0]
    assert profile.price.cache_write == 0.4
    assert profile.price.write_fraction == 0.5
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
        price=ag_config.ModelPrice(0.3, 1.2, 0.006, write_fraction=0.5),
        history_miss_fraction=0,
    )

    assert profile.advice_values()["pricing"]["write_fraction"] == 0.5


def test_model_table_and_provider_overrides_refuse_malformed_shapes(tmp_path):
    bad_cases = [
        (
            '[model."m"]\ninput = 0.3\n',
            r'missing required key.*output',
        ),
        (
            '[model."m"]\ninput = 0.3\noutput = 1.2\ncache_read = 0.006\nfactor = 0\n',
            r"\.factor must be a non-negative|\.factor must be a positive",
        ),
        (
            '[model."m"]\ninput = 0.3\noutput = 1.2\ncache_read = 0.006\nbogus = 1\n',
            r'\[model\."m"\] has unknown key.*bogus',
        ),
        (
            '[model."m"]\ninput = 0.3\noutput = 1.2\ncache_read = 0.006\ncache_write = 0.4\n',
            r"write_fraction is required when cache_write is set",
        ),
        (
            '[provider."p"]\nnope = 1\n',
            r'\[provider\."p"\] must contain only',
        ),
        (
            'model = "not-a-table"\n',
            r"\[model\] must be a table",
        ),
    ]
    for text, message in bad_cases:
        with pytest.raises(ag_config.ConfigError, match=message):
            _load(tmp_path, text)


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
        (PROFILE.replace("history_miss_fraction = 0\n", "unknown_price = 9\nhistory_miss_fraction = 0\n"), r"\[\[role_profile\]\] entry 1.*unknown key.*unknown_price"),
        (PROFILE.replace("history_miss_fraction = 0\n", ""), r"\[\[role_profile\]\] entry 1.*history_miss_fraction"),
        (PROFILE.replace("history_miss_fraction = 0", "history_miss_fraction = -0.1"), r"\[\[role_profile\]\].*\.history_miss_fraction.*non-negative"),
        (EXPLICIT_PROFILE + "cache_write = 0.4\n", r"\[\[role_profile\]\].*\.write_fraction is required when cache_write is set"),
        (EXPLICIT_PROFILE + "write_fraction = 0.5\n", r"\[\[role_profile\]\].*\.write_fraction requires cache_write"),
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


def test_model_table_and_provider_overrides_cover_refusal_edges(tmp_path):
    # Non-table entries, empty ids, write_fraction rules, bad top-level shapes.
    cases = [
        ('[model]\n"m" = 1\n', r"\[model\..*\] must be a table"),
        ('[model.""]\ninput=0.3\noutput=1.2\ncache_read=0.006\n',
         r"\[model\] entry id must be a non-empty string"),
        ('provider = 1\n', r"\[provider\] must be a table"),
        ('[provider.""]\n', r"\[provider\] entry id must be a non-empty string"),
        ('[provider."p"]\nmodel = 1\n', r'\[provider\."p"\.model\] must be a table'),
        ('[provider."p".model.""]\ninput=0.3\noutput=1.2\ncache_read=0.006\n',
         r'\[provider\."p"\.model\] entry id must be a non-empty string'),
        ('[model."m"]\ninput=0.3\noutput=1.2\ncache_read=0.006\nwrite_fraction=0.5\n',
         r"\.write_fraction requires cache_write"),
    ]
    for text, message in cases:
        with pytest.raises(ag_config.ConfigError, match=message):
            _load(tmp_path, text)

    # write_fraction = 0 without cache_write is dropped to None (no cache_write tariff).
    resolved, _ = _load(
        tmp_path,
        PROFILE + '\n[model."m"]\ninput=0.3\noutput=1.2\ncache_read=0.006\nwrite_fraction=0\n',
    )
    assert resolved.model_prices.models["m"].write_fraction is None
    assert resolved.model_prices.models["m"].effective() == {
        "fresh": 0.3, "cache_read": 0.006, "output": 1.2,
    }


def test_provider_override_inherits_model_cache_write_tariff_and_overrides_factor(tmp_path):
    resolved, _ = _load(
        tmp_path,
        PROFILE
        + '\n[model."m"]\ninput=0.3\noutput=1.2\ncache_read=0.006\n'
          "cache_write=0.4\nwrite_fraction=0.5\nfactor=0.5\n"
          '[provider."p".model."m"]\nfactor=0.25\n',
    )
    override = resolved.model_prices.providers["p"]["m"]
    assert (override.cache_write, override.write_fraction, override.factor) == (0.4, 0.5, 0.25)


def test_models_toml_file_errors_refuse_naming_the_file(tmp_path):
    live = tmp_path / "xdg" / ag_config.CONFIG_DIR_NAME
    live.mkdir(parents=True)
    path = live / "models.toml"
    path.write_text("[model\n", encoding="utf-8")
    with pytest.raises(ag_config.ConfigError, match="cannot be read as TOML"):
        _load_models_live(tmp_path, live)

    path.write_text("bogus = 1\nschema_version = 1\n", encoding="utf-8")
    with pytest.raises(ag_config.ConfigError, match="unknown key.*bogus"):
        _load_models_live(tmp_path, live)

    path.write_text('schema_version = 2\n[model."m"]\ninput=0.3\noutput=1.2\ncache_read=0.006\n',
                    encoding="utf-8")
    with pytest.raises(ag_config.ConfigError, match="schema_version must be 1"):
        _load_models_live(tmp_path, live)

    path.write_bytes(b"\xff\xfe[model]\n")
    with pytest.raises(ag_config.ConfigError, match="cannot be read as TOML"):
        _load_models_live(tmp_path, live)


def _load_models_live(tmp_path, live):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / ag_config.TOML_NAME).write_text(PROFILE, encoding="utf-8")
    env = {
        "HOME": str(tmp_path / "user"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "CONTROLLER_HOME": str(home),
    }
    return ag_config.load(env, cwd=tmp_path)


def test_absent_models_table_with_no_explicit_price_refuses(tmp_path, monkeypatch):
    # No models.toml resolves at any layer (a package with none and no live file): the
    # profile has no explicit price, so the refusal names the absent table.
    package = tmp_path / "package"
    package.mkdir()
    monkeypatch.setattr(ag_config, "PACKAGE_DIR", package)
    path = tmp_path / "home" / ag_config.TOML_NAME
    with pytest.raises(ag_config.ConfigError) as caught:
        _load(tmp_path, PROFILE)
    message = str(caught.value)
    assert str(path) in message and "models.toml" in message
    assert 'model."deepseek-v4.1-flash-eco-1214"' in message
    assert caught.value.exit_code == 2


def test_unknown_model_with_partial_explicit_price_refuses_naming_missing_keys(tmp_path):
    with pytest.raises(ag_config.ConfigError, match="missing required key.*fresh"):
        _load(tmp_path, PROFILE.replace("deepseek-v4.1-flash-eco-1214", "mystery") + "cache_read=0.006\noutput=1.2\n")
