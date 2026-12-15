"""`agctl status providers`: the live availability view (AGC-6, DESIGN §5.3).

The view's whole job is to keep two facts apart that a careless implementation would merge:
the route's CONFIGURED effort (its own stated choice) and the effort set the HARNESS reports
LIVE. Every case below fails if those collapse into one field, or if an `unknown` loses its
reason. The probe is always injected -- a witness here never spawns a real `pi`.
"""

from __future__ import annotations

import io
import json
import pathlib
import shutil

import pytest
from cli_extended import CliIdentity

from agctl import cli as ag_cli
from agctl import pi_rpc

PROVIDERS = """schema_version = 2

[[provider]]
id = "openai-codex"
kind = "subscription"
api_dialect = "openai-codex"
default_effort = "xhigh"

[[provider.account]]
id = "github2"
auth_home = "AGENT_DIR"

[[provider]]
id = "opendesign"
kind = "api-key"
api_dialect = "openai-compatible"

[[provider.account]]
id = "volker"
key_var = "OPENDESIGN_API_KEY_VOLKER"
"""

ROUTES = """schema_version = 2

[[route]]
id = "impl"
provider = "openai-codex"
account = "github2"
model = "gpt-6-luna"
effort = "xhigh"
harnesses = ["pi"]

[[route]]
id = "od"
provider = "opendesign"
account = "volker"
model = "deepseek-v4.1-flash-eco"
effort = "high"
harnesses = ["pi"]
"""


@pytest.fixture()
def registries(tmp_path):
    agent = tmp_path / "agent"
    agent.mkdir()
    (tmp_path / "providers.toml").write_text(
        PROVIDERS.replace("AGENT_DIR", str(agent)), encoding="utf-8"
    )
    (tmp_path / "routes.toml").write_text(ROUTES, encoding="utf-8")
    return tmp_path


def _known(provider, model, *, agent_dir, env, run=None):
    return pi_rpc.EffortIntrospection(
        provider=provider,
        model=model,
        state=pi_rpc.KNOWN,
        levels=("off", "medium", "high", "xhigh"),
        detail=None,
        agent_dir=agent_dir,
    )


def test_the_view_reports_the_live_set_beside_the_configured_choice(registries, monkeypatch):
    monkeypatch.setattr(pi_rpc, "introspect", lambda *a, **k: _known(
        a[0], a[1], agent_dir=k["agent_dir"], env=None
    ))
    payload = ag_cli.status_providers_payload(registries / "routes.toml", {})
    assert payload["schema"] == "agctl-status-providers/1"
    first = payload["routes"][0]
    # The two fields are SEPARATE facts, and the configured one says who stated it.
    assert first["configured_effort"] == {"value": "xhigh", "stated_by": "route"}
    assert first["supported_efforts"]["levels"] == ["off", "medium", "high", "xhigh"]
    assert first["supported_efforts"]["state"] == pi_rpc.KNOWN
    assert first["effort_mismatch"] is False


def test_a_key_var_account_has_no_agent_dir_so_its_efforts_are_unknown_with_a_reason(registries):
    # `od` is a key_var account: it has no auth_home, so there is no directory to point pi
    # at and nothing this adapter could honestly ask. The reason names the ACCOUNT, so an
    # operator knows which field to fix.
    payload = ag_cli.status_providers_payload(registries / "routes.toml", {})
    od = [row for row in payload["routes"] if row["route"] == "od"][0]
    assert od["supported_efforts"]["state"] == "unknown"
    assert od["supported_efforts"]["levels"] is None
    assert "volker" in od["supported_efforts"]["detail"]
    assert "auth_home" in od["supported_efforts"]["detail"]


