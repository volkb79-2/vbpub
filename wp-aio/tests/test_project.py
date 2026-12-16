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
    environment = jinja2.Environment(
        undefined=jinja2.StrictUndefined, keep_trailing_newline=True
    )
    return environment.from_string(path.read_text(encoding="utf-8")).render(**context)


def _config(public_fqdn: str = "example.test") -> dict[str, Any]:
    text = _render(DEFAULTS, {"env": {"PUBLIC_FQDN": public_fqdn}})
    return tomllib.loads(text)


def _compose() -> dict[str, Any]:
    config = _config()["wp_aio"]
    config["container_prefix"] = "wp-aio-test"
    text = _render(COMPOSE, {"wp_aio": config})
    parsed = yaml.safe_load(text)
    assert isinstance(parsed, dict)
    return parsed


def _networks(service: dict[str, Any]) -> set[str]:
    raw = service.get("networks", [])
    return set(raw) if isinstance(raw, dict) else set(raw)


def _labels(service: dict[str, Any]) -> dict[str, str]:
    raw = service.get("labels", {})
    if isinstance(raw, dict):
        return {str(key): str(value) for key, value in raw.items()}
    result: dict[str, str] = {}
    for item in raw:
        key, separator, value = str(item).partition("=")
        if separator:
            result[key] = value
    return result


def _published_port(entry: Any) -> str | None:
    if isinstance(entry, dict):
        value = entry.get("published")
        return None if value in (None, "") else str(value)
    spec = str(entry).partition("/")[0]
    parts = spec.rsplit(":", 2)
    return parts[-2] if len(parts) > 1 else None


def _assert_compose_contract(compose: dict[str, Any]) -> None:
    services = compose["services"]
    assert "ports" not in services["db"], "db must not declare ports"
    public_services = [
        name for name, service in services.items()
        if "ingress_public" in _networks(service)
    ]
    assert public_services == ["wordpress"], (
        "only wordpress may join ingress_public"
    )

    labels = _labels(services["wordpress"])
    rule = labels.get("traefik.http.routers.wp-aio-web.rule", "")
    assert "Host(" in rule, "wp-aio-web must route by Host()"
    for key, value in labels.items():
        serialized = f"{key}={value}".lower()
        assert "tls=" not in serialized, "TLS is configured by the edge entrypoint"
        assert "certresolver=" not in serialized, "TLS is configured by the edge entrypoint"

    for name, service in services.items():
        image = service.get("image", "")
        assert re.search(r"@sha256:[0-9a-f]{64}$", image), f"{name} image is not digest-pinned"
        for entry in service.get("ports", []):
            assert _published_port(entry) not in {"80", "443"}, (
                f"{name} must not publish the edge's HTTP ports"
            )


def test_rendered_compose_contract() -> None:
    _assert_compose_contract(_compose())


def test_contract_oracle_rejects_each_forbidden_mutation() -> None:
    baseline = _compose()
    # Start mutation checks from a valid object so each mutant exercises only
    # its own forbidden property; the separate render test checks the template.
    baseline["services"]["db"].pop("ports", None)
    mutants = []

    db_ports = copy.deepcopy(baseline)
    db_ports["services"]["db"]["ports"] = []
    mutants.append((db_ports, "db must not declare ports"))

    second_ingress = copy.deepcopy(baseline)
    second_ingress["services"]["db"]["networks"].append("ingress_public")
    mutants.append((second_ingress, "only wordpress may join ingress_public"))

    resolver_label = copy.deepcopy(baseline)
    resolver_label["services"]["wordpress"]["labels"][
        "traefik.http.routers.wp-aio-web.certresolver"
    ] = "letsencrypt"
    mutants.append((resolver_label, "TLS is configured by the edge entrypoint"))

    for mutated, expected in mutants:
        with pytest.raises(AssertionError, match=re.escape(expected)):
            _assert_compose_contract(mutated)


def test_defaults_render_a_configurable_host_and_pin_all_images() -> None:
    config = _config()["wp_aio"]
    assert config["public_host"] == "wp-aio.example.test"
    assert config["db"]["image"].endswith(
        "@sha256:3b4dfcc32247eb07adbebec0793afae2a8eafa6860ec523ee56af4d3dec42f7f"
    )
    assert config["wordpress"]["image"].endswith(
        "@sha256:5d2c212561c4b5442ebc4d98933a9cbadcf3dee8888ed3fd9ed44667c27cc905"
    )
    assert config["cli"]["image"].endswith(
        "@sha256:06b0e31efc424ad870f9c536eb9cf9f10073d854ef8fa7f33d3702d340218df8"
    )


def test_blank_public_fqdn_is_rejected() -> None:
    config = _config(public_fqdn="")
    problems = validate_config(config, None)
    assert any("bare DNS hostname" in problem for problem in problems)


def test_public_host_must_be_a_bare_hostname() -> None:
    config = _config()
    config["wp_aio"]["public_host"] = "https://wp-aio.example.test/path"
    problems = validate_config(config, None)
    assert any("bare DNS hostname" in problem for problem in problems)


def test_root_marker_is_an_independent_no_certificate_root() -> None:
    config = tomllib.loads(GLOBAL.read_text(encoding="utf-8"))
    assert config["ciu"]["standalone_root"] is True
    assert config["ciu"]["require_certs"] is False
    assert config["ciu"]["require_fqdn"] is False
    assert config["ciu"]["auto_connect_network"] is False
    assert config["governance"]["enabled"] is True
    service = config["deploy"]["phases"]["phase_1"]["services"][0]
    assert service == {"path": ".", "name": "wp-aio", "enabled": True}


def test_generated_ciu_artifacts_remain_ignored() -> None:
    artifacts = (
        ".ciu/state.json",
        "ciu.toml",
        "ciu.env",
        "ciu.compose.yml",
        "ciu.global.toml",
        "ciu.instance.generated.toml",
        "ciu.worktree-instance.json",
    )
    for artifact in artifacts:
        result = subprocess.run(
            ["git", "check-ignore", "-q", artifact],
            cwd=PROJECT,
            check=False,
        )
        assert result.returncode == 0, f"generated artifact is not ignored: {artifact}"


def test_cross_document_links_resolve() -> None:
    documents = (
        PROJECT / "README.md",
        PROJECT / "docs" / "DESIGN-GUIDE.md",
        PROJECT / "docs" / "CONSUMERS.md",
    )
    link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for source in documents:
        text = source.read_text(encoding="utf-8")
        for target in link_pattern.findall(text):
            if "://" in target:
                continue
            relative, separator, anchor = target.partition("#")
            destination = (source.parent / relative).resolve()
            assert destination.is_file(), f"{source.name}: missing {target}"
            if separator:
                headings = [
                    re.sub(r"[^a-z0-9 -]", "", line.lstrip("#").strip().lower())
                    .replace(" ", "-")
                    for line in destination.read_text(encoding="utf-8").splitlines()
                    if line.startswith("#")
                ]
                assert anchor in headings, f"{source.name}: missing anchor {target}"
