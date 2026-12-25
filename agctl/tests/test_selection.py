"""AGC-12's selector: policy in, deterministic rank out, every candidate explained.

The fixtures build REAL registries from TOML text (never hand-made objects), because an
object with the right fields asserts nothing about the loaders the selector reads.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agctl import accounts, providers, routes, selection
from agctl.config import ConfigError
from agctl.limits import Observation, Window

ACCOUNTS_HEADER = "schema_version = 1\n\n"
ROUTES_HEADER = "schema_version = 2\n\n"
PROVIDERS = """schema_version = 2

[[provider]]
id = "openai-codex"
kind = "subscription"
base_url = "https://chatgpt.example"
api_dialect = "openai-codex"
default_effort = "xhigh"

[[provider.account]]
id = "github2"
auth_home = "~/.codex-github2"

[[provider]]
id = "opendesign"
kind = "api"
base_url = "https://od.example"
api_dialect = "openai-compatible"
default_effort = "high"

[[provider.account]]
id = "one"
key_var = "OD_KEY"

[[provider.account]]
id = "two"
key_var = "OD_KEY"
"""


def account(label: str, provider: str, extra: str = "") -> str:
    """One `[[account]]` element; `label` is `prefix:account` and `id` follows its suffix."""

    suffix = label.split(":", 1)[1]
    return (
        "[[account]]\n"
        f'label = "{label}"\n'
        f'id = "{suffix}"\n'
        'harness = "pi"\n'
        f'provider = "{provider}"\n' + extra
    )


def route(route_id: str, provider: str, acct: str, model: str, effort: str) -> str:
    return (
        "[[route]]\n"
        f'id = "{route_id}"\n'
        f'provider = "{provider}"\n'
        f'account = "{acct}"\n'
        f'model = "{model}"\n'
        f'effort = "{effort}"\n'
        'harnesses = ["pi"]\n'
    )


def accounts_of(tmp_path: Path, *elements: str) -> accounts.AccountRegistry:
    path = tmp_path / "accounts.toml"
    path.write_text(ACCOUNTS_HEADER + "".join(elements), encoding="utf-8")
    return accounts.load(path)


def routes_of(tmp_path: Path, *elements: str) -> routes.RouteRegistry:
    providers_path = tmp_path / "providers.toml"
    providers_path.write_text(PROVIDERS, encoding="utf-8")
    declared = providers.load(providers_path)
    path = tmp_path / "routes.toml"
    path.write_text(ROUTES_HEADER + "".join(elements), encoding="utf-8")
    return routes.load(path, declared)


def dialects_of(tmp_path: Path) -> dict[str, str]:
    """The provider→dialect map a caller supplies, read from the same providers file."""

    declared = providers.load(tmp_path / "providers.toml")
    return {pid: provider.api_dialect for pid, provider in declared.providers.items()}


def keyed(tmp_path: Path, *labels: str) -> accounts.AccountRegistry:
    """Accounts with a resolving KEY, so credential readiness is `ready` without a home."""

    elements = tuple(
        account(label, "opendesign", 'key_var = "OD_KEY"\n') for label in labels
    )
    return accounts_of(tmp_path, *elements)


READY_ENV = {"OD_KEY": "a-value"}


def policy(**overrides) -> selection.Policy:
    base = {"role": "impl", "routes": ("a", "b"), "min_effort": None, "hint": None}
    base.update(overrides)
    return selection.Policy(**base)


def measured(account_label: str, *, primary: tuple[float, float | None] | None = None,
             secondary: tuple[float, float | None] | None = None) -> Observation:
    """An observation carrying the windows the caller states, as `(percent, resets_at)`."""

    def window(pair):
        if pair is None:
            return None
        return Window(used_percent=pair[0], window_minutes=None, resets_at=pair[1])

    return Observation(
        account=account_label, source="test", observed_at=1.0,
        primary=window(primary), secondary=window(secondary), detail=None,
    )


def select_it(tmp_path: Path, registry: accounts.AccountRegistry, route_registry,
              policy_obj: selection.Policy, *, observations=(), environment=None,
              now: float = 100.0, requested: str | None = None) -> selection.Decision:
    return selection.select(
        route_registry, registry, policy_obj, dialects_of(tmp_path),
        observations=observations,
        environment=READY_ENV if environment is None else environment,
        now=now, requested=requested,
    )


def test_an_unknown_allowance_is_eligible_and_labelled_not_zero(tmp_path: Path):
    # The record's binding rule: unknown may rank and MUST be labelled, never rendered as a
    # figure. Two candidates with no observation are both eligible and both `unknown`.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(tmp_path, registry, route_registry, policy())

    assert decision.selected in {"a", "b"}
    assert decision.source == "policy"
    assert decision.reason is None
    for candidate in decision.candidates:
        assert candidate.allowance_class == selection.UNKNOWN_ALLOWANCE
        assert candidate.eligible


def test_the_soonest_usable_reset_wins_and_an_exhausted_near_reset_does_not(tmp_path: Path):
    # The record's correction of "nearest future reset": an EXHAUSTED account with a nearer
    # reset is not a winner at all, so the measured account with a usable reset takes it.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    observations = [
        measured("opendesign:one", primary=(100.0, 110.0)),   # exhausted, resets in 10s
        measured("opendesign:two", primary=(50.0, 200.0)),    # usable, resets in 100s
    ]
    decision = select_it(tmp_path, registry, route_registry, policy(), observations=observations)

    assert decision.selected == "b"
    excluded = {c.route.id: c for c in decision.candidates if not c.eligible}
    assert "exhausted" in excluded["a"].exclusions[0]


def test_a_usable_account_with_a_sooner_reset_outranks_a_later_one(tmp_path: Path):
    # Both are usable; the rank rule is the SOONEST usable reset, which is `a` at 10s.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    observations = [
        measured("opendesign:one", secondary=(20.0, 110.0)),
        measured("opendesign:two", secondary=(20.0, 500.0)),
    ]
    decision = select_it(tmp_path, registry, route_registry, policy(), observations=observations)

    assert decision.selected == "a"
    for candidate in decision.candidates:
        assert candidate.allowance_class == selection.MEASURED
    assert {c.route.id: c.elapsed_reset for c in decision.candidates} == {"a": 10.0, "b": 400.0}


def test_a_reset_in_the_past_ranks_first_because_the_account_is_usable_now(tmp_path: Path):
    # `max(0, ...)`: a reset already past means the window is usable NOW, which is the soonest
    # possible, not a negative number that would sort before an unknown one unpredictably.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    observations = [
        measured("opendesign:one", primary=(10.0, 50.0)),   # past reset -> 0
        measured("opendesign:two", primary=(10.0, 500.0)),
    ]
    decision = select_it(tmp_path, registry, route_registry, policy(), observations=observations)

    assert decision.selected == "a"
    assert decision.candidates[0].elapsed_reset == 0.0


def test_the_route_id_breaks_a_tie_so_dict_order_never_decides(tmp_path: Path):
    # Equal on every ranked fact: the route id is the final stab, so `a` beats `b`
    # deterministically and a reversed policy order still chooses `a`.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    both_same = [
        measured("opendesign:one", primary=(50.0, 200.0)),
        measured("opendesign:two", primary=(50.0, 200.0)),
    ]
    decision = select_it(
        tmp_path, registry, route_registry, policy(routes=("b", "a")), observations=both_same
    )

    assert decision.selected == "a"


def test_an_effort_below_the_policy_floor_is_excluded_naming_the_floor(tmp_path: Path):
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "medium"),
        route("b", "opendesign", "two", "m2", "xhigh"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(min_effort="xhigh")
    )

    assert decision.selected == "b"
    low = next(c for c in decision.candidates if c.route.id == "a")
    assert "below the policy floor" in low.exclusions[0]
    assert "xhigh" in low.exclusions[0]


def test_a_missing_credential_is_excluded_with_the_resolver_reason(tmp_path: Path):
    # The same readiness answer `agctl providers` prints: a key that does not resolve is
    # not-ready, and the reason is the resolver's own text naming the variable.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(), environment={}
    )

    assert decision.selected is None
    assert "OD_KEY" in decision.reason
    for candidate in decision.candidates:
        assert candidate.credential_state == "not_ready"


def test_a_policy_route_the_registry_does_not_declare_refuses(tmp_path: Path):
    # A mistyped candidate id is a configuration error naming what IS declared, not a silent
    # empty list that would look like "no route is suitable".
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "high"))
    with pytest.raises(ConfigError) as raised:
        select_it(tmp_path, registry, route_registry, policy(routes=("a", "nope")))

    assert "nope" in str(raised.value)
    assert "declared routes are: a" in str(raised.value)
    assert raised.value.exit_code == 2


def test_a_route_whose_account_label_is_undeclared_is_excluded_not_crashing(tmp_path: Path):
    # The route resolves against the provider registry at load, but the ACCOUNT registry is a
    # different file: a route whose label it does not declare must be an exclusion a reader
    # can see, not an exception that hides every other candidate.
    registry = accounts_of(tmp_path, account("opendesign:one", "opendesign", 'key_var = "OD_KEY"\n'))
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(tmp_path, registry, route_registry, policy())

    assert decision.selected == "a"
    missing = next(c for c in decision.candidates if c.route.id == "b")
    assert not missing.eligible
    assert "opendesign:two" in missing.exclusions[0]


def test_the_hint_is_honoured_even_when_its_route_is_excluded(tmp_path: Path):
    # The operator's binding rule: a report may SAY the hint's route is unsuitable but never
    # overrides the hint. Here `b` is the policy winner, and the hint's `a` is chosen anyway.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "medium"),
        route("b", "opendesign", "two", "m2", "xhigh"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(min_effort="xhigh", hint="a")
    )

    assert decision.selected == "a"
    assert decision.source == "hint"
    assert decision.hint_route == "a"
    assert "the hint is honoured" in decision.reason
    assert "below the policy floor" in decision.reason


def test_a_clean_hint_reports_no_warning(tmp_path: Path):
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "xhigh"),
        route("b", "opendesign", "two", "m2", "xhigh"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(routes=("a",), hint="a")
    )

    assert decision.selected == "a"
    assert decision.reason is None


def test_a_requested_pin_beats_the_config_hint_and_is_audited(tmp_path: Path):
    # `requested` is the OPERATOR/controller hint from the command line; the policy's own
    # `hint` is configuration. The record's order is hint > policy, and the command-line
    # pin is the more specific hint, so it wins and is reported as the hint's source.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(hint="b"), requested="a"
    )

    assert decision.selected == "a"
    assert decision.source == "hint"


def test_a_hint_naming_an_undeclared_route_refuses_to_select_and_says_so(tmp_path: Path):
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "high"))
    decision = select_it(tmp_path, registry, route_registry, policy(routes=("a",)), requested="ghost")

    assert decision.selected is None
    assert "ghost" in decision.reason
    assert "declared routes are: a" in decision.reason


def test_a_hint_outside_the_policy_candidates_is_still_honoured(tmp_path: Path):
    # The hint names a DECLARED route the policy did not list. It is honoured (the controller
    # decides), and the report states that its suitability was not evaluated.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(tmp_path, registry, route_registry, policy(routes=("a",)), requested="b")

    assert decision.selected == "b"
    assert "not evaluated" in decision.reason


def test_render_states_every_candidate_and_its_allowance_class(tmp_path: Path):
    # The report must show BOTH a chosen route and the fate of each one that did not win:
    # an operator reading "b" needs to know `a` was considered and why it lost.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "medium"),
        route("b", "opendesign", "two", "m2", "xhigh"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(min_effort="xhigh"),
        observations=[measured("opendesign:two", primary=(10.0, 400.0))],
    )
    text = selection.render(decision)

    assert "impl: b (policy)" in text
    assert "eligible  b account=opendesign:two allowance=measured usable_reset=300s" in text
    assert "excluded  a account=opendesign:one allowance=unknown" in text
    assert "below the policy floor" in text


def test_render_of_a_decision_with_no_selection_says_so_and_explains(tmp_path: Path):
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "high"))
    decision = select_it(tmp_path, registry, route_registry, policy(routes=("a",)), environment={})
    text = selection.render(decision)

    assert "impl: no route selected (policy)" in text
    assert "credential is not ready" in text


def test_payload_carries_the_classes_and_never_invents_a_figure(tmp_path: Path):
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(),
        observations=[measured("opendesign:one", primary=(10.0, 500.0))],
    )
    document = selection.payload(decision)

    assert document["schema"] == "agctl-selection/1"
    assert document["selected"] in {"a", "b"}
    classes = {c["route"]: c["allowance_class"] for c in document["candidates"]}
    assert classes == {"a": "measured", "b": "unknown"}
    unknown = next(c for c in document["candidates"] if c["route"] == "b")
    assert unknown["usable_reset_seconds"] is None
    # Round-trips as JSON: nothing in the payload is a set or a dataclass.
    import json

    json.dumps(document)


def test_an_empty_candidate_set_says_the_policy_declared_none(tmp_path: Path):
    # A policy with no routes is refused by `build_policy`; the selector's own "no eligible
    # candidates" wording is what a policy whose every candidate is excluded produces.
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "medium"))
    decision = select_it(tmp_path, registry, route_registry, policy(routes=("a",), min_effort="max"))

    assert decision.selected is None
    assert "no candidate route satisfies the policy" in decision.reason


def test_build_policy_reads_a_well_formed_table(tmp_path: Path):
    built = selection.build_policy(
        {"role": "impl", "routes": ["a", "b"], "min_effort": "high", "hint": "a"},
        path=tmp_path / "agctl.toml",
    )

    assert built == selection.Policy(role="impl", routes=("a", "b"), min_effort="high", hint="a")


@pytest.mark.parametrize(
    "declared, needle",
    [
        ({"routes": ["a"]}, "role"),
        ({"role": "", "routes": ["a"]}, "role"),
        ({"role": "impl"}, "routes"),
        ({"role": "impl", "routes": []}, "routes"),
        ({"role": "impl", "routes": [1]}, "routes"),
        ({"role": "impl", "routes": ["a"], "min_effort": "maximum"}, "min_effort"),
        ({"role": "impl", "routes": ["a"], "min_effort": 3}, "min_effort"),
        ({"role": "impl", "routes": ["a"], "hint": ""}, "hint"),
        ({"role": "impl", "routes": ["a"], "unexpected": 1}, "unexpected"),
    ],
)
def test_build_policy_refuses_a_malformed_table_naming_the_key(tmp_path: Path, declared, needle):
    with pytest.raises(ConfigError) as raised:
        selection.build_policy(declared, path=tmp_path / "agctl.toml")

    assert needle in str(raised.value)
    assert str(tmp_path / "agctl.toml") in str(raised.value)


def test_a_route_whose_harness_dialect_is_unenabled_is_excluded(tmp_path: Path):
    # The capability table is the only place a pair is enabled, and this module must ask it
    # rather than trusting the caller's map. A dialect the map reports that no harness can
    # launch is an exclusion a reader sees, not a candidate nothing can start.
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "high"))
    decision = selection.select(
        route_registry, registry, policy(routes=("a",)),
        {"opendesign": "anthropic"}, environment=READY_ENV, now=100.0,
    )

    assert decision.selected is None
    assert "not enabled" in decision.candidates[0].exclusions[0]


def test_an_observation_with_no_window_is_allowed_not_exhausted(tmp_path: Path):
    # An `unknown` observation carries no window; it must neither exclude nor invent a reset.
    registry = keyed(tmp_path, "opendesign:one")
    route_registry = routes_of(tmp_path, route("a", "opendesign", "one", "m1", "high"))
    observation = Observation(
        account="opendesign:one", source="test", observed_at=1.0,
        primary=None, secondary=None, detail="unreadable",
    )
    decision = select_it(
        tmp_path, registry, route_registry, policy(routes=("a",)), observations=[observation]
    )

    assert decision.selected == "a"
    assert decision.candidates[0].elapsed_reset is None


def test_a_window_without_a_reset_time_does_not_invent_one(tmp_path: Path):
    # A measured window the provider reported WITHOUT a reset: it is usable, but it has no
    # reset rank, so it sorts after a window that states one rather than guessing a value.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    observations = [
        measured("opendesign:one", primary=(10.0, None)),
        measured("opendesign:two", primary=(10.0, 200.0)),
    ]
    decision = select_it(tmp_path, registry, route_registry, policy(), observations=observations)

    assert decision.selected == "b"
    assert {c.route.id: c.elapsed_reset for c in decision.candidates} == {"a": None, "b": 100.0}


def test_the_soonest_is_taken_across_both_windows_not_the_first(tmp_path: Path):
    # primary resets SOONER than secondary: the `elapsed < soonest` FALSE branch must run, so
    # the selector keeps the primary's nearer reset and does not replace it with the later one.
    registry = keyed(tmp_path, "opendesign:one", "opendesign:two")
    route_registry = routes_of(
        tmp_path,
        route("a", "opendesign", "one", "m1", "high"),
        route("b", "opendesign", "two", "m2", "high"),
    )
    observations = [
        measured("opendesign:one", primary=(10.0, 150.0), secondary=(10.0, 200.0)),
        measured("opendesign:two", primary=(10.0, 300.0)),
    ]
    decision = select_it(tmp_path, registry, route_registry, policy(), observations=observations)

    assert decision.selected == "a"
    assert decision.candidates[0].elapsed_reset == 50.0
