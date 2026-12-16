"""Offline render, ingress, image-pin, and hostname contract tests."""
from __future__ import annotations

import copy
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from hooks.validate_public_host import validate_config  # noqa: E402

DEFAULTS = PROJECT / "ciu.defaults.toml.j2"
COMPOSE = PROJECT / "ciu.compose.yml.j2"
GLOBAL = PROJECT / "ciu.global.defaults.toml.j2"


def _render(path: Path, context: dict[str, Any]) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    return env.from_string(path.read_text(encoding="utf-8")).render(**context)


def _config(public_fqdn: str = "example.test") -> dict[str, Any]:
    return tomllib.loads(_render(DEFAULTS, {"env": {"PUBLIC_FQDN": public_fqdn}}))


def _compose() -> dict[str, Any]:
    config = _config()["wp_aio"]
    config["container_prefix"] = "wp-aio-test"
    return yaml.safe_load(_render(COMPOSE, {"wp_aio": config}))


def _assert_contract(compose: dict[str, Any]) -> None:
    services = compose["services"]
    assert "ports" not in services["db"], "db must not declare ports"
    edge_services = [n for n, s in services.items() if "ingress_public" in set(s.get("networks", []))]
    assert edge_services == ["wordpress"], "only wordpress may join ingress_public"
    labels = services["wordpress"].get("labels", {})
    assert "Host(" in labels.get("traefik.http.routers.wp-aio-web.rule", "")
    for key, value in labels.items():
        pair = f"{key}={value}".lower()
        assert "tls=" not in pair, "TLS is configured by the edge entrypoint"
        assert "certresolver=" not in pair, "certresolver label is forbidden"
    for name, service in services.items():
        assert re.search(r"@sha256:[0-9a-f]{64}$", service.get("image", "")), name
        for entry in service.get("ports", []):
            if isinstance(entry, dict):
                published = str(entry.get("published", ""))
            else:
                parts = str(entry).partition("/")[0].rsplit(":", 2)
                published = parts[-2] if len(parts) > 1 else ""
            assert published not in {"80", "443"}, f"{name} publishes an edge port"


def test_rendered_compose_contract() -> None:
    _assert_contract(_compose())


def test_contract_oracle_rejects_each_forbidden_mutation() -> None:
    baseline = _compose()
    baseline["services"]["db"].pop("ports", None)
    cases = (
        ("db must not declare ports", lambda c: c["services"]["db"].update(ports=[])),
        ("only wordpress may join ingress_public", lambda c: c["services"]["db"]["networks"].append("ingress_public")),
        ("certresolver label is forbidden", lambda c: c["services"]["wordpress"]["labels"].update({"traefik.http.routers.wp-aio-web.certresolver": "le"})),
    )
    for message, mutate in cases:
        candidate = copy.deepcopy(baseline)
        mutate(candidate)
        with pytest.raises(AssertionError, match=re.escape(message)):
            _assert_contract(candidate)


def test_defaults_render_a_configurable_host_and_pin_all_images() -> None:
    config = _config()["wp_aio"]
    assert config["public_host"] == "wp-aio.example.test"
    pins = (
        (config["db"]["image"], "3b4dfcc32247eb07adbebec0793afae2a8eafa6860ec523ee56af4d3dec42f7f"),
        (config["wordpress"]["image"], "5d2c212561c4b5442ebc4d98933a9cbadcf3dee8888ed3fd9ed44667c27cc905"),
        (config["cli"]["image"], "06b0e31efc424ad870f9c536eb9cf9f10073d854ef8fa7f33d3702d340218df8"),
    )
    for image, digest in pins:
        assert image.endswith(f"@sha256:{digest}")


def test_blank_public_fqdn_is_rejected() -> None:
    assert validate_config(_config(public_fqdn=""), None)


def test_public_host_must_be_a_bare_hostname() -> None:
    config = _config()
    config["wp_aio"]["public_host"] = "https://wp-aio.example.test/path"
    assert validate_config(config, None)


def test_root_marker_is_an_independent_no_certificate_root() -> None:
    config = tomllib.loads(GLOBAL.read_text(encoding="utf-8"))
    assert config["ciu"] == {
        "standalone_root": True, "require_certs": False,
        "require_fqdn": False, "auto_connect_network": False,
    }
    assert config["governance"]["enabled"] is True
    service = config["deploy"]["phases"]["phase_1"]["services"][0]
    assert service == {"path": ".", "name": "wp-aio", "enabled": True}


def test_generated_ciu_artifacts_remain_ignored() -> None:
    paths = (".ciu/state.json", "ciu.toml", "ciu.env", "ciu.compose.yml",
             "ciu.global.toml", "ciu.instance.generated.toml", "ciu.worktree-instance.json")
    for path in paths:
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=PROJECT)
        assert result.returncode == 0, f"generated artifact is not ignored: {path}"


def test_cross_document_links_resolve() -> None:
    docs = (PROJECT / "README.md", PROJECT / "docs/DESIGN-GUIDE.md", PROJECT / "docs/CONSUMERS.md")
    for source in docs:
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", source.read_text(encoding="utf-8")):
            if "://" in target:
                continue
            relative, _, anchor = target.partition("#")
            destination = (source.parent / relative).resolve()
            assert destination.is_file(), f"missing {target}"
            if anchor:
                slugs = {re.sub(r"[^a-z0-9 -]", "", line.lstrip("#").strip().lower()).replace(" ", "-")
                         for line in destination.read_text(encoding="utf-8").splitlines() if line.startswith("#")}
                assert anchor in slugs, f"missing anchor {target}"
