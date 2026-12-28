"""Offline render, ingress, image-pin, and hostname contract tests.

Runs with plain pytest (no Docker, no network): every assertion reads the
tracked templates and the cmru versions record.
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import jinja2
import pytest
import yaml

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from hooks import content_csp, import_content  # noqa: E402
from hooks.validate_public_host import run, validate_config  # noqa: E402

DEFAULTS = PROJECT / "ciu.defaults.toml.j2"
COMPOSE = PROJECT / "ciu.compose.yml.j2"
GLOBAL = PROJECT / "ciu.global.defaults.toml.j2"
INIT_OVERLAY = PROJECT / "ciu.compose.init.yml.j2"
CONFIGURE_OVERLAY = PROJECT / "ciu.compose.configure.yml.j2"
BOOTSTRAP_ENV = PROJECT / "bootstrap.env"
HOOKS = tuple(path for path in sorted((PROJECT / "hooks").iterdir()) if path.is_file())
TEMPLATES = tuple(path for path in sorted((PROJECT / "templates").iterdir()) if path.is_file())
STRICT_SITE = PROJECT / "templates" / "nginx-site.conf.j2"
RELAX_SITE = PROJECT / "templates" / "nginx-site.relax.conf.j2"
PHP_DOCKERFILE = PROJECT / "php" / "Dockerfile"
PHP_INI = PROJECT / "php" / "zz-site.ini"
VERSIONS_RECORD = PROJECT / "versions" / "oci-images.json"
TRACKED_TEMPLATES = (
    COMPOSE, DEFAULTS, GLOBAL, INIT_OVERLAY, CONFIGURE_OVERLAY, BOOTSTRAP_ENV, PHP_DOCKERFILE,
    PHP_INI,
) + HOOKS + TEMPLATES

_ASSIGNMENT = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z0-9_.][A-Za-z0-9_.-]*)[ \t]*[:=][ \t]*(?P<value>.+)$"
)
_DYNAMIC_VALUE = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*|\$\([^)]*\)|{{.*?}}")
# A bare two-label hostname literal in a tracked file would be a committed site
# identity. The shipped fallback host is derived from PUBLIC_FQDN, never literal.
_DOMAIN_LITERAL = re.compile(
    r"(?<![A-Za-z0-9-])(?:\*\.)?(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
    r"(?:de|com|net|org|io|co|info|biz|eu|at|ch|uk|us|app|dev|cloud|online|shop|test|example)\b",
    re.IGNORECASE,
)
_ALLOWED_DOMAIN_SUFFIXES = (".example", ".test")


def _bare_domain_token(token: str) -> str:
    lowered = token.rstrip(".").lower()
    return lowered[2:] if lowered.startswith("*.") else lowered
# Image-registry host names, not site identities: `docker.io/library/nginx` is
# an image reference the versions record names, never a domain this stack serves.
_REGISTRY_HOSTS = frozenset({"docker.io"})
# The raw-content download host named in docs/INSTALL.md's installer fetch
# command; documentation infrastructure, not a site identity.
_TOOLING_HOSTS = frozenset({"raw.githubusercontent.com"})
# Docs are scanned for committed site domains and old origins too.
DOC_FILES = (PROJECT / "README.md",) + tuple(sorted((PROJECT / "docs").glob("*.md")))
# The external origins an earlier committed CSP named, assembled from fragments
# so no literal third-party origin is committed in the test itself.
_OLD_ORIGIN_PARTS = (
    ("cdn", "jsdelivr", "net"),
    ("cdnjs", "cloudflare", "com"),
    ("widgets", "yolawo", "de"),
    ("maps", "googleapis", "com"),
    ("maps", "google", "com"),
    ("www", "youtube", "com"),
    ("www", "instagram", "com"),
    ("app", "getinsign", "de"),
    ("daten", "verwaltungsportal", "de"),
    ("daten2", "verwaltungsportal", "de"),
    ("fotos", "verwaltungsportal", "de"),
    ("www", "google", "com"),
    ("supabase", "co"),
)
_OLD_ORIGINS = tuple(".".join(parts) for parts in _OLD_ORIGIN_PARTS)
_OLD_ORIGIN_MARKERS = (
    "jsdelivr", "cloudflare", "yolawo", "googleapis", "google", "youtube",
    "instagram", "getinsign", "verwaltungsportal", "supabase",
)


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


def _domain_findings(text: str) -> list[str]:
    found: list[str] = []
    for match in _DOMAIN_LITERAL.finditer(text):
        token = match.group(0).rstrip(".")
        bare = _bare_domain_token(token)
        if bare.endswith(_ALLOWED_DOMAIN_SUFFIXES):
            continue
        if bare in _REGISTRY_HOSTS | _TOOLING_HOSTS:
            continue
        found.append(token)
    return found


def test_no_literal_credentials_in_tracked_files():
    findings: list[str] = []
    for path in TRACKED_TEMPLATES:
        for line in _literal_secret_lines(path.read_text(encoding="utf-8")):
            findings.append(f"{path.name}:{line}")
    assert findings == [], "literal credential in tracked files: " + ", ".join(findings)


def test_no_committed_domain():
    findings: list[str] = []
    # This test file is scanned too: a concrete domain can hide in a test
    # fixture as easily as in a template. Hooks and docs are scanned explicitly
    # as well: a domain/fragment there would leak into the shipped scanner.
    hook_py = tuple(sorted((PROJECT / "hooks").glob("*.py")))
    for path in TRACKED_TEMPLATES + DOC_FILES + hook_py + (Path(__file__),):
        if not path.is_file():
            continue
        for token in _domain_findings(path.read_text(encoding="utf-8")):
            findings.append(f"{path.name}:{token}")
    assert findings == [], "a concrete domain is committed: " + ", ".join(findings)
    for path in hook_py + DOC_FILES:
        text = path.read_text(encoding="utf-8")
        lowered = text.lower()
        for origin in _OLD_ORIGINS:
            assert origin not in text, f"old origin {origin} in {path.name}"
        for marker in _OLD_ORIGIN_MARKERS:
            assert marker not in lowered, f"old-origin fragment {marker} in {path.name}"


def test_domain_oracle_catches_wildcards_case_tlds_and_assembled_old_origins():
    wildcard = ".".join(("*.evil", "example", "com"))
    uppercase = ".".join(("CDN", "EXAMPLE", "COM"))
    tld = ".".join(("api", "foo", "co"))
    assembled = ".".join(("maps", "google", "com"))
    assert _domain_findings(wildcard) == [wildcard]
    assert _domain_findings(uppercase) == [uppercase]
    assert _domain_findings(tld) == [tld]
    assert _domain_findings(f"https://{assembled}/maps") == [assembled]
    assert _domain_findings(assembled) == [assembled]
    assert _domain_findings("*.site.example *.app.test") == []
    assert _domain_findings("docker.io/library/nginx raw.githubusercontent.com/x/y") == []


_RENDER_ENV = lambda: jinja2.Environment(  # noqa: E731
    undefined=jinja2.StrictUndefined, keep_trailing_newline=True
)


def _render(path: Path, context: dict[str, Any]) -> str:
    return _RENDER_ENV().from_string(path.read_text(encoding="utf-8")).render(**context)


def _env(
    public_fqdn: str,
    public_hosts: str,
    *,
    relax: bool,
    canonical: str,
    domains: str,
    csp: str = "",
) -> dict[str, str]:
    env = {"PUBLIC_FQDN": public_fqdn, "NGINX_MARIADB_PUBLIC_HOSTS": public_hosts}
    if relax:
        env["NGINX_MARIADB_RELAX"] = "1"
    if canonical:
        env["NGINX_MARIADB_CANONICAL_HOST"] = canonical
    if domains:
        env["NGINX_MARIADB_DOMAINS"] = domains
    if csp:
        env["NGINX_MARIADB_CSP"] = csp
    return env


def _config(
    public_fqdn: str = "example.test",
    public_hosts: str = "",
    *,
    relax: bool = False,
    canonical: str = "",
    domains: str = "",
) -> dict[str, Any]:
    return tomllib.loads(
        _render(
            DEFAULTS,
            {"env": _env(public_fqdn, public_hosts, relax=relax, canonical=canonical, domains=domains)},
        )
    )


def _compose(
    *,
    public_hosts: str = "",
    mode: str = "normal",
    container_prefix: str = "nginx-mariadb-test",
    uid: str = "1003",
    relax: bool = False,
    canonical: str = "",
    domains: str = "",
) -> dict[str, Any]:
    config = _config(public_hosts=public_hosts, relax=relax, canonical=canonical, domains=domains)["nginx_mariadb"]
    config["container_prefix"] = container_prefix
    config["web"]["hostdir"]["html"] = "/physical/nginx-mariadb/vol-web-html"
    context = {
        "nginx_mariadb": config,
        "auto_generated": {"uid": uid, "gid": "994", "docker_gid": "994"},
        "ciu": {"mode": {"name": mode, "repeat": "allow"}},
        "env": _env("example.test", public_hosts, relax=relax, canonical=canonical, domains=domains),
    }
    return yaml.safe_load(_render(COMPOSE, context))


def _render_site(
    template: Path,
    *,
    canonical: str = "alpha.example",
    hosts: str = "alpha.example www.alpha.example",
    relax: bool = True,
    csp: str = "",
) -> str:
    config = _config(public_hosts=hosts, relax=relax, canonical=canonical, domains=hosts)["nginx_mariadb"]
    env = _env("example.test", hosts, relax=relax, canonical=canonical, domains=hosts, csp=csp)
    return _render(template, {"nginx_mariadb": config, "env": env, "ciu": {"mode": {"name": "normal"}}})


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
    assert config["php"]["image"] == "nginx-mariadb-php:v2"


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


def test_strict_is_the_default_profile():
    compose = _compose(public_hosts="alpha.example www.alpha.example")
    assert compose["services"]["php"]["volumes"] == [
        "/physical/nginx-mariadb/vol-web-html:/var/www/html:ro"
    ]
    assert compose["services"]["php"]["networks"] == ["private"]
    assert "egress" not in compose["networks"]
    assert _config()["nginx_mariadb"]["web"]["configfile"]["site"]["template"] == (
        "templates/nginx-site.conf.j2"
    )


def test_relax_compose_only_opens_php_egress_uploads_and_leaves_hardening():
    strict = _compose(public_hosts="alpha.example www.alpha.example")
    relax = _compose(public_hosts="alpha.example www.alpha.example", relax=True)
    php = relax["services"]["php"]
    assert php["volumes"] == ["/physical/nginx-mariadb/vol-web-html:/var/www/html:rw"]
    assert php["networks"] == ["private", "egress"]
    assert relax["networks"]["egress"] == {"driver": "bridge"}
    assert "internal" not in relax["networks"]["egress"]
    assert relax["networks"]["private"]["internal"] is True
    assert relax["networks"]["ingress_public"] == strict["networks"]["ingress_public"]
    assert relax["services"]["db"]["networks"] == ["private"]
    assert relax["services"]["db"] == strict["services"]["db"]
    web = relax["services"]["web"]
    assert web["networks"] == ["private", "ingress_public"]
    assert web["volumes"] == ["/physical/nginx-mariadb/vol-web-html:/var/www/html:ro"]
    assert web["cap_drop"] == ["ALL"]
    assert web["read_only"] is True
    assert php["user"] == "www-data:994"
    assert php["cap_drop"] == ["ALL"] and "cap_add" not in php
    assert php["read_only"] is True
    for uid in ("1003", "0"):
        strict_u = _compose(public_hosts="alpha.example", uid=uid)
        relax_u = _compose(public_hosts="alpha.example", uid=uid, relax=True)
        for key in ("user", "cap_drop", "cap_add", "read_only", "security_opt", "mem_limit"):
            assert relax_u["services"]["web"].get(key) == strict_u["services"]["web"].get(key), key
            assert relax_u["services"]["php"].get(key) == strict_u["services"]["php"].get(key), key
    # The relax profile is a stack property, not a CIU mode: private modes keep it.
    for mode in ("init", "configure"):
        private = _compose(public_hosts="alpha.example", mode=mode, relax=True)
        assert private["services"]["php"]["networks"] == ["private", "egress"]
        assert private["services"]["web"]["networks"] == ["private"]
        assert "egress" in private["networks"]
    assert _config(relax=True)["nginx_mariadb"]["web"]["configfile"]["site"]["template"] == (
        "templates/nginx-site.relax.conf.j2"
    )


def test_relax_nginx_template_translates_the_htaccess_site():
    text = _render_site(RELAX_SITE)
    # Healthcheck survives on the default server; unmatched hosts redirect.
    assert "listen 8080 default_server;" in text
    assert "location = /healthz" in text
    assert 'return 200 "ok\\n";' in text
    assert "return 301 https://alpha.example$request_uri;" in text
    # Canonical host app block and the non-canonical host redirect block.
    assert "server_name alpha.example;" in text
    assert "server_name www.alpha.example;" in text
    # Default relax CSP is the generic strict-equivalent policy for content-free
    # state: no third-party origins are baked into the template.
    default_csp = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    assert f'add_header Content-Security-Policy "{default_csp}" always;' in text
    for origin in _OLD_ORIGINS:
        assert origin not in text, origin
    for marker in _OLD_ORIGIN_MARKERS:
        assert marker not in text, marker
    derived_csp = (
        "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.example; "
        "connect-src 'self' wss://rt.example; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    text_with_csp = _render_site(RELAX_SITE, csp=derived_csp)
    assert f'add_header Content-Security-Policy "{derived_csp}" always;' in text_with_csp
    for header in (
        'add_header X-Content-Type-Options "nosniff" always;',
        'add_header X-Frame-Options "DENY" always;',
        'add_header Referrer-Policy "no-referrer" always;',
        'add_header X-Permitted-Cross-Domain-Policies "none" always;',
        'add_header Content-Security-Policy "',
    ):
        assert header in text, header
    # .htaccess translation: sitemap, SPA fallback, uploads, cache map, gzip.
    assert "gzip on;" in text
    assert "map $uri $relax_cache_control" in text
    assert "add_header Cache-Control $relax_cache_control always;" in text
    assert "location = /sitemap.xml" in text
    assert "rewrite ^ /sitemap.php last;" in text
    assert "location ^~ /uploads/" in text
    assert "try_files $uri $uri/ /index.html;" in text
    assert '~^/uploads/ "public, max-age=31536000";' in text
    assert r'~(?i)\.(css|png|jpe?g|webp|svg|ico)$ "public, max-age=604800";' in text
    assert "location ~ \\.php$" in text
    assert "fastcgi_pass php:9000;" in text
    assert "fastcgi_hide_header X-Powered-By;" in text
    assert "try_files $uri =404;" in text
    assert "location ~ /\\.(?!well-known)" in text


def test_relax_template_contains_no_concrete_site_domain():
    text = RELAX_SITE.read_text(encoding="utf-8")
    tokens = {
        match.group(0).rstrip(".")
        for match in _DOMAIN_LITERAL.finditer(text)
        if not _bare_domain_token(match.group(0)).endswith(_ALLOWED_DOMAIN_SUFFIXES)
        and _bare_domain_token(match.group(0)) not in _REGISTRY_HOSTS | _TOOLING_HOSTS
    }
    assert tokens == set(), sorted(tokens)


def test_strict_template_keeps_its_fixed_csp():
    strict_csp = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    )
    text = _render_site(STRICT_SITE, relax=False)
    assert f'add_header Content-Security-Policy "{strict_csp}" always;' in text
    derived = (
        "default-src 'self'; script-src 'self' https://cdn.example; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    with_csp = _render_site(STRICT_SITE, relax=False, csp=derived)
    assert f'add_header Content-Security-Policy "{strict_csp}" always;' in with_csp
    assert derived not in with_csp


def test_php_image_adds_gd_exif_intl_and_site_ini():
    text = PHP_DOCKERFILE.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert "docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp" in text
    install = [line for line in lines if "docker-php-ext-install" in line]
    assert len(install) == 1, install
    for ext in ("pdo_mysql", "mysqli", "gd", "exif", "intl"):
        assert ext in install[0].split(), install[0]
    # Runtime libraries are installed separately from the build-only -dev deps.
    runtime = [line for line in lines if "apk add --no-cache" in line and "--virtual" not in line]
    assert len(runtime) == 1, runtime
    for lib in ("libpng", "libjpeg-turbo", "freetype", "libwebp", "icu-libs"):
        assert lib in runtime[0].split(), (lib, runtime[0])
    build = [line for line in lines if "--virtual .build-deps" in line]
    assert len(build) == 1 and "apk del .build-deps" in text, build
    assert "COPY php/zz-site.ini /usr/local/etc/php/conf.d/zz-site.ini" in text


def test_php_ini_disables_display_errors_and_logs_to_stderr():
    text = PHP_INI.read_text(encoding="utf-8")
    for line in (
        "display_errors = Off",
        "error_reporting = E_ALL & ~E_DEPRECATED",
        "log_errors = On",
        "error_log = /proc/self/fd/2",
    ):
        assert line in text, line


def test_bootstrap_records_and_honours_the_relax_profile():
    text = (PROJECT / "bootstrap.sh").read_text(encoding="utf-8")
    for needle in ("configure-relax", "relax.env", "NGINX_MARIADB_RELAX", "--off"):
        assert needle in text, needle
    # cmd_up must export the domain set (including the canonical host) for the
    # relax template's canonical redirect, not only PUBLIC_HOSTS.
    up_body = text.split("cmd_up() {", 1)[1].split("\ncmd_status() {", 1)[0]
    for needle in (
        "export NGINX_MARIADB_PUBLIC_HOSTS",
        "export NGINX_MARIADB_CANONICAL_HOST",
        "export NGINX_MARIADB_DOMAINS",
        "export_profile_env",
    ):
        assert needle in up_body, needle
    relax_body = text.split("cmd_configure_relax() {", 1)[1].split("\ncmd_up() {", 1)[0]
    assert "run_mode configure" not in relax_body, "configure-relax must not run the seed job"
    assert "relax.env" in relax_body
    assert "ensure_php_image" in relax_body
    usage = text.split("usage_configure_relax() {", 1)[1].split("\nusage_up() {", 1)[0]
    for needle in ("strict", "opt-in", "OPT-IN", "docs/SECURITY.md", "--off", "FIRST"):
        assert needle in usage, needle


# ---------------------------------------------------------------------------
# Derived CSP scanner (hooks/content_csp.py)
# ---------------------------------------------------------------------------

def _csp_segments(policy: str) -> list[str]:
    return [part.strip() for part in policy.split(";") if part.strip()]


def _csp_directives(policy: str) -> dict[str, list[str]]:
    directives: dict[str, list[str]] = {}
    for segment in _csp_segments(policy):
        bits = segment.split()
        directives[bits[0]] = bits[1:]
    return directives


def test_content_csp_scanner_derives_origins_in_fixed_order(tmp_path):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><head>
<link rel="stylesheet" href="https://assets.example/site.css">
<link rel="preload" as="font" href="https://fonts.example/a.woff2">
<style>.hero { background: url("https://images.example/hero.png"); }</style>
<script src="https://cdn.example/app.js"></script>
</head><body onload="init()">
<div style="background: url('https://bg.example/tile.png')"></div>
<img src="https://images.example/photo.jpg">
<iframe src="https://frame.example/embed"></iframe>
<script>fetch("https://api.example/data")</script>
</body></html>
""",
        encoding="utf-8",
    )
    (root / "app.js").write_text(
        'const ws = new WebSocket("wss://rt.example/sock");\n', encoding="utf-8"
    )
    (root / "extra.css").write_text(
        '@import url("https://styles.example/reset.css");\n'
        '@font-face { src: url("https://fonts.example/f.woff2"); }\n',
        encoding="utf-8",
    )
    findings = content_csp.scan(root, own_hosts=["alpha.example"])
    policy = content_csp.policy_from(findings)
    assert policy.startswith("default-src 'self';")
    assert policy.endswith(content_csp.FIXED_TAIL)
    order = ["script-src", "style-src", "img-src", "font-src", "frame-src", "connect-src"]
    positions = [policy.index(f"{name} ") for name in order]
    assert positions == sorted(positions)
    assert "script-src 'self' 'unsafe-inline' https://cdn.example" in policy
    assert "https://assets.example" in policy and "https://styles.example" in policy
    assert "style-src 'self' 'unsafe-inline'" in policy
    assert "img-src 'self' https://bg.example" in policy
    assert "https://images.example" in policy
    assert "font-src 'self' https://fonts.example" in policy
    assert "frame-src 'self' https://frame.example" in policy
    assert "connect-src 'self' https://api.example wss://rt.example" in policy
    assert "'unsafe-inline'" in findings["directives"]["script-src"]
    assert "'unsafe-inline'" in findings["directives"]["style-src"]


