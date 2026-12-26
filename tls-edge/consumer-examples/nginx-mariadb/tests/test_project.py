"""Offline render, ingress, image-pin, and hostname contract tests.

Runs with plain pytest (no Docker, no network): every assertion reads the
tracked templates and the cmru versions record.
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

import jinja2
import yaml

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from hooks.validate_public_host import run, validate_config  # noqa: E402

DEFAULTS = PROJECT / "ciu.defaults.toml.j2"
COMPOSE = PROJECT / "ciu.compose.yml.j2"
GLOBAL = PROJECT / "ciu.global.defaults.toml.j2"
INIT_OVERLAY = PROJECT / "ciu.compose.init.yml.j2"
CONFIGURE_OVERLAY = PROJECT / "ciu.compose.configure.yml.j2"
BOOTSTRAP_ENV = PROJECT / "bootstrap.env"
HOOKS = tuple(path for path in sorted((PROJECT / "hooks").iterdir()) if path.is_file())
TEMPLATES = tuple(path for path in sorted((PROJECT / "templates").iterdir()) if path.is_file())
PHP_DOCKERFILE = PROJECT / "php" / "Dockerfile"
VERSIONS_RECORD = PROJECT / "versions" / "oci-images.json"
TRACKED_TEMPLATES = (
    COMPOSE, DEFAULTS, GLOBAL, INIT_OVERLAY, CONFIGURE_OVERLAY, BOOTSTRAP_ENV, PHP_DOCKERFILE,
) + HOOKS + TEMPLATES

_ASSIGNMENT = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z0-9_.][A-Za-z0-9_.-]*)[ \t]*[:=][ \t]*(?P<value>.+)$"
)
_DYNAMIC_VALUE = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*|\$\([^)]*\)|{{.*?}}")
# A bare two-label hostname literal in a tracked file would be a committed site
# identity. The shipped fallback host is derived from PUBLIC_FQDN, never literal.
_DOMAIN_LITERAL = re.compile(
    r"(?<![A-Za-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:de|com|net|org|io|test|example)\b"
)
_ALLOWED_DOMAIN_SUFFIXES = (".example", ".test")
# Image-registry host names, not site identities: `docker.io/library/nginx` is
# an image reference the versions record names, never a domain this stack serves.
_REGISTRY_HOSTS = frozenset({"docker.io"})


def _is_credential_name(name: str) -> bool:
    # A `*_FILE` variable names the path of a credential, not the credential.
    if name.upper().endswith("_FILE"):
        return False
    return bool(re.search(r"(?:PASS|PASSWD|PASSWORD)", name.upper()))


def _literal_secret_lines(text: str) -> list[int]:
    findings: list[int] = []
    for match in _ASSIGNMENT.finditer(text):
        name = match.group("name")
        value = match.group("value").strip()
        if value.startswith(("{", "[")):
            continue
        if _DYNAMIC_VALUE.search(value):
            continue
        if _is_credential_name(name):
            findings.append(text.count("\n", 0, match.start()) + 1)
    return findings


def test_no_literal_credentials_in_tracked_files():
    findings: list[str] = []
    for path in TRACKED_TEMPLATES:
        for line in _literal_secret_lines(path.read_text(encoding="utf-8")):
            findings.append(f"{path.name}:{line}")
    assert findings == [], "literal credential in tracked files: " + ", ".join(findings)


def test_no_committed_domain():
    findings: list[str] = []
    # This test file is scanned too: a concrete domain can hide in a test
    # fixture as easily as in a template.
    for path in TRACKED_TEMPLATES + (PROJECT / "README.md", Path(__file__)):
        if not path.is_file():
            continue
        for match in _DOMAIN_LITERAL.finditer(path.read_text(encoding="utf-8")):
            token = match.group(0).rstrip(".")
            if token.lower().endswith(_ALLOWED_DOMAIN_SUFFIXES):
                continue
            if token.lower() in _REGISTRY_HOSTS:
                continue
            findings.append(f"{path.name}:{token}")
    assert findings == [], "a concrete domain is committed: " + ", ".join(findings)


_RENDER_ENV = lambda: jinja2.Environment(  # noqa: E731
    undefined=jinja2.StrictUndefined, keep_trailing_newline=True
)


def _render(path: Path, context: dict[str, Any]) -> str:
    return _RENDER_ENV().from_string(path.read_text(encoding="utf-8")).render(**context)


def _config(public_fqdn: str = "example.test", public_hosts: str = "") -> dict[str, Any]:
    return tomllib.loads(
        _render(DEFAULTS, {"env": {"PUBLIC_FQDN": public_fqdn, "NGINX_MARIADB_PUBLIC_HOSTS": public_hosts}})
    )


def _compose(
    *,
    public_hosts: str = "",
    mode: str = "normal",
    container_prefix: str = "nginx-mariadb-test",
    uid: str = "1003",
) -> dict[str, Any]:
    config = _config(public_hosts=public_hosts)["nginx_mariadb"]
    config["container_prefix"] = container_prefix
    config["web"]["hostdir"]["html"] = "/physical/nginx-mariadb/vol-web-html"
    context = {
        "nginx_mariadb": config,
        "auto_generated": {"uid": uid, "gid": "994", "docker_gid": "994"},
        "ciu": {"mode": {"name": mode, "repeat": "allow"}},
        "env": {},
    }
    return yaml.safe_load(_render(COMPOSE, context))


def _host_rule(labels: dict[str, str]) -> str:
    rules = [v for k, v in labels.items() if k.endswith("-web.rule")]
    assert len(rules) == 1, rules
    return rules[0]


def test_normal_publishes_only_web_with_or_joined_single_param_hosts():
    compose = _compose(public_hosts="alpha.example org.example", mode="normal")
    services = compose["services"]
    for name in ("db", "web", "php"):
        assert "ports" not in services[name], f"{name} must not declare host ports"
    edge_services = sorted(
        n for n, s in services.items() if "ingress_public" in set(s.get("networks", []))
    )
    assert edge_services == ["web"], "only web may join ingress_public"
    assert "ingress_public" not in services["php"]["networks"]

    labels = services["web"].get("labels", {})
    assert labels["traefik.enable"] == "true"
    assert labels["traefik.docker.network"] == "ingress_public"
    rule = _host_rule(labels)
    assert rule == "Host(`alpha.example`) || Host(`org.example`)", rule
    assert any(k.endswith("-web.entrypoints") and v == "websecure" for k, v in labels.items())
    assert any(
        k.endswith("-web.loadbalancer.server.port") and v == str(_config()["nginx_mariadb"]["web"]["port"])
        for k, v in labels.items()
    )
    # A router-level tls/certresolver label REPLACES the entrypoint default and
    # drops the resolvers; it must never appear.
    assert not any(".tls" in k or "certresolver" in v.lower() for k, v in labels.items())


def test_router_and_service_names_are_per_instance():
    first = _compose(container_prefix="nginx-mariadb-aaa")["services"]["web"]["labels"]
    second = _compose(container_prefix="nginx-mariadb-bbb")["services"]["web"]["labels"]
    assert "traefik.http.routers.nginx-mariadb-aaa-web.rule" in first
    assert "traefik.http.routers.nginx-mariadb-bbb-web.rule" in second

    def instance_names(labels: dict[str, str]) -> set[str]:
        names = set()
        for key in labels:
            for marker in (".routers.", ".services."):
                if marker in key:
                    names.add(key.split(marker, 1)[1].split(".", 1)[0])
        return names

    assert instance_names(first) == {"nginx-mariadb-aaa-web"}
    assert instance_names(second) == {"nginx-mariadb-bbb-web"}
    assert not instance_names(first) & instance_names(second)


def test_fallback_host_used_without_configured_set():
    labels = _compose(public_hosts="")["services"]["web"]["labels"]
    assert _host_rule(labels) == "Host(`nginx-mariadb.example.test`)"


def test_init_and_configure_publish_nothing():
    for mode in ("init", "configure"):
        compose = _compose(public_hosts="alpha.example", mode=mode)
        labels = compose["services"]["web"].get("labels", {})
        assert labels == {}, f"mode {mode} must carry no traefik label"
        edge_services = [
            n for n, s in compose["services"].items() if "ingress_public" in set(s.get("networks", []))
        ]
        assert edge_services == [], f"mode {mode} must not join ingress_public"


def test_db_is_private_and_uses_secret_files():
    db = _compose()["services"]["db"]
    assert db["networks"] == ["private"]
    for key in ("MARIADB_PASSWORD_FILE", "MARIADB_ROOT_PASSWORD_FILE"):
        assert db["environment"][key].startswith("/run/secrets/"), db["environment"]
    assert "MARIADB_PASSWORD" not in db["environment"]
    assert set(db["secrets"]) == {"db_password", "db_root_password"}
    assert "db_data:/var/lib/mysql" in db["volumes"]
    networks = _compose()["networks"]
    assert networks["private"]["internal"] is True
    assert networks["ingress_public"]["external"] is True


def test_webroot_hostdir_is_the_physical_path_and_read_only():
    compose = _compose()
    for service in ("web", "php"):
        mounts = compose["services"][service]["volumes"]
        assert "/physical/nginx-mariadb/vol-web-html:/var/www/html:ro" in mounts, mounts


def test_php_runs_non_root_read_only_without_capabilities():
    php = _compose()["services"]["php"]
    # The fpm image's own www-data (uid 82) in DOCKER_GID, not CONTAINER_UID.
    assert php["user"] == "www-data:994"
    assert php["read_only"] is True
    assert php["cap_drop"] == ["ALL"]
    assert "cap_add" not in php
    web = _compose()["services"]["web"]
    assert web["read_only"] is True
    assert web["cap_drop"] == ["ALL"]
    assert "cap_add" not in web


def test_root_uid_grants_web_entrypoint_caps_and_php_stays_www_data():
    services = _compose(uid="0")["services"]
    web = services["web"]
    assert web["user"] == "0:994"
    assert web["cap_add"] == ["CHOWN", "SETUID", "SETGID"]
    assert web["cap_drop"] == ["ALL"]
    assert web["read_only"] is True
    php = services["php"]
    assert php["user"] == "www-data:994"
    assert php["cap_drop"] == ["ALL"]
    assert "cap_add" not in php


def test_mode_overlays_never_name_the_built_php_image():
    # CIU-117 scopes project-built images in the base render only; an overlay
    # naming the built image would run the unscoped tag.
    for overlay in (INIT_OVERLAY, CONFIGURE_OVERLAY):
        text = overlay.read_text(encoding="utf-8")
        assert "nginx_mariadb.php.image" not in text, overlay.name
        assert "nginx-mariadb-php" not in text, overlay.name


def test_php_image_installs_pdo_mysql_into_the_official_base():
    # Documented reason the stack builds its own php image: the official image
    # does not bundle pdo_mysql (asserted at runtime, not here). The Dockerfile
    # must install it into the cmru-resolved base.
    text = PHP_DOCKERFILE.read_text(encoding="utf-8")
    assert "docker-php-ext-install" in text and "pdo_mysql" in text


def test_helpers_describe_the_image_and_configfile_they_depend_on():
    # README and defaults named the wrong image role (php CLI) and the wrong
    # mount point (/usr/share/nginx/html) after the build settled on the
    # mariadb-image jobs and a single /var/www/html mount; pin the facts.
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    defaults = DEFAULTS.read_text(encoding="utf-8")
    assert "/usr/share/nginx/html" not in readme
    assert "/usr/share/nginx/html" not in defaults
    assert "run the same php image" not in defaults
    site = (PROJECT / "templates" / "nginx-site.conf.j2").read_text(encoding="utf-8")
    assert "root /var/www/html;" in site
    assert "fastcgi_pass php:9000;" in site


def test_image_pins_match_the_cmru_versions_record():
    record = json.loads(VERSIONS_RECORD.read_text(encoding="utf-8"))
    targets = record["targets"]
    config = _config()["nginx_mariadb"]
    def pinned(target: str) -> str:
        row = targets[target]
        image = row["image"].removeprefix("docker.io/library/")
        return f"{image}:{row['tag']}@{row['digest']}"
    assert config["web"]["image"] == pinned("oci.nginx")
    assert config["db"]["image"] == pinned("oci.mariadb")
    php_row = targets["oci.php-fpm"]
    dockerfile = PHP_DOCKERFILE.read_text(encoding="utf-8")
    assert f"FROM php:{php_row['tag']}@{php_row['digest']}" in dockerfile
    # The build image reference is the mutable local tag; the resolved base is
    # the FROM line above.
    assert config["php"]["image"] == "nginx-mariadb-php:v1"


def test_versions_record_is_not_stale_against_constraints():
    import tomllib as _tomllib
    cmru = _tomllib.loads((PROJECT / "cmru.toml").read_text(encoding="utf-8"))
    record = json.loads(VERSIONS_RECORD.read_text(encoding="utf-8"))
    for target, row in record["targets"].items():
        resolved = cmru["versions"]["targets"][target]["resolved"]["sources"]["oci"]
        assert resolved["digest"] == row["digest"], target
        assert resolved["tag"] == row["tag"], target
        assert resolved["version"] == row["version"], target


def test_public_host_validation_rejects_urls_and_accepts_bare_hosts():
    # Reserved example/test suffixes only: a concrete site domain is never
    # committed to this generic stack.
    ok = _config(public_hosts="alpha.example www.alpha.example")
    assert validate_config(ok, None) == []
    assert run(ok, None) == {}
    bad = _config()
    bad["nginx_mariadb"]["public_host"] = "https://bad.example/"
    assert validate_config(bad, None)
    bad_hosts = _config()
    bad_hosts["nginx_mariadb"]["public_hosts"] = "bad.example:443"
    assert validate_config(bad_hosts, None)
    try:
        run(bad, None)
    except ValueError as exc:
        assert "invalid public host" in str(exc)
    else:
        raise AssertionError("run() must refuse an invalid public_host")


def test_global_defaults_declare_modes_governance_and_standalone_root():
    text = GLOBAL.read_text(encoding="utf-8")
    for needle in (
        'default_mode = "normal"',
        "[deploy.modes.init]",
        "[deploy.modes.configure]",
        "[deploy.modes.normal]",
        "standalone_root = true",
        "require_certs = false",
        "require_fqdn = false",
        "auto_connect_network = false",
    ):
        assert needle in text, needle
    rendered = _render(GLOBAL, {"env": {"CGROUP_PARENT_DEV_BACKGROUND": "dev-background.slice"}})
    assert "$CGROUP_PARENT_DEV_BACKGROUND" in rendered  # substituted at ciu time


def test_bootstrap_env_carries_no_domain():
    text = BOOTSTRAP_ENV.read_text(encoding="utf-8")
    assert not _DOMAIN_LITERAL.search(text)


def test_hostdir_declaration_names_the_html_purpose():
    config = _config()["nginx_mariadb"]
    assert config["web"]["hostdir"] == {"html": ""}
    assert "seed" not in config["web"]["hostdir"]
