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
    r"(?<![A-Za-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:de|com|net|org|io|test|example)\b"
)
_ALLOWED_DOMAIN_SUFFIXES = (".example", ".test")
# Image-registry host names, not site identities: `docker.io/library/nginx` is
# an image reference the versions record names, never a domain this stack serves.
_REGISTRY_HOSTS = frozenset({"docker.io"})
# Third-party origins named in the relax profile's CSP (CDNs, maps, video,
# widgets, the site's external app/integration hosts). These are external APIs
# the site loads from, not site identities this stack serves; the concrete
# site's own domains stay operator-supplied. Test fixtures use only `.example`.
_THIRD_PARTY_HOSTS = frozenset({
    "cdn.jsdelivr.net",
    "cdnjs.cloudflare.com",
    "widgets.yolawo.de",
    "maps.googleapis.com",
    "maps.google.com",
    "www.youtube.com",
    "www.instagram.com",
    "app.getinsign.de",
    "daten.verwaltungsportal.de",
    "daten2.verwaltungsportal.de",
    "fotos.verwaltungsportal.de",
    "www.google.com",
})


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
            if token.lower() in _REGISTRY_HOSTS or token.lower() in _THIRD_PARTY_HOSTS:
                continue
            findings.append(f"{path.name}:{token}")
    assert findings == [], "a concrete domain is committed: " + ", ".join(findings)


_RENDER_ENV = lambda: jinja2.Environment(  # noqa: E731
    undefined=jinja2.StrictUndefined, keep_trailing_newline=True
)


def _render(path: Path, context: dict[str, Any]) -> str:
    return _RENDER_ENV().from_string(path.read_text(encoding="utf-8")).render(**context)


def _env(public_fqdn: str, public_hosts: str, *, relax: bool, canonical: str, domains: str) -> dict[str, str]:
    env = {"PUBLIC_FQDN": public_fqdn, "NGINX_MARIADB_PUBLIC_HOSTS": public_hosts}
    if relax:
        env["NGINX_MARIADB_RELAX"] = "1"
    if canonical:
        env["NGINX_MARIADB_CANONICAL_HOST"] = canonical
    if domains:
        env["NGINX_MARIADB_DOMAINS"] = domains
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
) -> str:
    config = _config(public_hosts=hosts, relax=relax, canonical=canonical, domains=hosts)["nginx_mariadb"]
    env = _env("example.test", hosts, relax=relax, canonical=canonical, domains=hosts)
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
    # Relaxed CSP pieces plus the strict security headers.
    assert "script-src 'self' 'unsafe-inline'" in text
    assert "https://*.supabase.co" in text
    assert "wss://*.supabase.co" in text
    assert "https://cdn.jsdelivr.net" in text
    assert "https://cdnjs.cloudflare.com" in text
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
        match.group(0)
        for match in _DOMAIN_LITERAL.finditer(text)
        if not match.group(0).endswith(_ALLOWED_DOMAIN_SUFFIXES)
    }
    assert tokens <= _THIRD_PARTY_HOSTS, sorted(tokens - _THIRD_PARTY_HOSTS)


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