def test_content_csp_omits_unsafe_inline_without_inline_script(tmp_path):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(
        '<script src="https://cdn.example/app.js"></script>\n'
        '<style>.x { color: red; }</style>\n',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert segments["script-src"] == "script-src 'self' https://cdn.example"
    assert "'unsafe-inline'" not in segments["script-src"]
    assert segments["style-src"] == "style-src 'self' 'unsafe-inline'"


def test_content_csp_excludes_own_hosts_preserves_wildcard_and_data_image(tmp_path):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(
        '<script src="https://alpha.example/app.js"></script>\n'
        '<script src="https://www.alpha.example/app.js"></script>\n'
        '<script src="https://*.wild.example/app.js"></script>\n'
        '<img src="data:image/png;base64,AAAA">\n',
        encoding="utf-8",
    )
    findings = content_csp.scan(root, own_hosts=["alpha.example", "www.alpha.example"])
    policy = content_csp.policy_from(findings)
    assert "alpha.example" not in policy
    assert "https://*.wild.example" in policy
    assert "img-src 'self' data:" == next(
        segment for segment in _csp_segments(policy) if segment.startswith("img-src")
    )


def test_content_csp_tail_always_and_empty_root(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    findings = content_csp.scan(empty)
    policy = content_csp.policy_from(findings)
    assert policy == f"default-src 'self'; {content_csp.FIXED_TAIL}"
    assert policy.endswith(content_csp.FIXED_TAIL)


def test_content_csp_write_outputs_env_report_and_validates(tmp_path, capsys):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(
        '<script src="https://cdn.example/app.js"></script>\n', encoding="utf-8"
    )
    out = tmp_path / "state" / "csp.env"
    rc = content_csp.main([
        "--root", str(root),
        "--domains", "alpha.example www.alpha.example",
        "--own-host", "alpha.example",
        "--write", str(out),
    ])
    assert rc == 0
    env_text = out.read_text(encoding="utf-8")
    assert env_text.startswith("CSP=default-src 'self'; script-src 'self' https://cdn.example; ")
    assert "EXPORTED_AT=" in env_text
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    report_path = out.parent / "csp-report.txt"
    report = report_path.read_text(encoding="utf-8")
    assert "script-src:" in report
    assert "https://cdn.example" in report
    assert "count=" in report and "examples: index.html" in report
    capsys.readouterr()

    assert content_csp.main(["--root", str(root), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["policy"].startswith("default-src 'self';")
    assert "https://cdn.example" in payload["directives"]["script-src"]


def test_content_csp_refuses_bad_policy_and_bad_root(tmp_path, capsys):
    good = f"default-src 'self'; {content_csp.FIXED_TAIL}"
    assert content_csp.validate_policy(good) == good
    for bad in (
        good.replace("default-src", 'default-src "x"'),
        good + "\nnext",
        good.replace("'self'", "sel\\f"),
        good.replace("'self'", "sel$f"),
        good.replace("'self'", "sel{{f"),
        "script-src *; " + content_csp.FIXED_TAIL,
        "default-src 'self'; script-src *",
    ):
        with pytest.raises(ValueError):
            content_csp.validate_policy(bad)
        assert content_csp.main(["--validate", bad]) != 0
    assert content_csp.main(["--validate", good]) == 0

    missing = tmp_path / "missing"
    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("x", encoding="utf-8")
    assert content_csp.main(["--root", str(missing)]) != 0
    assert content_csp.main(["--root", str(not_a_dir)]) != 0
    assert capsys.readouterr().err


def test_content_csp_runtime_script_and_iframe_strings(tmp_path):
    root = tmp_path / "runtime"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script>
  var s = document.createElement('script');
  s.src = 'https://maps.example.test/maps/api/js?key=demo&libraries=places';
  document.head.appendChild(s);
  var w = document.createElement('script');
  w.src = 'https://widgets.example.test/assets/script.js';
  var frameMarkup = `<iframe src="https://frame.example.test/embed"></iframe>`;
  var f = document.createElement('iframe');
  f.src = 'https://created-frame.example.test/embed';
</script>
</body></html>
""",
        encoding="utf-8",
    )
    findings = content_csp.scan(root)
    policy = content_csp.policy_from(findings)
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert "https://maps.example.test" in segments["script-src"]
    assert "https://widgets.example.test" in segments["script-src"]
    assert "https://frame.example.test" in segments["frame-src"]
    assert "https://created-frame.example.test" in segments["frame-src"]
    assert "maps.example.test" not in segments.get("connect-src", "")
    assert "frame.example.test" not in segments.get("connect-src", "")


def test_content_csp_runtime_backtick_template_literals(tmp_path):
    root = tmp_path / "runtime-backtick"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script>
  var s=document.createElement(`script`);s.src=`https://maps.example.test/maps/api/js?key=demo&libraries=places`;
  var f=document.createElement(`iframe`);f.src=`https://frame.example.test/embed`;
  var a=document.createElement(`script`);a.setAttribute(`src`,`https://attr.example.test/loader`);
</script>
</body></html>
""",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert "https://maps.example.test" in segments["script-src"]
    assert "https://attr.example.test" in segments["script-src"]
    assert "https://frame.example.test" in segments["frame-src"]
    assert "maps.example.test" not in segments.get("connect-src", "")
    assert "frame.example.test" not in segments.get("connect-src", "")


_R3_CSP_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)


def _r3_csp(*segments: str) -> str:
    return "; ".join(("default-src 'self'", *segments, _R3_CSP_TAIL))


# Shared contract fixture table, mirrored verbatim in both consumer-example
# test suites so both scanners must derive byte-identical policies.
_QUOTE_AWARE_CSP_FIXTURES = (
    # 1 quoted '>' before type must not turn a data block into JS (parent: RED apache .html, both .php)
    ("html1", "index.html", '<script data-note="a > b" type="text/template"><img src="https://x.example.test/a.png"></script>', _r3_csp()),
    ("php1", "index.php", '<script data-note="a > b" type="text/template"><img src="https://x.example.test/a.png"></script>', _r3_csp()),
    # 2 style/import inside a data block contributes nothing (parent: RED apache .html, both .php)
    ("html2", "index.html", '<script data-note="a > b" type="text/template"><style>@import url(https://x.example.test/a.css);</style></script>', _r3_csp()),
    ("php2", "index.php", '<script data-note="a > b" type="text/template"><style>@import url(https://x.example.test/a.css);</style></script>', _r3_csp()),
    # 3 quoted '>' before src keeps the src origin and suppresses fallback inline (parent: RED apache .html, both .php)
    ("html3", "index.html", '<script data-note="a > b" src="https://cdn.example.test/a.js"></script>', _r3_csp("script-src 'self' https://cdn.example.test")),
    ("php3", "index.php", '<script data-note="a > b" src="https://cdn.example.test/a.js"></script>', _r3_csp("script-src 'self' https://cdn.example.test")),
    # 4 quoted '>' before type=text/javascript still classifies the JS body; parent: GUARD
    ("html4", "index.html", '<script data-note="a > b" type="text/javascript">fetch("https://js.example.test/a")</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://js.example.test")),
    ("php4", "index.php", '<script data-note="a > b" type="text/javascript">fetch("https://js.example.test/a")</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://js.example.test")),
    # 5 quoted '>' in a style tag; parent: GUARD
    ("html5", "index.html", '<style data-note="a > b">@import url(https://s.example.test/x.css);</style>', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php5", "index.php", '<style data-note="a > b">@import url(https://s.example.test/x.css);</style>', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 6 a <script> literal inside a quoted attribute is not a tag (parent: RED apache .html, both .php)
    ("html6", "index.html", '<div title="<script>"></div><style>@import url(https://s.example.test/x.css);</style>', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php6", "index.php", '<div title="<script>"></div><style>@import url(https://s.example.test/x.css);</style>', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 7 an <img> literal inside a quoted attribute is not a tag (parent: RED apache .html and .php; nginx .php GUARD)
    ("html7", "index.html", '<div data-x="<img src=\'https://a.example.test/x.png\'>"></div>', _r3_csp()),
    ("php7", "index.php", '<div data-x="<img src=\'https://a.example.test/x.png\'>"></div>', _r3_csp()),
    # 8 comments and CDATA are inactive (parent: RED apache .html and both .php)
    ("html8", "index.html", '<!-- <img src="https://c.example.test/a.png"> --><![CDATA[<img src="https://c.example.test/a.png">]]>', _r3_csp()),
    ("php8", "index.php", '<?php ?><!-- <img src="https://c.example.test/a.png"> -->', _r3_csp()),
    ("php8cdata", "index.php", '<![CDATA[<img src="https://c.example.test/a.png">]]>', _r3_csp()),
    # 9 a <style> block inside a comment is inactive (parent: RED apache .html and both .php)
    ("html9", "index.html", '<!-- <style>@import url(https://c.example.test/x.css);</style> -->', _r3_csp()),
    ("php9", "index.php", '<?php ?><!-- <style>@import url(https://c.example.test/x.css);</style> -->', _r3_csp()),
    # 10 prose fetch() in html is not API code; parent: RED apache .html
    ("html10", "index.html", '<p>fetch("https://t.example.test/api")</p>', _r3_csp()),
    # 11 unclosed non-JS data block to EOF contributes nothing; parent: RED apache .html
    ("html11", "index.html", '<script data-note="a > b" type="text/template">unclosed to EOF', _r3_csp()),
    # 12 unclosed inline JS script runs to EOF and is classified (parent: RED nginx .html; both .php GUARD)
    ("html12", "index.html", '<script>fetch("https://x.example.test/a")', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://x.example.test")),
    ("php12", "index.php", '<script>fetch("https://x.example.test/a")', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://x.example.test")),
    # 13 unclosed style runs to EOF and is classified uniformly (parent: RED both .html and apache .php; nginx .php GUARD)
    ("html13", "index.html", '<style>@import url(https://s.example.test/x.css);', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    ("php13", "index.php", '<style>@import url(https://s.example.test/x.css);', _r3_csp("style-src 'self' 'unsafe-inline' https://s.example.test")),
    # 14 boolean src counts as present so fallback() adds no unsafe-inline (parent: RED apache .html, both .php)
    ("html14", "index.html", '<script src>fallback()</script>', _r3_csp()),
    ("php14", "index.php", '<script src>fallback()</script>', _r3_csp()),
    # 15 existing guard rows; parent: GUARD
    ("html15a", "index.html", '<script src="https://cdn.example.test/a.js">fallback()</script>', _r3_csp("script-src 'self' https://cdn.example.test")),
    ("html15b", "index.html", '<script>inline()</script>', _r3_csp("script-src 'self' 'unsafe-inline'")),
    ("html15c", "index.html", '<script>var tpl = \'<video src="https://jstag.example.test/noext">\';</script>', _r3_csp("script-src 'self' 'unsafe-inline'")),
    ("html15d", "index.html", '<template><img src="https://tpl.example.test/a.png"></template>', _r3_csp("img-src 'self' https://tpl.example.test")),
    # 16 quoted ')' inside a CSS URL; parent: RED nginx .css
    ("css16", "site.css", '@import url("https://st.example.test/a)b.css");\nbody{background:url("https://st.example.test/a)b.png")}', _r3_csp("style-src 'self' https://st.example.test", "img-src 'self' https://st.example.test")),
    # 18 onclick fetch(): inline handler fetch() is scanned as JS in both .html and .php (parent: RED both for html18; php18 GUARD)
    ("html18", "index.html", '<button onclick="fetch(\'https://oc.example.test/x\')">b</button>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://oc.example.test")),
    ("php18", "index.php", '<button onclick="fetch(\'https://oc.example.test/x\')">b</button>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://oc.example.test")),
    # tokenizer pinning: <script/> is raw-text (/> does not self-close), duplicate attrs first wins,
    # unquoted '<' followed by a letter makes the tag unprovable and later tags stay scannable
    # <script/> is raw-text, not self-closing (parent: RED nginx .html)
    ("html_selfclose", "index.html", '<script/>fetch("https://sc.example.test/a")</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://sc.example.test")),
    # duplicate attributes: first wins (parent: RED both .html)
    ("html_dup_attr", "index.html", '<script type="text/javascript" type="text/template">fetch("https://dup.example.test/a")</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://dup.example.test")),
    # duplicate attributes: first src wins (parent: RED both .html)
    ("html_dup_src", "index.html", '<img src="https://first.example.test/a.png" src="https://second.example.test/b.png">', _r3_csp("img-src 'self' https://first.example.test")),
    ("html_unquoted_lt", "index.html", '<div foo=<img src="https://after.example.test/a.png">', _r3_csp("img-src 'self' https://after.example.test")),
    # 19 PHP string escapes are normalised before scanning .php (parent: rows 1-3 nginx RED/apache GUARD; rows 4-7 RED both)
    ("php_esc_img", "index.php", r'<?php echo "<img src=\"https://a.example.test/x.png\">"; ?>', _r3_csp("img-src 'self' https://a.example.test")),
    ("php_esc_script_src", "index.php", r'<?php echo "<script src=\"https://a.example.test/x.js\"></script>"; ?>', _r3_csp("script-src 'self' https://a.example.test")),
    ("php_esc_iframe", "index.php", r'<?php echo "<iframe src=\"https://a.example.test/x\"></iframe>"; ?>', _r3_csp("frame-src 'self' https://a.example.test")),
    ("php_esc_link", "index.php", r'<?php echo "<link rel=\"stylesheet\" href=\"https://a.example.test/x.css\">"; ?>', _r3_csp("style-src 'self' https://a.example.test")),
    ("php_esc_meta", "index.php", r'<?php echo "<meta property=\"og:image\" content=\"https://a.example.test/x.png\">"; ?>', _r3_csp("img-src 'self' https://a.example.test")),
    ("php_esc_js_href", "index.php", r'<?php echo "<a href=\"javascript:alert(1)\">x</a>"; ?>', _r3_csp("script-src 'self' 'unsafe-inline'")),
    ("php_esc_js_script", "index.php", r'<?php echo "<script type=\"text/javascript\">fetch(\"https://a.example.test/api\")</script>"; ?>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://a.example.test")),
    # PHP single-quoted markup guard (parent: GUARD)
    ("php_single_quote", "index.php", '<?php echo \'<img src="https://s.example.test/x.png">\'; ?>', _r3_csp("img-src 'self' https://s.example.test")),
    # 20 data: tokens inside inactive spans do not count (parent: RED both for all six witness rows)
    ("html_data_comment", "index.html", "<!-- data:image/png;base64,AAAA -->", _r3_csp()),
    ("html_data_cdata", "index.html", "<![CDATA[data:image/png;base64,AAAA]]>", _r3_csp()),
    ("html_data_template", "index.html", '<script type="text/template">data:image/png;base64,AAAA</script>', _r3_csp()),
    ("php_data_template", "index.php", '<script type="text/template">data:image/png;base64,AAAA</script>', _r3_csp()),
    ("php_data_comment", "index.php", "<?php ?><!-- data:image/png;base64,AAAA -->", _r3_csp()),
    ("html_data_font_comment", "index.html", "<!-- data:font/woff2;base64,AAAA -->", _r3_csp()),
    ("html_data_font_template", "index.html", '<script type="text/template">data:font/woff2;base64,AAAA</script>', _r3_csp()),
    # active data: content guards (parent: GUARD)
    ("html_data_img_attr", "index.html", '<img src="data:image/png;base64,AAAA">', _r3_csp("img-src 'self' data:")),
    ("html_data_img_script", "index.html", '<script>var u=`data:image/jpeg;base64,AAAA`</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "img-src 'self' data:")),
    ("html_data_font_style", "index.html", '<style>@font-face{src:url("data:font/woff2;base64,AAAA")}</style>', _r3_csp("style-src 'self' 'unsafe-inline'", "font-src 'self' data:")),
    ("css_data_img", "site.css", 'body{background:url("data:image/png;base64,AAAA")}', _r3_csp("img-src 'self' data:")),
    ("php_data_img", "index.php", '<?php echo \'<img src="data:image/png;base64,AAAA">\'; ?>', _r3_csp("img-src 'self' data:")),
    # 21 inline on* handlers and javascript: links are scanned as JS code (parent: RED both for these two witnesses)
    ("html_on_lit", "index.html", '<button onclick="img.src=\'https://rt.example.test/a.png\'">b</button>', _r3_csp("script-src 'self' 'unsafe-inline'", "img-src 'self' https://rt.example.test")),
    ("html_js_href", "index.html", '<a href="javascript:navigator.sendBeacon(\'https://sb.example.test/x\')">x</a>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://sb.example.test")),
    # inline-handler guards (parent: GUARD)
    ("html_js_void", "index.html", '<a href="javascript:void(0)">x</a>', _r3_csp("script-src 'self' 'unsafe-inline'")),
    ("html_on_alert", "index.html", '<button onclick="alert(\'hi\')">b</button>', _r3_csp("script-src 'self' 'unsafe-inline'")),
    ("html_on_comment", "index.html", '<!-- <button onclick="fetch(\'https://nc.example.test/x\')">b</button> -->', _r3_csp()),
    ("html_on_template", "index.html", '<script type="text/template"><button onclick="fetch(\'https://nd.example.test/x\')">b</button></script>', _r3_csp()),
    # 22 unified URL extraction/trimming and origin normalisation (parent: RED as annotated; guards below GUARD)
    ("html_src_multi", "index.html", '<img src="x https://a.example.test/x.png y">', _r3_csp("img-src 'self' https://a.example.test")),
    ("html_iframe_nested", "index.html", '<iframe src="<img src=\'https://z.example.test/a.png\'>">', _r3_csp("frame-src 'self' https://z.example.test")),
    ("html_css_url_code", "index.html", '<script>a{background:url(https://c.example.test/x.png)}</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "img-src 'self' https://c.example.test")),
    ("html_ipv6_src", "index.html", '<img src="https://[2001:db8::1]/a.png">', _r3_csp()),
    # origin-normalisation guards (parent: GUARD)
    ("html_port_443", "index.html", '<img src="https://a.example.test:443/x.png">', _r3_csp("img-src 'self' https://a.example.test")),
    ("html_port_8443", "index.html", '<img src="https://a.example.test:8443/x.png">', _r3_csp("img-src 'self' https://a.example.test:8443")),
    ("html_http_port_80", "index.html", '<img src="http://plain.example.test:80/x.png">', _r3_csp("img-src 'self' http://plain.example.test")),
    ("html_proto_rel", "index.html", '<img src="//proto.example.test/x.png">', _r3_csp("img-src 'self' https://proto.example.test")),
    ("html_fetch_port", "index.html", '<script>fetch("https://api.example.test:8443/x")</script>', _r3_csp("script-src 'self' 'unsafe-inline'", "connect-src 'self' https://api.example.test:8443")),
    ("html_query_paren", "index.html", '<img src="https://a.example.test/a.png?x=(1)">', _r3_csp("img-src 'self' https://a.example.test")),
    # 23 HTML5 raw-text end tags allow '/' before '>' (parent: RED both)
    ("html_end_slash", "index.html", '<script>var x=1;</script/><style>body{color:red}</style>', _r3_csp("script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'")),
)


@pytest.mark.parametrize(
    ("case_id", "filename", "content", "expected_csp"),
    _QUOTE_AWARE_CSP_FIXTURES,
    ids=[case[0] for case in _QUOTE_AWARE_CSP_FIXTURES],
)
def test_content_csp_quote_comment_cdata_and_unclosed_markup_table(
    tmp_path, case_id, filename, content, expected_csp
):
    root = tmp_path / case_id
    root.mkdir()
    (root / filename).write_text(content, encoding="utf-8")
    policy = content_csp.policy_from(
        content_csp.scan(root, own_hosts=["own.example"])
    )
    assert policy == expected_csp


def test_content_csp_ignores_non_js_script_blocks(tmp_path):
    root = tmp_path / "script-types"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script type="application/ld+json">{"@context":"https://ld.example.test/x"}</script>
<script type="application/json">{"endpoint":"https://json.example.test/x"}</script>
<script type="text/template"><a href="https://tpl.example.test/x">x</a></script>
<script type="text/javascript">fetch("https://js.example.test/data")</script>
<script type="module">fetch("https://module.example.test/data")</script>
</body></html>
""",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    for origin in (
        "https://ld.example.test",
        "https://json.example.test",
        "https://tpl.example.test",
    ):
        assert origin not in policy, origin
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert "'unsafe-inline'" in segments["script-src"]
    for origin in ("https://js.example.test", "https://module.example.test"):
        assert origin in segments["connect-src"], origin

    data_root = tmp_path / "data-only"
    data_root.mkdir()
    (data_root / "index.html").write_text(
        '<script type="application/ld+json">{"@context":"https://ld.example.test/x"}</script>',
        encoding="utf-8",
    )
    data_policy = content_csp.policy_from(content_csp.scan(data_root))
    assert "script-src" not in data_policy
    assert "ld.example.test" not in data_policy


def test_content_csp_non_js_script_blocks_contribute_nothing_everywhere(tmp_path):
    root = tmp_path / "data-blocks"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script type="text/template"><img src="https://cdn.example.test/x.png"></script>
<script type="text/template">fetch("https://tplapi.example.test/x")</script>
<script type="application/ld+json">{"url": "https://ldapi.example.test/x"}</script>
<script type="text/javascript">fetch("https://js.example.test/data")</script>
<script type="module">fetch("https://module.example.test/data")</script>
<script>var tpl = '<video src="https://jstag.example.test/noext">';</script>
<img src="https://normal.example.test/pic.png">
</body></html>
""",
        encoding="utf-8",
    )
    (root / "emit.php").write_text(
        "<?php echo \"hi\"; ?><script type=\"text/template\">"
        "<img src=\"https://phptpl.example.test/x.png\"></script>\n",
        encoding="utf-8",
    )
    (root / "unclosed.html").write_text(
        '<script type="text/template"><img src="https://unclosed.example.test/x.png">',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    directives = _csp_directives(policy)
    for origin in (
        "https://cdn.example.test",
        "https://tplapi.example.test",
        "https://ldapi.example.test",
        "https://jstag.example.test",
        "https://phptpl.example.test",
        "https://unclosed.example.test",
    ):
        assert origin not in policy, origin
    assert "https://normal.example.test" in directives["img-src"]
    assert "'unsafe-inline'" in directives["script-src"]
    for origin in ("https://js.example.test", "https://module.example.test"):
        assert origin in directives["connect-src"], origin

    data_root = tmp_path / "data-only-template"
    data_root.mkdir()
    (data_root / "index.html").write_text(
        '<script type="text/template">fetch("https://tplonly.example.test/x")</script>',
        encoding="utf-8",
    )
    data_policy = content_csp.policy_from(content_csp.scan(data_root))
    assert "script-src" not in data_policy
    assert "tplonly.example.test" not in data_policy


def test_content_csp_style_blocks_inside_script_spans_contribute_nothing(tmp_path):
    template_root = tmp_path / "style-in-template"
    template_root.mkdir()
    (template_root / "index.html").write_text(
        '<html><head><script type="text/template">'
        '<style>@import url("https://sty.example.test/x.css");</style>'
        '<p style="background:url(https://sty2.example.test/i.png)">x</p>'
        '</script></head></html>',
        encoding="utf-8",
    )
    template_policy = content_csp.policy_from(content_csp.scan(template_root))
    template_dirs = _csp_directives(template_policy)
    assert "https://sty.example.test" not in template_policy
    assert "https://sty2.example.test" not in template_policy
    assert "'unsafe-inline'" not in template_dirs.get("style-src", [])

    js_root = tmp_path / "style-in-js-string"
    js_root.mkdir()
    (js_root / "index.html").write_text(
        '<html><body><script>var s = "<style>@import url(https://jssty.example.test/x.css);</style>";</script></body></html>',
        encoding="utf-8",
    )
    js_dirs = _csp_directives(content_csp.policy_from(content_csp.scan(js_root)))
    assert "'unsafe-inline'" in js_dirs["script-src"]
    assert "https://jssty.example.test" in js_dirs["style-src"]
    assert "'unsafe-inline'" not in js_dirs["style-src"]

    php_template_root = tmp_path / "style-in-php-template"
    php_template_root.mkdir()
    (php_template_root / "index.php").write_text(
        '<?php echo "hi"; ?><script type="text/template">'
        '<style>@import url("https://phptplsty.example.test/x.css");</style>'
        '</script>\n',
        encoding="utf-8",
    )
    php_template_policy = content_csp.policy_from(content_csp.scan(php_template_root))
    php_template_dirs = _csp_directives(php_template_policy)
    assert "phptplsty.example.test" not in php_template_policy
    assert "'unsafe-inline'" not in php_template_dirs.get("style-src", [])

    php_root = tmp_path / "style-php-emitted"
    php_root.mkdir()
    (php_root / "index.php").write_text(
        '<?php echo "<style>@import url(https://phpsty.example.test/x.css);</style>"; ?>\n',
        encoding="utf-8",
    )
    php_dirs = _csp_directives(content_csp.policy_from(content_csp.scan(php_root)))
    assert "'unsafe-inline'" in php_dirs["style-src"]
    assert "https://phpsty.example.test" in php_dirs["style-src"]


def _scan_php_fixture(tmp_path, name, source):
    root = tmp_path / name
    root.mkdir()
    (root / "index.php").write_text(source, encoding="utf-8")
    return _csp_directives(content_csp.policy_from(content_csp.scan(root)))


def test_content_csp_php_embedded_non_js_script_markup_contributes_nothing(tmp_path):
    fixtures = {
        "d1-double-single": (
            "https://t1.example.test",
            "<?php echo \"<script type='text/template'><img src='https://t1.example.test/x.png'></script>\"; ?>",
        ),
        "s1-single-double": (
            "https://t1b.example.test",
            "<?php echo '<script type=\"text/template\"><img src=\"https://t1b.example.test/x.png\"></script>'; ?>",
        ),
        "d2-double-single": (
            "https://t2.example.test",
            "<?php echo \"<script type='text/template'><style>@import url(https://t2.example.test/x.css);</style></script>\"; ?>",
        ),
        "s2-single-double": (
            "https://t2b.example.test",
            "<?php echo '<script type=\"text/template\"><style>@import url(https://t2b.example.test/x.css);</style></script>'; ?>",
        ),
        "d7-iframe": (
            "https://t7.example.test",
            "<?php echo \"<script type='text/template'><iframe src='https://t7.example.test/f'></iframe></script>\"; ?>",
        ),
        "d8-link": (
            "https://t8.example.test",
            "<?php echo \"<script type='text/template'><link rel='stylesheet' href='https://t8.example.test/s.css'></script>\"; ?>",
        ),
        "jp6-short-echo": (
            "https://j6.example.test",
            "<?= '<script type=\"text/template\"><style>@import url(https://j6.example.test/x.css);</style></script>' ?>",
        ),
        "e2-split-php": (
            "https://e2.example.test",
            "<?php echo '<script type=\"text/template\">'; ?><style>@import url(https://e2.example.test/x.css);</style><?php echo '</script>'; ?>",
        ),
        "jp9-unclosed-script": (
            "https://j9.example.test",
            "<?php echo \"<script type='text/template'><style>@import url(https://j9.example.test/x.css);</style>\"; ?>",
        ),
    }
    for name, (origin, source) in fixtures.items():
        directives = _scan_php_fixture(tmp_path, name, source)
        policy_origins = " ".join(token for tokens in directives.values() for token in tokens)
        assert origin not in policy_origins, name
        assert origin not in directives.get("img-src", []), name
        assert origin not in directives.get("style-src", []), name
        assert origin not in directives.get("frame-src", []), name
        assert "'unsafe-inline'" not in directives.get("script-src", []), name
        assert "'unsafe-inline'" not in directives.get("style-src", []), name


def test_content_csp_php_js_script_body_is_scanned_as_script_code(tmp_path):
    js_style = _scan_php_fixture(
        tmp_path,
        "d3-js-style",
        "<?php echo \"<script>var s='<style>@import url(https://t3.example.test/x.css);</style>';</script>\"; ?>",
    )
    assert "'unsafe-inline'" in js_style["script-src"]
    assert "'unsafe-inline'" not in js_style.get("style-src", [])
    assert "https://t3.example.test" in js_style["style-src"]

    s3_style = _scan_php_fixture(
        tmp_path,
        "s3-js-style-single",
        "<?php echo '<script>var s=\"<style>@import url(https://t3b.example.test/x.css);</style>\";</script>'; ?>",
    )
    assert "'unsafe-inline'" in s3_style["script-src"]
    assert "'unsafe-inline'" not in s3_style.get("style-src", [])
    assert "https://t3b.example.test" in s3_style["style-src"]

    d4_js_literal = _scan_php_fixture(
        tmp_path,
        "d4-js-literal",
        "<?php echo \"<script>var u='https://t4.example.test/app.js';</script>\"; ?>",
    )
    assert "'unsafe-inline'" in d4_js_literal["script-src"]
    assert "https://t4.example.test" in d4_js_literal["script-src"]

    s4_js_literal = _scan_php_fixture(
        tmp_path,
        "s4-js-literal",
        "<?php echo '<script>var u=\"https://t4b.example.test/app.js\";</script>'; ?>",
    )
    assert "'unsafe-inline'" in s4_js_literal["script-src"]
    assert "https://t4b.example.test" in s4_js_literal["script-src"]


def test_content_csp_php_emitted_non_script_markup_parity(tmp_path):
    javascript_link = _scan_php_fixture(
        tmp_path,
        "jp1-javascript-link",
        "<?php echo '<a href=\"javascript:void(0)\">x</a>'; ?>",
    )
    assert "'unsafe-inline'" in javascript_link["script-src"]

    area_link = _scan_php_fixture(
        tmp_path,
        "areajs-area-link",
        "<?php echo '<area href=\"javascript:go()\">'; ?>",
    )
    assert "'unsafe-inline'" in area_link["script-src"]

    embed = _scan_php_fixture(
        tmp_path,
        "emb-embed",
        "<?php echo '<embed src=\"https://emb.example.test/x.swf\">'; ?>",
    )
    assert "https://emb.example.test" in embed["frame-src"]

    style_attr = _scan_php_fixture(
        tmp_path,
        "styleattr-div-style",
        "<?php echo '<div style=\"background:url(https://sa.example.test/i.png)\">x</div>'; ?>",
    )
    assert "'unsafe-inline'" in style_attr["style-src"]
    assert "https://sa.example.test" in style_attr["img-src"]

    on_attr = _scan_php_fixture(
        tmp_path,
        "onatt-div-onclick",
        "<?php echo '<div onclick=\"go()\">x</div>'; ?>",
    )
    assert "'unsafe-inline'" in on_attr["script-src"]


def test_content_csp_css_url_classification_matches_shared_contract(tmp_path):
    root = tmp_path / "css"
    root.mkdir()
    (root / "site.css").write_text(
        '@import url("https://styles.example.test/reset.css");\n'
        '@font-face { font-family: D; src: url("https://fonts.example.test/f.woff2"); }\n'
        'a { background: url("https://mediaurl.example.test/v.mp4"); }\n'
        'b { background: url("https://scripturl.example.test/logo.js"); }\n'
        'c { background: url("https://imgurl.example.test/pic.png"); }\n',
        encoding="utf-8",
    )
    directives = _csp_directives(content_csp.policy_from(content_csp.scan(root)))
    assert "https://styles.example.test" in directives["style-src"]
    assert "https://styles.example.test" not in directives.get("img-src", [])
    assert "https://fonts.example.test" in directives["font-src"]
    for origin in (
        "https://mediaurl.example.test",
        "https://scripturl.example.test",
        "https://imgurl.example.test",
    ):
        assert origin in directives["img-src"], origin
        assert origin not in directives.get("media-src", [])
        assert origin not in directives.get("script-src", [])


def test_content_csp_script_src_body_is_not_inline(tmp_path):
    root = tmp_path / "script-src"
    root.mkdir()
    (root / "fallback.html").write_text(
        '<script src="https://cdn.example.test/a.js">fallback()</script>', encoding="utf-8"
    )
    fallback = _csp_directives(content_csp.policy_from(content_csp.scan(root)))
    assert fallback["script-src"] == ["'self'", "https://cdn.example.test"]
    assert "'unsafe-inline'" not in fallback["script-src"]

    inline_root = tmp_path / "inline-script"
    inline_root.mkdir()
    (inline_root / "inline.html").write_text("<script>inline()</script>", encoding="utf-8")
    inline = _csp_directives(content_csp.policy_from(content_csp.scan(inline_root)))
    assert "'unsafe-inline'" in inline["script-src"]


def test_content_csp_php_emitted_inline_script_sets_unsafe_inline(tmp_path):
    root = tmp_path / "php-inline"
    root.mkdir()
    (root / "page.php").write_text(
        "<?php echo '<script>alert(1)</script>'; ?>\n", encoding="utf-8"
    )
    directives = _csp_directives(content_csp.policy_from(content_csp.scan(root)))
    assert "'unsafe-inline'" in directives["script-src"]


def test_content_csp_connect_literal_adjacency(tmp_path):
    root = tmp_path / "connect"
    root.mkdir()
    (root / "app.js").write_text(
        'var xhr = new XMLHttpRequest(); var u = "https://mention.example.test/x";\n'
        'var xhr2 = new XMLHttpRequest(); var img = "https://later.example.test/logo.png";\n'
        'new XMLHttpRequest(); xhr.open("GET", "https://call.example.test/y");\n'
        'fetch("https://fetch.example.test/z");\n'
        'axios.get("https://axios.example.test/w");\n',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    directives = _csp_directives(policy)
    assert "https://mention.example.test" not in policy
    assert "https://later.example.test" not in policy
    for origin in (
        "https://call.example.test",
        "https://fetch.example.test",
        "https://axios.example.test",
    ):
        assert origin in directives["connect-src"], origin


def test_content_csp_js_plain_literals_get_no_default_connect_src(tmp_path):
    root = tmp_path / "js-literals"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script>
  prompt('https://prompt.example.test/x');
  var markup = '<input placeholder="https://ph.example.test">';
  fetch('https://api.example.test/x');
  const api = createClient('https://api2.example.test', 'k');
  const icon = 'https://img.example.test/logo.png';
  const stylesheet = 'https://css.example.test/site.css';
  const scriptUrl = 'https://scripts.example.test/app.js';
  const fontUrl = 'https://fonts.example.test/f.woff2';
  const mediaUrl = 'https://media.example.test/clip.mp4';
</script>
</body></html>
""",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    for origin in ("https://prompt.example.test", "https://ph.example.test"):
        assert origin not in policy, origin
    assert "https://api.example.test" in segments["connect-src"]
    assert "https://api2.example.test" in segments["connect-src"]
    assert "https://img.example.test" in segments["img-src"]
    assert "https://css.example.test" in segments["style-src"]
    assert "https://scripts.example.test" in segments["script-src"]
    assert "https://fonts.example.test" in segments["font-src"]
    assert "https://media.example.test" in segments["media-src"]


def test_content_csp_plain_text_and_xml_literals_give_no_origins(tmp_path):
    root = tmp_path / "text"
    root.mkdir()
    (root / "LICENSE-1.txt").write_text(
        "font license http://scripts.example.test/ofl\n"
        "https://github.example.test/project\n",
        encoding="utf-8",
    )
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0"?>\n'
        "<urlset><url><loc>https://sitemap.example.test/page</loc></url></urlset>\n",
        encoding="utf-8",
    )
    (root / "embed.xml").write_text(
        '<feed><iframe src="https://xmlframe.example.test/embed"/></feed>\n',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    for origin in (
        "scripts.example.test",
        "github.example.test",
        "sitemap.example.test",
        "xmlframe.example.test",
    ):
        assert origin not in policy, origin


# ---------------------------------------------------------------------------
# Content import (hooks/import_content.py) and bootstrap --import wiring
# ---------------------------------------------------------------------------

def _write_zip(path: Path, members: list[tuple[str, Any]]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in members:
            if isinstance(payload, tuple):
                data, mode = payload
            else:
                data, mode = payload, stat.S_IFREG | 0o600
            if isinstance(data, str):
                data = data.encode("utf-8")
            info = zipfile.ZipInfo(name)
            info.external_attr = (mode & 0xFFFF) << 16
            archive.writestr(info, data)
    return path


def test_import_content_folder_copy_replaces_webroot_and_normalises_modes(tmp_path):
    project = tmp_path / "project"
    source = project / "imports" / "site"
    (source / "assets").mkdir(parents=True)
    (source / "index.html").write_text("<h1>site</h1>", encoding="utf-8")
    (source / "assets" / "app.js").write_text("console.log(1);", encoding="utf-8")
    os.chmod(source / "index.html", 0o600)
    os.chmod(source / "assets", 0o700)
    webroot = project / "vol-web-html"
    webroot.mkdir()
    (webroot / "old.txt").write_text("old", encoding="utf-8")
    run_dir = project / ".ciu" / "nginx-mariadb" / "run"

    result = import_content.stage_import(project, source, webroot, run_dir=run_dir)
    assert result["kind"] == "dir"
    assert result["entries"] == 2
    assert result["sourced_from"] == "imports/site"
    assert not (webroot / "old.txt").exists()
    assert (webroot / "index.html").read_text(encoding="utf-8") == "<h1>site</h1>"
    assert (webroot / "assets" / "app.js").is_file()
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644
    assert stat.S_IMODE((webroot / "assets").stat().st_mode) == 0o755
    env_text = (run_dir / "import.env").read_text(encoding="utf-8")
    for key in ("SOURCED_FROM=imports/site", "KIND=dir", "IMPORTED_AT=", "ENTRIES=2"):
        assert key in env_text, key
    assert stat.S_IMODE((run_dir / "import.env").stat().st_mode) == 0o600


def test_import_content_preserves_existing_uploads_directory(tmp_path):
    project = tmp_path / "project"
    source = project / "imports" / "site"
    (source / "assets").mkdir(parents=True)
    (source / "index.html").write_text("<h1>site</h1>", encoding="utf-8")
    (source / "assets" / "app.js").write_text("console.log(1);", encoding="utf-8")
    webroot = project / "vol-web-html"
    uploads = webroot / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "old.bin").write_text("old", encoding="utf-8")
    os.chmod(uploads, 0o775)
    alt_gid = 54321
    if os.geteuid() == 0:
        os.chown(uploads, -1, alt_gid)
    inode_before = uploads.stat().st_ino

    result = import_content.stage_import(project, source, webroot)
    assert result["entries"] == 2
    assert uploads.is_dir() and not uploads.is_symlink()
    assert uploads.stat().st_ino == inode_before, "existing uploads directory must be kept in place"
    assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
    if os.geteuid() == 0:
        assert uploads.stat().st_gid == alt_gid
    assert not (uploads / "old.bin").exists()
    assert stat.S_IMODE((webroot / "assets").stat().st_mode) == 0o755
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644

    # A second import without uploads keeps the same directory at 0775.
    import_content.stage_import(project, source, webroot)
    assert uploads.is_dir()
    assert uploads.stat().st_ino == inode_before
    assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
    if os.geteuid() == 0:
        assert uploads.stat().st_gid == alt_gid


def test_import_content_cli_docker_gid_sets_uploads_group(tmp_path, capsys):
    project = tmp_path / "project"
    source = project / "imports" / "site"
    (source / "uploads").mkdir(parents=True)
    (source / "index.html").write_text("cli", encoding="utf-8")
    (source / "uploads" / "note.txt").write_text("note", encoding="utf-8")
    webroot = project / "vol-web-html"
    webroot.mkdir()
    run_dir = project / ".ciu" / "run"
    gid = 54321
    argv = [
        "--project-root", str(project),
        "--import", "imports/site",
        "--webroot", str(webroot),
        "--run-dir", str(run_dir),
        "--docker-gid", str(gid),
    ]

    assert import_content.main(argv) == 0
    capsys.readouterr()
    uploads = webroot / "uploads"
    assert uploads.is_dir()
    assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
    if os.geteuid() == 0:
        assert uploads.stat().st_gid == gid
    assert stat.S_IMODE((uploads / "note.txt").stat().st_mode) == 0o644

    # A now pre-existing uploads directory is set to the supplied gid as well.
    if os.geteuid() == 0:
        other_gid = 54322
        assert import_content.main([
            *argv[:-2], "--docker-gid", str(other_gid),
        ]) == 0
        capsys.readouterr()
        assert uploads.is_dir()
        assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
        assert uploads.stat().st_gid == other_gid


def test_import_content_zip_extract_strips_a_single_top_level_dir(tmp_path):
    project = tmp_path / "project"
    (project / "imports").mkdir(parents=True)
    archive = _write_zip(
        project / "imports" / "site.zip",
        [
            ("site/", (b"", stat.S_IFDIR | 0o755)),
            ("site/index.html", "<h1>zip</h1>"),
            ("site/assets/app.js", "console.log(2);"),
        ],
    )
    webroot = project / "vol-web-html"
    result = import_content.stage_import(project, archive, webroot)
    assert result["kind"] == "zip"
    assert result["entries"] == 2
    assert (webroot / "index.html").read_text(encoding="utf-8") == "<h1>zip</h1>"
    assert (webroot / "assets" / "app.js").is_file()
    assert not (webroot / "site").exists()

    # Without a single shared top-level directory, the archive layout is kept.
    flat = _write_zip(
        project / "imports" / "flat.zip",
        [("index.html", "flat"), ("css/site.css", "body{}")],
    )
    result_flat = import_content.stage_import(project, flat, webroot)
    assert result_flat["entries"] == 2
    assert (webroot / "index.html").is_file()
    assert (webroot / "css" / "site.css").is_file()


@pytest.mark.parametrize(
    "members",
    [
        [("/abs.txt", "x")],
        [("../escape.txt", "x")],
        [("site/../../escape.txt", "x")],
        [("C:/escape.txt", "x")],
        [("site/link", (b"/etc/passwd", stat.S_IFLNK | 0o777))],
        [("site/./x", "x")],
        [("site//x", "x")],
        [("site/", (b"", stat.S_IFDIR | 0o755))],
    ],
)
def test_import_content_refuses_unsafe_or_empty_zip(tmp_path, members):
    project = tmp_path / "project"
    (project / "imports").mkdir(parents=True)
    archive = _write_zip(project / "imports" / "bad.zip", members)
    webroot = project / "vol-web-html"
    webroot.mkdir()
    (webroot / "marker.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError):
        import_content.stage_import(project, archive, webroot)
    assert (webroot / "marker.txt").read_text(encoding="utf-8") == "keep"


def test_import_content_refuses_empty_folder_outside_path_and_non_zip(tmp_path):
    project = tmp_path / "project"
    (project / "imports" / "empty").mkdir(parents=True)
    webroot = project / "vol-web-html"
    with pytest.raises(ValueError):
        import_content.stage_import(project, project / "imports" / "empty", webroot)

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "index.html").write_text("outside", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, outside, webroot)
    assert "imports/" in str(excinfo.value)

    text_file = project / "imports" / "content.txt"
    text_file.write_text("not a zip", encoding="utf-8")
    with pytest.raises(ValueError):
        import_content.stage_import(project, text_file, webroot)

    nested = project / "imports" / "linked"
    nested.mkdir()
    (nested / "escape").symlink_to(outside / "index.html")
    with pytest.raises(ValueError):
        import_content.stage_import(project, nested, webroot)


def test_import_content_cli_writes_import_env(tmp_path, capsys):
    project = tmp_path / "project"
    (project / "imports" / "site").mkdir(parents=True)
    (project / "imports" / "site" / "index.html").write_text("cli", encoding="utf-8")
    run_dir = project / ".ciu" / "run"
    rc = import_content.main([
        "--project-root", str(project),
        "--import", "imports/site",
        "--webroot", str(project),
        "--run-dir", str(run_dir),
    ])
    assert rc == 0
    assert "imported 1 file(s)" in capsys.readouterr().out
    assert "SOURCED_FROM=imports/site" in (run_dir / "import.env").read_text(encoding="utf-8")
    assert (project / "vol-web-html" / "index.html").read_text(encoding="utf-8") == "cli"


def test_configure_overlay_passes_imported_flag_and_seed_hook_skips_demo_page():
    config = _config(
        public_hosts="alpha.example", canonical="alpha.example", domains="alpha.example"
    )["nginx_mariadb"]
    config["web"]["hostdir"]["html"] = "/physical/nginx-mariadb/vol-web-html"
    base_env = {
        "REPO_ROOT": "/physical/nginx-mariadb",
        "NGINX_MARIADB_DOMAINS": "alpha.example",
        "NGINX_MARIADB_CANONICAL_HOST": "alpha.example",
    }
    context = {
        "nginx_mariadb": config,
        "auto_generated": {"uid": "1003", "docker_gid": "994"},
        "env": base_env,
    }
    imported = yaml.safe_load(_render(CONFIGURE_OVERLAY, context))
    assert imported["services"]["site-configure"]["environment"]["NGINX_MARIADB_IMPORTED"] == ""
    with_import = yaml.safe_load(
        _render(CONFIGURE_OVERLAY, {**context, "env": {**base_env, "NGINX_MARIADB_IMPORTED": "1"}})
    )
    assert with_import["services"]["site-configure"]["environment"]["NGINX_MARIADB_IMPORTED"] == "1"

    hook = (PROJECT / "hooks" / "configure_site.sh").read_text(encoding="utf-8")
    assert 'if [ "${NGINX_MARIADB_IMPORTED:-}" = "1" ]; then' in hook
    assert 'step="imported-content"' in hook
    # Without --import the demo page is still installed.
    assert "cp /nginx-mariadb/templates/site-index.php" in hook


def test_bootstrap_supports_import_and_derived_csp():
    text = (PROJECT / "bootstrap.sh").read_text(encoding="utf-8")
    for needle in (
        "--import", "import.env", "NGINX_MARIADB_CSP", "NGINX_MARIADB_IMPORTED",
        "hooks/content_csp.py", "hooks/import_content.py", "imports/",
        "resolve_docker_gid", "--docker-gid", "derive_csp_env", "export_csp_env",
    ):
        assert needle in text, needle
    usage = text.split("usage_configure() {", 1)[1].split("\nusage_configure_relax() {", 1)[0]
    assert "--import" in usage and "imports/" in usage
    configure_body = text.split("cmd_configure() {", 1)[1].split("\ncmd_configure_relax() {", 1)[0]
    parse_body = _extract_bootstrap_function("parse_configure_args")
    resolve_body = _extract_bootstrap_function("resolve_import_path")
    for needle in (
        "hooks/import_content.py", "import.env", "NGINX_MARIADB_IMPORTED=1",
        "--docker-gid", "derive_csp_env", "export_csp_env",
        'rm -f "$RUN_DIR/import.env"',
        'import_path=$(resolve_import_path "$import_path")',
    ):
        assert needle in configure_body, needle
    assert "only one --import may be given" in parse_body
    assert "configure: --import needs a non-empty path" in parse_body
    assert 'path="$HERE/$path"' in resolve_body
    assert 'chmod 0750 "$RUN_DIR"' in text
    assert 'chmod 1777 "$RUN_DIR"' not in text
    usage = text.split("usage_configure() {", 1)[1].split("\nusage_configure_relax() {", 1)[0]
    assert "at most once per invocation" in re.sub(r"\s+", " ", usage)
    derive_body = text.split("derive_csp_env() {", 1)[1].split("\n}\n", 1)[0]
    assert "hooks/content_csp.py" in derive_body and "--write" in derive_body
    assert "csp.env" in derive_body
    relax_body = text.split("cmd_configure_relax() {", 1)[1].split("\ncmd_up() {", 1)[0]
    assert "export_csp_env" in relax_body
    up_body = text.split("cmd_up() {", 1)[1].split("\ncmd_status() {", 1)[0]
    assert "export_csp_env" in up_body
    status_body = text.split("cmd_status() {", 1)[1]
    for needle in ("csp: derived", "csp: default (none recorded)", "imported:", "import.env"):
        assert needle in status_body, needle


def test_content_csp_shared_classification_contract(tmp_path):
    root = tmp_path / "shared"
    root.mkdir()
    (root / "ext.js").write_text(
        'const preload = "//proto.example.test/a.js";\n'
        'const events = new EventSource("https://events.example.test/sse");\n'
        '$.ajax("https://ajax.example.test/data");\n',
        encoding="utf-8",
    )
    (root / "logo.svg").write_text(
        '<svg><image href="https://svg.example.test/pic.png"/></svg>', encoding="utf-8"
    )
    (root / "emit.php").write_text(
        "<?php\n"
        '$ch = curl_init("https://curlap.example.test/api");\n'
        'curl_setopt($ch, CURLOPT_URL, "https://curlop.example.test/v2");\n'
        "echo '<script src=\"https://cdn2.example.test/app.js\"></script>';\n"
        "?>\n",
        encoding="utf-8",
    )
    (root / "fonts.css").write_text(
        '@font-face { font-family: D; src: url(data:font/woff2;base64,AAAA) format("woff2"); }\n',
        encoding="utf-8",
    )
    (root / "media.html").write_text(
        """<picture>
  <source src="https://srcimg.example.test/pic.png">
  <source src="https://srcvid.example.test/clip.mp4" type="video/mp4">
</picture>
<link as="script" href="https://norel.example.test/app.js">
<link rel="preload" as="script" href="https://preloads.example.test/app.js">
<object data="https://object.example.test/doc.pdf"></object>
<frame src="https://frametag.example.test/view">
<meta property="og:image" content="https://ogmeta.example.test/pic.png">
<a href="javascript:void(0)">x</a>
""",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert "https://proto.example.test" in segments["script-src"]
    assert "https://events.example.test" in segments["connect-src"]
    assert "https://ajax.example.test" in segments["connect-src"]
    assert "https://curlap.example.test" in segments["connect-src"]
    assert "https://curlop.example.test" in segments["connect-src"]
    assert "https://svg.example.test" in segments["img-src"]
    assert "https://ogmeta.example.test" in segments["img-src"]
    assert "https://cdn2.example.test" in segments["script-src"]
    assert "font-src 'self' data:" in segments["font-src"]
    assert "https://srcimg.example.test" in segments["img-src"]
    assert "https://srcvid.example.test" in segments["media-src"]
    assert "https://object.example.test" in segments["frame-src"]
    assert "https://frametag.example.test" in segments["frame-src"]
    assert "https://norel.example.test" not in policy
    assert "https://preloads.example.test" in segments["script-src"]
    assert "'unsafe-inline'" in segments["script-src"]


def test_content_csp_text_only_gating_blocks_data_and_non_tag_urls(tmp_path):
    root = tmp_path / "text-gating"
    root.mkdir()
    (root / "page.json").write_text(
        '{"img":"data:image/png;base64,AAAA","url":"https://json.example.test/a.js"}',
        encoding="utf-8",
    )
    (root / "notes.txt").write_text(
        "data:image/png;base64,AAAA https://plain.example.test/a.png",
        encoding="utf-8",
    )
    (root / "asset.xml").write_text(
        '<feed><img src="https://tagimg.example.test/a.png"/>'
        'https://plainxml.example.test/a.png fetch("https://apiplain.example.test/x")</feed>',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    assert "data:" not in policy
    assert "https://json.example.test" not in policy
    assert "https://plain.example.test" not in policy
    assert "https://plainxml.example.test" not in policy
    assert "https://apiplain.example.test" not in policy
    assert "https://tagimg.example.test" in policy


def test_content_csp_createclient_and_plain_literal(tmp_path):
    (tmp_path / "app.js").write_text(
        'const client = createClient("https://api.example.test", "k");\n'
        "const other = createClient(`https://api2.example.test`, 'k');\n"
        "const plain = 'https://plain.example.test/v1';\n",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(tmp_path))
    segments = {segment.split(" ", 1)[0]: segment for segment in _csp_segments(policy)}
    assert "https://api.example.test" in segments["connect-src"]
    assert "https://api2.example.test" in segments["connect-src"]
    assert "https://plain.example.test" not in policy


def test_import_content_refuses_project_root_itself_and_duplicates_special_conflicts(tmp_path):
    project = tmp_path / "project"
    (project / "imports").mkdir(parents=True)
    webroot = project / "vol-web-html"
    webroot.mkdir()
    (webroot / "keep.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, project, webroot)
    assert "imports/" in str(excinfo.value)

    duplicate = _write_zip(
        project / "imports" / "duplicate.zip",
        [("site/index.html", "one"), ("site/index.html", "two")],
    )
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, duplicate, webroot)
    assert "duplicate zip member" in str(excinfo.value)

    fifo = _write_zip(
        project / "imports" / "fifo.zip",
        [("fifo", (b"x", stat.S_IFIFO | 0o644))],
    )
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, fifo, webroot)
    assert "special zip member" in str(excinfo.value)

    conflict = _write_zip(
        project / "imports" / "conflict.zip",
        [("a", "file"), ("a/b.txt", "nested")],
    )
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, conflict, webroot)
    assert "conflicting zip member" in str(excinfo.value)

    encrypted = _write_zip(
        project / "imports" / "encrypted.zip",
        [("index.html", "secret")],
    )
    data = bytearray(encrypted.read_bytes())
    assert data[:4] == b"PK\x03\x04"
    data[6:8] = (1).to_bytes(2, "little")
    central = data.find(b"PK\x01\x02")
    assert central != -1
    data[central + 8:central + 10] = (1).to_bytes(2, "little")
    encrypted.write_bytes(bytes(data))
    with pytest.raises(ValueError):
        import_content.stage_import(project, encrypted, webroot)
    assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_import_content_cli_refuses_encrypted_zip(tmp_path, capsys):
    project = tmp_path / "project"
    (project / "imports").mkdir(parents=True)
    webroot = project / "vol-web-html"
    webroot.mkdir()
    (webroot / "keep.txt").write_text("keep", encoding="utf-8")
    encrypted = _write_zip(
        project / "imports" / "encrypted.zip",
        [("index.html", "secret")],
    )
    data = bytearray(encrypted.read_bytes())
    data[6:8] = (1).to_bytes(2, "little")
    central = data.find(b"PK\x01\x02")
    data[central + 8:central + 10] = (1).to_bytes(2, "little")
    encrypted.write_bytes(bytes(data))
    assert import_content.main([
        "--project-root", str(project),
        "--import", "imports/encrypted.zip",
        "--webroot", str(webroot),
    ]) == 2
    err = capsys.readouterr().err
    assert "import refused:" in err and "Traceback" not in err
    assert (webroot / "keep.txt").is_file()


def _extract_bootstrap_function(name: str) -> str:
    text = (PROJECT / "bootstrap.sh").read_text(encoding="utf-8")
    marker = f"{name}() {{"
    start = text.index(marker)
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def test_import_content_refuses_in_tree_folder_symlinks(tmp_path):
    for kind in ("file", "dir"):
        project = tmp_path / f"project-{kind}"
        source = project / "imports" / "site"
        (source / "assets").mkdir(parents=True)
        (source / "index.html").write_text("x", encoding="utf-8")
        (source / "assets" / "a.txt").write_text("a", encoding="utf-8")
        if kind == "file":
            (source / "copy.html").symlink_to(source / "index.html")
        else:
            (source / "assets-link").symlink_to(source / "assets")
        webroot = project / "vol-web-html"
        webroot.mkdir()
        (webroot / "keep.txt").write_text("keep", encoding="utf-8")
        with pytest.raises(ValueError) as excinfo:
            import_content.stage_import(project, source, webroot)
        assert "symlink" in str(excinfo.value)
        assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_import_content_refuses_top_level_symlink_source(tmp_path, capsys):
    project = tmp_path / "project"
    real = project / "imports" / "real"
    real.mkdir(parents=True)
    (real / "index.html").write_text("x", encoding="utf-8")
    link = project / "imports" / "link"
    link.symlink_to(real)
    webroot = project / "vol-web-html"
    webroot.mkdir()
    (webroot / "keep.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        import_content.stage_import(project, link, webroot)
    assert "symlink" in str(excinfo.value)
    assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert import_content.main([
        "--project-root", str(project),
        "--import", "imports/link",
        "--webroot", str(webroot),
    ]) == 2
    assert "symlink" in capsys.readouterr().err
    assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"


def _configure_probe_script(tmp_path: Path, functions: tuple[str, ...]):
    here = tmp_path / "here"
    (here / "vol-web-html").mkdir(parents=True)
    (here / "imports" / "x").mkdir(parents=True)
    (here / "imports" / "x" / "index.html").write_text("x", encoding="utf-8")
    run_dir = here / ".ciu" / "nginx-mariadb" / "run"
    run_dir.mkdir(parents=True)
    (run_dir / "init.receipt").write_text("STATUS=ok\nSTEP=seed\n", encoding="utf-8")
    (run_dir / "import.env").write_text("SOURCED_FROM=old\n", encoding="utf-8")
    call_log = tmp_path / "calls.log"
    python_stub = tmp_path / "python-stub.sh"
    python_stub.write_text(
        "#!/bin/sh\n"
        'printf \'%s\\n\' "$*" >> "$CALL_LOG"\n'
        'case "$*" in\n'
        "  *--show*) printf 'canonical: a.example\\nhosts: a.example\\n' ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    os.chmod(python_stub, 0o755)
    ciu_stub = tmp_path / "ciu-stub.sh"
    ciu_stub.write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$CALL_LOG\"\nexit 0\n",
        encoding="utf-8",
    )
    os.chmod(ciu_stub, 0o755)
    script = tmp_path / "configure-probe.sh"
    script.write_text(
        "\n".join(_extract_bootstrap_function(name) for name in functions)
        + """
die() { printf 'nginx-mariadb: %s\\n' "$*" >&2; exit 2; }
say() { :; }
usage_configure() { :; }
ensure_state_dir() { :; }
ensure_php_image() { :; }
resolve_docker_gid() { :; }
derive_csp_env() { :; }
export_profile_env() { :; }
export_csp_env() { :; }
run_mode() { :; }
""",
        encoding="utf-8",
    )
    return here, run_dir, call_log, python_stub, ciu_stub, script


def _run_configure_probe(tmp_path: Path, args: list[str]):
    here, run_dir, call_log, python_stub, ciu_stub, script = _configure_probe_script(
        tmp_path,
        ("parse_configure_args", "resolve_import_path", "receipt_value", "receipt_field", "cmd_configure"),
    )
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    env = {"PATH": os.environ["PATH"], "CALL_LOG": str(call_log)}
    result = subprocess.run(
        [
            "bash", "-c",
            'set -euo pipefail; HERE=$1; RUN_DIR=$2; HELPER=$3; '
            'NGINX_MARIADB_PYTHON=$4; NGINX_MARIADB_CIU=$5; '
            'NGINX_MARIADB_CONFIGURE_TIMEOUT=10; . "$6"; shift 6; cmd_configure "$@"',
            "bash", str(here), str(run_dir), str(here / "hooks" / "domain_set.py"),
            str(python_stub), str(ciu_stub), str(script), *args,
        ],
        cwd=str(cwd), env=env, capture_output=True, text=True, check=False,
    )
    return result, run_dir, call_log, here


def test_configure_arguments_and_import_env_behaviour(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    result, _run_dir, _log, _here = _run_configure_probe(
        empty, ["--domain", "a.example", "--import", ""]
    )
    assert result.returncode == 2
    assert "configure: --import needs a non-empty path" in result.stderr

    empty_flag = tmp_path / "empty-flag"
    empty_flag.mkdir()
    result, _run_dir, _log, _here = _run_configure_probe(
        empty_flag, ["--domain", "a.example", "--import="]
    )
    assert result.returncode == 2
    assert "configure: --import needs a non-empty path" in result.stderr

    duplicate = tmp_path / "duplicate"
    duplicate.mkdir()
    result, _run_dir, _log, _here = _run_configure_probe(
        duplicate,
        ["--domain", "a.example", "--import", "imports/x", "--import", "imports/y"],
    )
    assert result.returncode == 2
    assert "only one --import may be given" in result.stderr

    stale = tmp_path / "stale"
    stale.mkdir()
    result, run_dir, call_log, _here = _run_configure_probe(stale, ["--domain", "a.example"])
    assert result.returncode == 0, result.stderr
    assert not (run_dir / "import.env").exists(), "plain configure removes stale import.env"
    assert "up --dir" in call_log.read_text(encoding="utf-8")

    relative = tmp_path / "relative"
    relative.mkdir()
    result, _run_dir, call_log, here = _run_configure_probe(
        relative, ["--domain", "a.example", "--import", "imports/x"]
    )
    assert result.returncode == 0, result.stderr
    assert f"--import {here / 'imports' / 'x'}" in call_log.read_text(encoding="utf-8"), (
        "relative --import resolves under HERE, not the caller CWD"
    )


def test_resolve_docker_gid_precedence_validation_and_empty_array(tmp_path):
    here = tmp_path / "here"
    here.mkdir()
    script = tmp_path / "resolve.sh"
    script.write_text(_extract_bootstrap_function("resolve_docker_gid"), encoding="utf-8")

    def run(env_vars, files):
        for child in here.iterdir():
            child.unlink()
        for name, content in files.items():
            (here / name).write_text(content, encoding="utf-8")
        env = {"PATH": os.environ["PATH"]}
        env.update(env_vars)
        return subprocess.run(
            [
                "bash", "-c",
                'set -euo pipefail; HERE=$1; . "$2"; resolve_docker_gid',
                "bash", str(here), str(script),
            ],
            env=env, capture_output=True, text=True, check=False,
        )

    generated = {"ciu.instance.generated.toml": 'docker_gid = "994"\n'}
    global_both = {"ciu.global.toml": 'CONTAINER_GID = "666"\nDOCKER_GID = "777"\n'}
    result = run({"DOCKER_GID": "111", "CONTAINER_GID": "112"}, {**generated, **global_both})
    assert result.returncode == 0 and result.stdout == "111"
    result = run({"CONTAINER_GID": "112"}, {**generated, **global_both})
    assert result.returncode == 0 and result.stdout == "112"
    result = run({}, {**generated, **global_both})
    assert result.returncode == 0 and result.stdout == "994"
    result = run({}, global_both)
    assert result.returncode == 0 and result.stdout == "777"
    result = run({}, {"ciu.global.toml": 'CONTAINER_GID = "666"\n'})
    assert result.returncode == 0 and result.stdout == "666"
    result = run({"DOCKER_GID": "not-a-number"}, {**generated, **global_both})
    assert result.returncode == 0 and result.stdout == ""
    result = run({}, {"ciu.instance.generated.toml": 'docker_gid = "oops"\n'})
    assert result.returncode == 0 and result.stdout == ""
    empty = subprocess.run(
        ["bash", "-c", 'set -euo pipefail; gid_args=(); printf "[%s]" "${gid_args[@]}"'],
        capture_output=True, text=True, check=False,
    )
    assert empty.returncode == 0 and empty.stdout == "[]"


def test_docs_cover_import_and_derived_csp_and_no_old_origin():
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    security = (PROJECT / "docs" / "SECURITY.md").read_text(encoding="utf-8")
    flat_readme = re.sub(r"\s+", " ", readme)
    for needle in (
        "configure --import PATH",
        "content_csp.py",
        "derived",
        "object-src 'none'",
        "scripts/httpdocs-relink",
    ):
        assert needle in flat_readme, needle
    assert "derived" in install.lower()
    assert "derived" in security.lower()
    assert "object-src 'none'" in re.sub(r"\s+", " ", security)
    assert "configure" in install and "strict" in install.lower()
    for path in DOC_FILES:
        body = path.read_text(encoding="utf-8")
        for origin in _OLD_ORIGINS:
            assert origin not in body, f"{origin} in {path.name}"