def test_a_route_whose_effort_the_harness_did_not_report_is_a_visible_mismatch(registries, monkeypatch):
    # The launch path takes its OWN fresh introspection and refuses with the set the harness
    # gave it, so the view must be able to show that the refusal is coming -- as a fact, not
    # a silently clamped value.
    monkeypatch.setattr(pi_rpc, "introspect", lambda *a, **k: pi_rpc.EffortIntrospection(
        provider=a[0], model=a[1], state=pi_rpc.KNOWN,
        levels=("off", "medium"), detail=None, agent_dir=k["agent_dir"],
    ))
    payload = ag_cli.status_providers_payload(registries / "routes.toml", {})
    impl = [row for row in payload["routes"] if row["route"] == "impl"][0]
    assert impl["effort_mismatch"] is True
    rendered = ag_cli.render_status_providers(payload)
    assert "MISMATCH: the route states 'xhigh'" in rendered


def test_the_human_view_states_a_reason_for_every_unknown(registries):
    payload = ag_cli.status_providers_payload(registries / "routes.toml", {})
    rendered = ag_cli.render_status_providers(payload)
    # An unknown row's reason is the whole value of it, so it is never omitted.
    assert "efforts unknown (unknown):" in rendered
    assert "volker" in rendered


def test_a_route_naming_an_undeclared_provider_is_REFUSED_by_the_loader(registries, monkeypatch, tmp_path):
    # A route naming a provider the registry does not declare cannot be resolved; the launch
    # loader refuses it outright, so the availability view must not pretend to have a model.
    routes = (registries / "routes.toml").read_text(encoding="utf-8")
    routes += """
[[route]]
id = "ghost"
provider = "absent"
account = "nobody"
model = "m"
effort = "low"
harnesses = ["pi"]
"""
    (registries / "routes.toml").write_text(routes, encoding="utf-8")
    status, payload = _run(["status", "providers", "--registry", str(registries / "routes.toml")])
    # The ROUTE loader is the authority here and refuses an unregistered provider by name.
    assert status == 2
    assert "absent" in payload


def _run(argv: list[str]):
    stdout, stderr = io.StringIO(), io.StringIO()
    app = ag_cli.build_cli(CliIdentity("AGCTL", "1.0", "agent control", "agctl"))
    status = app.run(argv=argv, stdout=stdout, stderr=stderr)
    return status, stdout.getvalue() + stderr.getvalue()


def test_the_verb_renders_human_rows_and_json(registries, monkeypatch):
    monkeypatch.setattr(pi_rpc, "introspect", lambda *a, **k: _known(
        a[0], a[1], agent_dir=k["agent_dir"], env=None
    ))
    status, text = _run(["status", "providers", "--registry", str(registries / "routes.toml")])
    assert status == 0
    assert "impl  openai-codex/gpt-6-luna  effort=xhigh  efforts off, medium, high, xhigh" in text

    status, text = _run(
        ["status", "providers", "--json", "--registry", str(registries / "routes.toml")]
    )
    assert status == 0
    document = json.loads(text.strip().splitlines()[-1])
    assert document["schema"] == "agctl-status-providers/1"
    assert document["routes"][0]["route"] == "impl"


def test_an_absent_default_registry_is_a_loud_refusal(tmp_path, monkeypatch):
    # $CONTROLLER_HOME with no routes.toml: the verb must say so, not print an empty table
    # that reads like "there are no routes".
    monkeypatch.setenv("CONTROLLER_HOME", str(tmp_path))
    status, text = _run(["status", "providers"])
    assert status != 0
    assert "does not exist" in text


def test_the_shipped_samples_are_what_the_verb_reads(tmp_path, monkeypatch):
    # The samples ship beside the module and the consumer guide points at them; a sample the
    # verb cannot read is a broken first-run.
    for name in ("providers.sample.toml", "routes.sample.toml"):
        source = pathlib.Path(ag_cli.__file__).parent / name
        shutil.copy(source, tmp_path / name.replace(".sample", ""))
    monkeypatch.setattr(pi_rpc, "introspect", lambda *a, **k: _known(
        a[0], a[1], agent_dir=k["agent_dir"], env=None
    ))
    payload = ag_cli.status_providers_payload(tmp_path / "routes.toml", {})
    assert [row["route"] for row in payload["routes"]] == [
        "impl-github2-luna", "review-sol", "od-eco",
    ]
