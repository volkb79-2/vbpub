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
BOOTSTRAP = PROJECT / "bootstrap.sh"
HOOKS = tuple(path for path in sorted((PROJECT / "hooks").iterdir()) if path.is_file())
TEMPLATES = tuple(path for path in sorted((PROJECT / "templates").iterdir()) if path.is_file())
APACHE_SITE = PROJECT / "templates" / "apache-site.conf.j2"
HEALTHZ_TEMPLATE = PROJECT / "templates" / "healthz.txt.j2"
WEB_DOCKERFILE = PROJECT / "web" / "Dockerfile"
WEB_MODULE = PROJECT / "web" / "mod_forwarded_ssl.c"
PHP_DOCKERFILE = PROJECT / "php" / "Dockerfile"
PHP_INI = PROJECT / "php" / "zz-site.ini"
DESIGN_DOC = PROJECT / "docs" / "DESIGN.md"
VERSIONS_RECORD = PROJECT / "versions" / "oci-images.json"
TRACKED_TEMPLATES = (
    COMPOSE, DEFAULTS, GLOBAL, INIT_OVERLAY, CONFIGURE_OVERLAY, BOOTSTRAP_ENV, BOOTSTRAP,
    WEB_DOCKERFILE, WEB_MODULE, PHP_DOCKERFILE, PHP_INI,
) + HOOKS + TEMPLATES
# Docs are scanned for committed site domains too: a concrete site identity in
# a markdown example is as leaked as one in a template.
DOC_FILES = (PROJECT / "README.md",) + tuple(sorted((PROJECT / "docs").glob("*.md")))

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
# Image-registry host names, not site identities: `docker.io/library/httpd` is
# an image reference the versions record names, never a domain this stack serves.
_REGISTRY_HOSTS = frozenset({"docker.io"})
# The external origins an earlier committed CSP named, assembled from fragments
# so no literal third-party origin is committed in the test itself. None of
# these may appear in the template, a rendered default policy or any doc.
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
# Distinctive labels of the old origins: a suffix table assembled from these
# fragments in a tracked scanner hook must not reappear.
_OLD_ORIGIN_MARKERS = (
    "jsdelivr", "cloudflare", "yolawo", "googleapis", "google", "youtube",
    "instagram", "getinsign", "verwaltungsportal", "supabase",
)
FIXTURES = PROJECT / "tests" / "fixtures"
# The raw-content download host named in docs/INSTALL.md's installer fetch
# command; documentation infrastructure, not a site identity.
_TOOLING_HOSTS = frozenset({"raw.githubusercontent.com"})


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
    # fixture as easily as in a template. The hooks are scanned explicitly as
    # well: a domain/fragment there would leak into the shipped scanner.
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
    assert _domain_findings("docker.io/library/httpd raw.githubusercontent.com/x/y") == []


_RENDER_ENV = lambda: jinja2.Environment(  # noqa: E731
    undefined=jinja2.StrictUndefined, keep_trailing_newline=True
)


def _render(path: Path, context: dict[str, Any]) -> str:
    return _RENDER_ENV().from_string(path.read_text(encoding="utf-8")).render(**context)


def _env(public_fqdn: str, public_hosts: str) -> dict[str, str]:
    return {"PUBLIC_FQDN": public_fqdn, "APACHE_MARIADB_PUBLIC_HOSTS": public_hosts}


def _config(
    public_fqdn: str = "example.test",
    public_hosts: str = "",
) -> dict[str, Any]:
    return tomllib.loads(_render(DEFAULTS, {"env": _env(public_fqdn, public_hosts)}))


def _compose(
    *,
    public_hosts: str = "",
    mode: str = "normal",
    container_prefix: str = "apache-mariadb-test",
    uid: str = "1003",
) -> dict[str, Any]:
    config = _config(public_hosts=public_hosts)["apache_mariadb"]
    config["container_prefix"] = container_prefix
    config["web"]["hostdir"]["html"] = "/physical/apache-mariadb/vol-web-html"
    context = {
        "apache_mariadb": config,
        "auto_generated": {"uid": uid, "gid": "994", "docker_gid": "994"},
        "ciu": {"mode": {"name": mode, "repeat": "allow"}},
        "env": _env("example.test", public_hosts),
    }
    return yaml.safe_load(_render(COMPOSE, context))


def _render_apache(*, extra: dict[str, Any] | None = None) -> str:
    context: dict[str, Any] = {}
    if extra:
        context.update(extra)
    return _render(APACHE_SITE, context)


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
        k.endswith("-web.loadbalancer.server.port") and v == str(_config()["apache_mariadb"]["web"]["port"])
        for k, v in labels.items()
    )
    # A router-level tls/certresolver label REPLACES the entrypoint default and
    # drops the resolvers; it must never appear.
    assert not any(".tls" in k or "certresolver" in v.lower() for k, v in labels.items())


def test_router_and_service_names_are_per_instance():
    first = _compose(container_prefix="apache-mariadb-aaa")["services"]["web"]["labels"]
    second = _compose(container_prefix="apache-mariadb-bbb")["services"]["web"]["labels"]
    assert "traefik.http.routers.apache-mariadb-aaa-web.rule" in first
    assert "traefik.http.routers.apache-mariadb-bbb-web.rule" in second

    def instance_names(labels: dict[str, str]) -> set[str]:
        names = set()
        for key in labels:
            for marker in (".routers.", ".services."):
                if marker in key:
                    names.add(key.split(marker, 1)[1].split(".", 1)[0])
        return names

    assert instance_names(first) == {"apache-mariadb-aaa-web"}
    assert instance_names(second) == {"apache-mariadb-bbb-web"}
    assert not instance_names(first) & instance_names(second)


def test_fallback_host_used_without_configured_set():
    labels = _compose(public_hosts="")["services"]["web"]["labels"]
    assert _host_rule(labels) == "Host(`apache-mariadb.example.test`)"


def test_init_and_configure_publish_nothing():
    for mode in ("init", "configure"):
        compose = _compose(public_hosts="alpha.example", mode=mode)
        labels = compose["services"]["web"].get("labels", {})
        assert labels == {}, f"mode {mode} must carry no traefik label"
        edge_services = [
            n for n, s in compose["services"].items() if "ingress_public" in set(s.get("networks", []))
        ]
        assert edge_services == [], f"mode {mode} must not join ingress_public"
        assert compose["services"]["web"]["networks"] == ["private"]
        assert compose["services"]["php"]["networks"] == ["private", "egress"]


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
    assert networks["private"]["driver"] == "bridge"
    assert networks["egress"] == {"driver": "bridge"}
    assert "internal" not in networks["egress"]
    assert networks["ingress_public"]["external"] is True
    assert networks["ingress_public"]["name"] == "ingress_public"


def test_webroot_hostdir_is_the_physical_path_and_web_is_read_only_php_rw():
    compose = _compose()
    assert compose["services"]["web"]["volumes"] == [
        "/physical/apache-mariadb/vol-web-html:/var/www/html:ro"
    ]
    assert compose["services"]["php"]["volumes"] == [
        "/physical/apache-mariadb/vol-web-html:/var/www/html:rw"
    ]


def test_web_runs_as_www_data_read_only_without_capabilities_or_cap_add():
    for uid in ("1003", "0"):
        web = _compose(uid=uid)["services"]["web"]
        assert web["user"] == "www-data:994", uid
        assert "cap_add" not in web, uid
        assert web["cap_drop"] == ["ALL"]
        assert web["read_only"] is True
        assert web["security_opt"] == ["no-new-privileges:true"]
        assert web["tmpfs"] == ["/tmp:size=16M,mode=1777"]
        # The official httpd image has no Entrypoint (its CMD is
        # `httpd-foreground`), and compose `command:` REPLACES CMD: the
        # script name must be the first element or docker execs `-f`.
        assert web["command"] == ["httpd-foreground", "-f", "/etc/apache2/httpd.conf"]
        # Derived form (the structural invariant behind the literal above):
        # element 0 is a program name, never a flag, and the -f argument is
        # the config file path this stack renders.
        command = web["command"]
        assert not command[0].startswith("-"), command
        target = _config()["apache_mariadb"]["web"]["configfile"]["httpd"]["target"]
        assert command[command.index("-f") + 1] == target, command
        assert web["healthcheck"]["test"] == [
            "CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"
        ]
        php = _compose(uid=uid)["services"]["php"]
        assert php["user"] == "www-data:994"
        assert php["cap_drop"] == ["ALL"] and "cap_add" not in php
        assert php["read_only"] is True
        assert php["networks"] == ["private", "egress"]


def test_mode_overlays_never_name_the_built_images():
    # CIU-117 scopes project-built images in the base render only; an overlay
    # naming a built image would run the unscoped tag.
    for overlay in (INIT_OVERLAY, CONFIGURE_OVERLAY):
        text = overlay.read_text(encoding="utf-8")
        assert "apache_mariadb.php.image" not in text, overlay.name
        assert "apache_mariadb.web.image" not in text, overlay.name
        assert "apache-mariadb-php" not in text, overlay.name
        assert "apache-mariadb-web" not in text, overlay.name
        assert "image: {{ apache_mariadb.db.image }}" in text, overlay.name


def test_php_image_installs_pdo_mysql_into_the_official_base():
    text = PHP_DOCKERFILE.read_text(encoding="utf-8")
    assert "docker-php-ext-install" in text and "pdo_mysql" in text


def test_defaults_declare_the_stack_root_key_pins_and_configfiles():
    text = DEFAULTS.read_text(encoding="utf-8")
    config = _config()["apache_mariadb"]
    assert config["name"] == "apache_mariadb"
    # The web image is the locally built one (web/Dockerfile adds
    # mod_forwarded_ssl); the raw pinned httpd base lacks the module and fails
    # at httpd start with "Cannot load .../mod_forwarded_ssl.so".
    assert config["web"]["image"] == "apache-mariadb-web:v1"
    # Derived form: what compose renders for `web` IS what bootstrap.sh
    # ensures is built. bootstrap.env is the source; a local override wins.
    bootstrap_env_text = BOOTSTRAP_ENV.read_text(encoding="utf-8")
    built_web = re.search(
        r"^\s*:\s*\"\$\{APACHE_MARIADB_WEB_IMAGE:=([^}]+)\}\"", bootstrap_env_text, re.M
    )
    assert built_web is not None, "bootstrap.env must assign the web image tag"
    assert config["web"]["image"] == built_web.group(1)
    rendered = _compose()["services"]["web"]["image"]
    assert rendered == config["web"]["image"]
    assert rendered == built_web.group(1)
    ensure = BOOTSTRAP.read_text(encoding="utf-8").split("ensure_web_image() {", 1)[1]
    ensure = ensure.split("\n}\n", 1)[0]
    assert '"$APACHE_MARIADB_WEB_IMAGE"' in ensure
    assert config["web"]["port"] == 8080
    assert config["php"]["image"] == "apache-mariadb-php:v1"
    assert config["web"]["hostdir"] == {"html": ""}
    assert config["web"]["configfile"]["httpd"] == {
        "template": "templates/apache-site.conf.j2",
        "target": "/etc/apache2/httpd.conf",
        "mode": "0444",
    }
    assert config["web"]["configfile"]["healthz"] == {
        "template": "templates/healthz.txt.j2",
        "target": "/etc/apache2/healthz.txt",
        "mode": "0444",
    }
    # ONE profile: no relax env flag in the defaults or the compose template.
    for path in (DEFAULTS, COMPOSE):
        body = path.read_text(encoding="utf-8")
        assert "RELAX" not in body, path.name
        assert "relax.env" not in body, path.name
        assert "NGINX_MARIADB" not in body, path.name


def test_helpers_describe_the_image_and_configfile_they_depend_on():
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    defaults = DEFAULTS.read_text(encoding="utf-8")
    assert "/usr/share/nginx/html" not in readme
    assert "/usr/share/nginx/html" not in defaults
    assert "run the same php image" not in defaults
    site = APACHE_SITE.read_text(encoding="utf-8")
    assert 'DocumentRoot "/var/www/html"' in site
    assert 'SetHandler "proxy:fcgi://php:9000"' in site
    assert "AllowOverride All" in site


def test_image_pins_match_the_cmru_versions_record():
    record = json.loads(VERSIONS_RECORD.read_text(encoding="utf-8"))
    targets = record["targets"]
    config = _config()["apache_mariadb"]

    def pinned(target: str) -> str:
        row = targets[target]
        image = row["image"].removeprefix("docker.io/library/")
        return f"{image}:{row['tag']}@{row['digest']}"

    assert config["web"]["image"] == "apache-mariadb-web:v1"
    web_dockerfile = WEB_DOCKERFILE.read_text(encoding="utf-8")
    assert f"FROM {pinned('oci.httpd')} " in web_dockerfile
    assert config["db"]["image"] == pinned("oci.mariadb")
    php_row = targets["oci.php-fpm"]
    dockerfile = PHP_DOCKERFILE.read_text(encoding="utf-8")
    assert f"FROM php:{php_row['tag']}@{php_row['digest']}" in dockerfile
    assert config["php"]["image"] == "apache-mariadb-php:v1"


def test_versions_record_is_not_stale_against_constraints():
    cmru = tomllib.loads((PROJECT / "cmru.toml").read_text(encoding="utf-8"))
    record = json.loads(VERSIONS_RECORD.read_text(encoding="utf-8"))
    assert set(record["targets"]) == {"oci.httpd", "oci.mariadb", "oci.php-fpm"}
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
    bad["apache_mariadb"]["public_host"] = "https://bad.example/"
    assert validate_config(bad, None)
    bad_hosts = _config()
    bad_hosts["apache_mariadb"]["public_hosts"] = "bad.example:443"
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
        'project_name = "apache-mariadb"',
    ):
        assert needle in text, needle
    rendered = _render(GLOBAL, {"env": {"CGROUP_PARENT_DEV_BACKGROUND": "dev-background.slice"}})
    assert "$CGROUP_PARENT_DEV_BACKGROUND" in rendered  # substituted at ciu time


def test_bootstrap_env_carries_no_domain():
    text = BOOTSTRAP_ENV.read_text(encoding="utf-8")
    assert not _DOMAIN_LITERAL.search(text)


def test_hostdir_declaration_names_the_html_purpose():
    config = _config()["apache_mariadb"]
    assert config["web"]["hostdir"] == {"html": ""}
    assert "seed" not in config["web"]["hostdir"]


def test_apache_template_has_the_probed_directives_and_headers():
    text = _render_apache()
    for needle in (
        'ServerRoot "/usr/local/apache2"',
        "Listen 8080",
        'DocumentRoot "/var/www/html"',
        "DirectoryIndex index.html index.php",
        "AccessFileName .htaccess",
        "AllowOverride All",
        "Alias /healthz /etc/apache2/healthz.txt",
        '<Directory "/etc/apache2">',
        '<Directory "/var/www/html/uploads">',
        'Require all denied',
        'SetHandler "proxy:fcgi://php:9000"',
        "PidFile /tmp/httpd.pid",
        "DefaultRuntimeDir /tmp",
        "Mutex default:/tmp",
        "LoadModule forwarded_ssl_module /usr/local/lib/apache2/mod_forwarded_ssl.so",
        'Header always set X-Content-Type-Options "nosniff"',
        'Header always set X-Frame-Options "DENY"',
        'Header always set Referrer-Policy "no-referrer"',
        'Header always set X-Permitted-Cross-Domain-Policies "none"',
        "Header always set Content-Security-Policy \"",
        "Header always unset X-Powered-By",
        "RequestHeader unset Proxy early",
    ):
        assert needle in text, needle
    # Server-level dotfile denial.
    assert 'RewriteRule "(^|/)\\.(?!well-known)" - [F]' in text
    # Uploads FilesMatch denies script extensions.
    assert '<FilesMatch "(?i)\\.(php[0-9]?|phtml|phar|pl|py|cgi|sh)$">' in text
    # The generic strict default CSP when no derived value is configured, and
    # no origin from the old committed CSP anywhere in the render or template.
    strict = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    assert f'Header always set Content-Security-Policy "{strict}"' in text
    assert strict.endswith(CSP_FIXED_TAIL)
    for origin in _OLD_ORIGINS:
        assert origin not in text, origin
        assert origin not in APACHE_SITE.read_text(encoding="utf-8"), origin
    # No User/Group directives, no second Listen, no concrete site domain.
    assert not re.search(r"(?m)^\s*User\s", text), "httpd.conf must not set User"
    assert not re.search(r"(?m)^\s*Group\s", text), "httpd.conf must not set Group"
    listens = [line.strip() for line in text.splitlines() if line.strip().startswith("Listen")]
    assert listens == ["Listen 8080"], listens
    tokens = {
        match.group(0).rstrip(".")
        for match in _DOMAIN_LITERAL.finditer(text)
        if not _bare_domain_token(match.group(0)).endswith(_ALLOWED_DOMAIN_SUFFIXES)
        and _bare_domain_token(match.group(0)) not in _REGISTRY_HOSTS | _TOOLING_HOSTS
    }
    assert tokens == set(), sorted(tokens)


def test_healthz_template_is_plain_ok():
    assert HEALTHZ_TEMPLATE.read_text(encoding="utf-8") == "ok\n"


def test_web_dockerfile_builds_mod_forwarded_ssl_in_both_stages_from_the_pin():
    text = WEB_DOCKERFILE.read_text(encoding="utf-8")
    row = json.loads(VERSIONS_RECORD.read_text(encoding="utf-8"))["targets"]["oci.httpd"]
    base = f"FROM httpd:{row['tag']}@{row['digest']}"
    assert base == (
        "FROM httpd:2.4.72-alpine@sha256:"
        "5f1037c652aeef1cba075073b478cccb3427c3926acf939f838f3eba33425b34"
    ), base
    assert text.count(base) == 2, text
    for needle in (
        "AS build",
        "COPY web/mod_forwarded_ssl.c /src/mod_forwarded_ssl.c",
        ".build-deps",
        "apr-dev",
        "apr-util-dev",
        "gcc",
        "musl-dev",
        "apk del .build-deps",
        "apxs -c mod_forwarded_ssl.c",
        "COPY --from=build /out/mod_forwarded_ssl.so /usr/local/lib/apache2/mod_forwarded_ssl.so",
    ):
        assert needle in text, needle
    # The build stage must COPY the source before the RUN that reads it.
    assert text.index("COPY web/mod_forwarded_ssl.c") < text.index("apxs -c mod_forwarded_ssl.c")
    # Derived form: the path the rendered httpd.conf LoadModule's must be the
    # path the runtime stage copies the built .so to.
    load = re.search(
        r"^\s*LoadModule forwarded_ssl_module\s+(\S+)\s*$", _render_apache(), re.M
    )
    assert load is not None, "httpd.conf must load mod_forwarded_ssl"
    assert f" /out/mod_forwarded_ssl.so {load.group(1)}" in text, load.group(1)
    module = WEB_MODULE.read_text(encoding="utf-8")
    for needle in (
        "ap_hook_post_read_request",
        "ap_hook_ssl_conn_is_ssl",
        "X-Forwarded-Proto",
        "apr_strnatcasecmp",
        "forwarded-ssl",
    ):
        assert needle in module, needle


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


def test_bootstrap_builds_both_images_and_has_no_relax_profile():
    text = BOOTSTRAP.read_text(encoding="utf-8")
    for needle in (
        "init)",
        "configure)",
        "up)",
        "status)",
        "APACHE_MARIADB_WEB_IMAGE",
        "ensure_web_image",
        "ensure_php_image",
        "web/Dockerfile",
        "php/Dockerfile",
    ):
        assert needle in text, needle
    for forbidden in ("configure-relax", "relax.env", "NGINX_MARIADB_RELAX", "export_profile_env", "--off"):
        assert forbidden not in text, forbidden
    # Both images are ensured in run_mode and cmd_up, and cmd_up re-exports the
    # recorded domain set (including the canonical host).
    run_body = text.split("run_mode() {", 1)[1].split("\ncmd_init() {", 1)[0]
    assert "ensure_state_dir" in run_body
    assert run_body.index("ensure_state_dir") < run_body.index("ensure_web_image")
    assert "ensure_php_image" in run_body
    up_body = text.split("cmd_up() {", 1)[1].split("\ncmd_status() {", 1)[0]
    for needle in (
        "ensure_web_image",
        "ensure_php_image",
        "export APACHE_MARIADB_PUBLIC_HOSTS",
        "export APACHE_MARIADB_CANONICAL_HOST",
        "export APACHE_MARIADB_DOMAINS",
    ):
        assert needle in up_body, needle
    env_text = BOOTSTRAP_ENV.read_text(encoding="utf-8")
    for needle in (
        "APACHE_MARIADB_CIU",
        "APACHE_MARIADB_PYTHON",
        "APACHE_MARIADB_DOCKER",
        "APACHE_MARIADB_WEB_IMAGE:=apache-mariadb-web:v1",
        "APACHE_MARIADB_PHP_IMAGE:=apache-mariadb-php:v1",
    ):
        assert needle in env_text, needle


def test_design_record_names_the_module_problem_and_rejected_alternatives():
    assert DESIGN_DOC.is_file()
    text = DESIGN_DOC.read_text(encoding="utf-8")
    for needle in (
        "mod_forwarded_ssl",
        "X-Forwarded-Proto",
        "%{HTTPS}",
        "ap_ssl_conn_is_ssl",
        "RewriteCond",
        "HTTP:X-Forwarded-Proto",
        "serversTransport",
        "serverstransport",
        "AllowOverride All",
        "php:apache",
    ):
        assert needle in text, needle
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    assert "docs/DESIGN.md" in readme
    assert "docs/SECURITY.md" in readme


STRICT_DEFAULT_CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
CSP_FIXED_TAIL = (
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)


def _render_configure_overlay(env_extra: dict[str, str] | None = None) -> dict[str, Any]:
    config = _config(public_hosts="alpha.example")["apache_mariadb"]
    config["container_prefix"] = "apache-mariadb-test"
    config["web"]["hostdir"]["html"] = "/physical/apache-mariadb/vol-web-html"
    env = _env("example.test", "alpha.example")
    env["REPO_ROOT"] = "/physical/apache-mariadb"
    if env_extra:
        env.update(env_extra)
    context = {
        "apache_mariadb": config,
        "auto_generated": {"uid": "1003", "gid": "994", "docker_gid": "994"},
        "ciu": {"mode": {"name": "configure", "repeat": "allow"}},
        "env": env,
    }
    rendered = yaml.safe_load(_render(CONFIGURE_OVERLAY, context))
    return rendered["services"]["site-configure"]["environment"]


def _parse_policy(policy: str) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for chunk in policy.split(";"):
        bits = chunk.strip().split()
        assert bits, f"empty directive chunk in {policy!r}"
        result[bits[0]] = bits[1:]
    return result


def test_apache_template_renders_the_derived_csp_unchanged_and_strict_default():
    derived = (
        "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.example.test; "
        "style-src 'self'; img-src 'self' https://img.example.test; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    rendered = _render_apache(extra={"env": {"APACHE_MARIADB_CSP": derived}})
    assert f'Header always set Content-Security-Policy "{derived}"' in rendered
    for extra in (None, {"env": {}}, {"env": {"APACHE_MARIADB_CSP": ""}}):
        strict_render = _render_apache(extra=extra)
        assert f'Header always set Content-Security-Policy "{STRICT_DEFAULT_CSP}"' in strict_render
    assert STRICT_DEFAULT_CSP.endswith(CSP_FIXED_TAIL)
    # The template itself names no CSP origin beyond the generic default.
    template_text = APACHE_SITE.read_text(encoding="utf-8")
    assert "APACHE_MARIADB_CSP" in template_text


def test_content_csp_classifies_origins_by_context_and_excludes_own_host():
    findings = content_csp.scan(FIXTURES / "content", own_hosts=["site.example.test"])
    policy = content_csp.policy_from(findings)
    assert policy.startswith("default-src 'self'")
    assert policy.endswith(CSP_FIXED_TAIL)
    directives = _parse_policy(policy)

    assert directives["script-src"] == [
        "'self'", "'unsafe-inline'", "https://*.cdn.example.test",
        "https://scripts.example.test",
    ], directives["script-src"]
    assert "loader-host.example.test" not in policy
    assert directives["style-src"] == [
        "'self'", "'unsafe-inline'", "https://css.example.test",
        "https://css2.example.test", "https://reset.example.test",
    ], directives["style-src"]
    for origin in (
        "https://img.example.test", "https://icons.example.test",
    ):
        assert origin in directives["img-src"], origin
    assert "https://site.example.test" not in policy
    assert directives["font-src"] == [
        "'self'", "https://fonts.example.test",
    ], directives["font-src"]
    assert directives["frame-src"] == [
        "'self'", "https://frame.example.test", "https://object.example.test",
    ], directives["frame-src"]
    for origin in (
        "https://api.example.test", "https://*.api.example.test",
        "https://phpapi.example.test", "https://phpapi2.example.test",
        "ws://plain.example.test", "wss://socket.example.test",
    ):
        assert origin in directives["connect-src"], origin
    assert directives["media-src"] == [
        "'self'", "https://media.example.test",
    ], directives["media-src"]

    # Protocol-relative URLs are https; default ports drop, custom ports stay;
    # data/relative URLs are not origins; a wildcard stays only when present.
    assert content_csp.origin_of("//host.example.test/x") == "https://host.example.test"
    assert content_csp.origin_of("https://*.api.example.test/x") == "https://*.api.example.test"
    assert content_csp.origin_of("https://host.example.test:443/x") == "https://host.example.test"
    assert content_csp.origin_of("http://host.example.test:8080/x") == "http://host.example.test:8080"
    assert content_csp.origin_of("data:image/png;base64,AA") is None
    assert content_csp.origin_of("/relative/path") is None
    assert content_csp.origin_of("https://host.example.test.ogg") == "https://host.example.test.ogg"


def test_content_csp_omits_directives_when_only_self_and_inline_is_content_driven():
    static_policy = content_csp.policy_from(content_csp.scan(FIXTURES / "static"))
    static_dirs = _parse_policy(static_policy)
    assert "script-src" not in static_dirs, "no inline script means no script-src at all"
    assert "style-src" not in static_dirs, "no inline style means no style-src at all"
    assert "'unsafe-inline'" not in static_policy
    assert static_dirs["img-src"] == ["'self'", "https://img.example.test"]
    assert static_policy.endswith(CSP_FIXED_TAIL)

    inline_policy = content_csp.policy_from(content_csp.scan(FIXTURES / "inline"))
    inline_dirs = _parse_policy(inline_policy)
    assert "'unsafe-inline'" in inline_dirs["script-src"]
    assert "'unsafe-inline'" in inline_dirs["style-src"]
    assert "img-src" not in inline_dirs
    assert inline_policy.endswith(CSP_FIXED_TAIL)


def test_content_csp_data_uri_rules():
    findings = content_csp.scan(FIXTURES / "data")
    policy = content_csp.policy_from(findings)
    directives = _parse_policy(policy)
    assert directives["img-src"] == ["'self'", "data:"]
    assert directives["font-src"] == ["'self'", "data:"]
    assert findings.data_img and findings.data_font
    # data: is content-driven, not unconditional in the generated policy.
    empty_policy = content_csp.policy_from(content_csp.Findings())
    assert empty_policy == "default-src 'self'; " + CSP_FIXED_TAIL
    assert "data:" not in empty_policy


def test_content_csp_excludes_own_hosts_from_own_hosts_and_domains():
    by_host = content_csp.policy_from(
        content_csp.scan(FIXTURES / "static", own_hosts=["img.example.test"])
    )
    assert "img-src" not in _parse_policy(by_host)
    assert "img.example.test" not in by_host

    by_domains = content_csp.policy_from(
        content_csp.scan(FIXTURES / "content", domains="www.site.example.test site.example.test")
    )
    assert "site.example.test" not in by_domains
    assert "https://img.example.test" in by_domains


def test_content_csp_createclient_call_is_connect_src_and_plain_literal_ignored(tmp_path):
    (tmp_path / "app.js").write_text(
        'const client = createClient("https://api.example.test", "k");\n'
        "const other = createClient(`https://api2.example.test`, 'k');\n"
        "const plain = 'https://plain.example.test/v1';\n",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(tmp_path))
    directives = _parse_policy(policy)
    assert "https://api.example.test" in directives["connect-src"]
    assert "https://api2.example.test" in directives["connect-src"]
    assert "https://plain.example.test" not in policy


def test_content_csp_runtime_injected_scripts_and_frames(tmp_path):
    root = tmp_path / "runtime"
    root.mkdir()
    (root / "index.html").write_text(
        """<!doctype html>
<html><body>
<script>
  var s = document.createElement('script');
  s.src = 'https://widgets.example.test/assets/script.js';
  document.head.appendChild(s);
  var m = document.createElement('script');
  m.src = 'https://maps.example.test/maps/api/js?key=demo&libraries=places';
  var f = document.createElement('iframe');
  f.src = 'https://frame.example.test/embed';
  var inlineScriptUrl = 'https://inline.example.test/bootstrap.js';
  var moduleUrl = 'https://module.example.test/app.mjs';
  import('https://dynamic.example.test/chunk.js');
</script>
</body></html>
""",
        encoding="utf-8",
    )
    (root / "loader.js").write_text(
        "const loader = 'https://loader.example.test/maps/api/js?key=abc&libraries=places';\n"
        "const other = 'https://ignored.example.test/vendor.js';\n",
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    directives = _parse_policy(policy)
    for origin in (
        "https://widgets.example.test",
        "https://maps.example.test",
        "https://inline.example.test",
        "https://module.example.test",
        "https://dynamic.example.test",
        "https://ignored.example.test",
    ):
        assert origin in directives["script-src"], origin
    assert "https://frame.example.test" in directives["frame-src"]
    assert "https://loader.example.test" not in policy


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
    directives = _parse_policy(policy)
    for origin in (
        "https://maps.example.test",
        "https://attr.example.test",
    ):
        assert origin in directives["script-src"], origin
    assert "https://frame.example.test" in directives["frame-src"]


def test_content_csp_plain_text_and_sitemap_literals_give_no_origins(tmp_path):
    root = tmp_path / "text"
    root.mkdir()
    (root / "LICENSE-1.txt").write_text(
        "font license http://scripts.example.test/ofl\n"
        'plain text fetch("https://textapi.example.test/data")\n'
        "ws://textsocket.example.test/live\n",
        encoding="utf-8",
    )
    (root / "sitemap.xml").write_text(
        '<?xml version="1.0"?>\n'
        "<urlset><url><loc>https://sitemap.example.test/page</loc></url>"
        "<url><loc>https://loaderxml.example.test/maps/api/js?libraries=places</loc></url>"
        "</urlset>\n",
        encoding="utf-8",
    )
    (root / "embed.xml").write_text(
        '<feed><iframe src="https://xmlframe.example.test/embed"/></feed>\n',
        encoding="utf-8",
    )
    policy = content_csp.policy_from(content_csp.scan(root))
    for origin in (
        "scripts.example.test",
        "textapi.example.test",
        "textsocket.example.test",
        "sitemap.example.test",
        "loaderxml.example.test",
        "xmlframe.example.test",
    ):
        assert origin not in policy, origin


def test_content_csp_policy_validation_rejects_dangerous_values():
    good = content_csp.policy_from(content_csp.Findings())
    assert content_csp.validate_csp(good) == good
    for bad in (
        good + '"',
        good + "\\",
        good + "$x",
        good.replace("default-src 'self'", "default-src *"),
        good.replace("object-src 'none'", "object-src *"),
        "\n" + good,
    ):
        with pytest.raises(ValueError):
            content_csp.validate_csp(bad)
    for bad in (
        "a",
        "default-src 'self'",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'",
    ):
        with pytest.raises(ValueError):
            content_csp.validate_csp(bad)


def test_content_csp_cli_writes_env_and_report_and_refuses_bad_roots(tmp_path, capsys):
    env_file = tmp_path / "csp.env"
    report_file = tmp_path / "csp-report.txt"
    rc = content_csp.main([
        "--root", str(FIXTURES / "static"),
        "--domains", "img.example.test other.example.test",
        "--own-host", "img.example.test",
        "--write", str(env_file),
        "--report", str(report_file),
    ])
    assert rc == 0
    printed = capsys.readouterr().out.strip()
    expected = content_csp.policy_from(content_csp.scan(
        FIXTURES / "static", domains="img.example.test other.example.test"
    ))
    assert printed == expected
    assert "img.example.test" not in printed
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    content = env_file.read_text(encoding="utf-8").splitlines()
    assert content[0] == "CSP=" + printed
    assert content[1].startswith("EXPORTED_AT=")
    assert "directives:" in report_file.read_text(encoding="utf-8")
    assert content_csp.main(["--read-env", str(env_file)]) == 0
    assert capsys.readouterr().out.strip() == printed

    # --write alone puts csp-report.txt beside it.
    env2 = tmp_path / "other" / "csp.env"
    env2.parent.mkdir()
    assert content_csp.main(["--root", str(FIXTURES / "static"), "--write", str(env2)]) == 0
    capsys.readouterr()
    assert (env2.parent / "csp-report.txt").is_file()

    assert content_csp.main(["--root", str(FIXTURES / "static"), "--format", "report"]) == 0
    assert "files scanned:" in capsys.readouterr().out
    assert content_csp.main(["--root", str(FIXTURES / "static"), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["csp"].startswith("default-src 'self'")
    assert "https://img.example.test" in payload["directives"]["img-src"]
    assert payload["directives"]["img-src"]["https://img.example.test"] == ["index.html"]

    # A non-directory or missing root is refused.
    a_file = tmp_path / "not-a-dir.txt"
    a_file.write_text("x", encoding="utf-8")
    assert content_csp.main(["--root", str(a_file)]) == 2
    assert "not a directory" in capsys.readouterr().err
    assert content_csp.main(["--root", str(tmp_path / "missing")]) == 2
    assert "does not exist" in capsys.readouterr().err
    with pytest.raises(ValueError):
        content_csp.scan(tmp_path / "missing")


def _write_zip(path: Path, members: dict[str, bytes], *, symlinks: dict[str, str] | None = None,
               mode: int = 0o644) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (mode & 0xFFFF) << 16
            archive.writestr(info, data)
        for name, target in (symlinks or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, target.encode("utf-8"))
    return path


def test_import_content_dir_replaces_webroot_normalises_modes_and_records_env(tmp_path, capsys):
    root = tmp_path / "root"
    imports = root / "imports"
    source = imports / "site"
    (source / "assets").mkdir(parents=True)
    (source / "index.html").write_text("<h1>new</h1>", encoding="utf-8")
    (source / "assets" / "a.css").write_text("body{}", encoding="utf-8")
    os.chmod(source / "index.html", 0o600)
    os.chmod(source / "assets" / "a.css", 0o600)
    os.chmod(source / "assets", 0o700)
    webroot = root / "vol-web-html"
    webroot.mkdir()
    (webroot / "old.txt").write_text("old", encoding="utf-8")
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)

    rc = import_content.main([
        "--source", str(source), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ])
    assert rc == 0
    assert "imported 2 entries from dir site" in capsys.readouterr().out
    assert not (webroot / "old.txt").exists(), "import replaces the webroot content"
    assert (webroot / "index.html").read_text(encoding="utf-8") == "<h1>new</h1>"
    assert (webroot / "assets" / "a.css").read_text(encoding="utf-8") == "body{}"
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644
    assert stat.S_IMODE((webroot / "assets" / "a.css").stat().st_mode) == 0o644
    assert stat.S_IMODE((webroot / "assets").stat().st_mode) == 0o755
    env_file = run_dir / "import.env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    fields = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines())
    assert fields["SOURCED_FROM"] == "site"
    assert fields["KIND"] == "dir"
    assert fields["ENTRIES"] == "2"
    assert fields["IMPORTED_AT"]
    # The webroot itself (CIU's hostdir) is kept; only its content is replaced.
    assert webroot.is_dir()


def test_import_content_preserves_existing_uploads_directory(tmp_path, capsys):
    root = tmp_path / "root"
    source = root / "imports" / "site"
    (source / "assets").mkdir(parents=True)
    (source / "index.html").write_text("<h1>new</h1>", encoding="utf-8")
    (source / "assets" / "a.css").write_text("body{}", encoding="utf-8")
    webroot = root / "vol-web-html"
    uploads = webroot / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "old.bin").write_text("old", encoding="utf-8")
    os.chmod(uploads, 0o775)
    alt_gid = 54321
    if os.geteuid() == 0:
        os.chown(uploads, -1, alt_gid)
    inode_before = uploads.stat().st_ino
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)
    argv = [
        "--source", str(source), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]

    assert import_content.main(argv) == 0
    capsys.readouterr()
    assert uploads.is_dir() and not uploads.is_symlink()
    assert uploads.stat().st_ino == inode_before, "existing uploads directory must be kept in place"
    assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
    if os.geteuid() == 0:
        assert uploads.stat().st_gid == alt_gid
    assert not (uploads / "old.bin").exists()
    assert stat.S_IMODE((webroot / "assets").stat().st_mode) == 0o755
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644

    # A second import without uploads keeps the same directory at 0775.
    assert import_content.main(argv) == 0
    capsys.readouterr()
    assert uploads.is_dir()
    assert uploads.stat().st_ino == inode_before
    assert stat.S_IMODE(uploads.stat().st_mode) == 0o775
    if os.geteuid() == 0:
        assert uploads.stat().st_gid == alt_gid


def test_import_content_docker_gid_sets_uploads_group(tmp_path, capsys):
    root = tmp_path / "root"
    source = root / "imports" / "site"
    (source / "uploads").mkdir(parents=True)
    (source / "index.html").write_text("cli", encoding="utf-8")
    (source / "uploads" / "note.txt").write_text("note", encoding="utf-8")
    webroot = root / "vol-web-html"
    webroot.mkdir()
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)
    gid = 54321
    argv = [
        "--source", str(source), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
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


def test_import_content_zip_keeps_empty_uploads_directory(tmp_path, capsys):
    root = tmp_path / "root"
    imports = root / "imports"
    imports.mkdir(parents=True)
    archive = _write_zip(imports / "site.zip", {"index.html": b"zip"})
    with zipfile.ZipFile(archive, "a") as zf:
        info = zipfile.ZipInfo("uploads/")
        info.external_attr = (stat.S_IFDIR | 0o755) << 16
        zf.writestr(info, b"")
    webroot = root / "vol-web-html"
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)

    assert import_content.main([
        "--source", str(archive), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]) == 0
    capsys.readouterr()
    assert (webroot / "uploads").is_dir()
    assert stat.S_IMODE((webroot / "uploads").stat().st_mode) == 0o775
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644


def test_import_content_zip_strips_single_top_dir_and_refuses_unsafe(tmp_path, capsys):
    root = tmp_path / "root"
    imports = root / "imports"
    imports.mkdir(parents=True)
    webroot = root / "vol-web-html"
    webroot.mkdir()
    (webroot / "old.txt").write_text("old", encoding="utf-8")
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)

    good = _write_zip(
        imports / "site.zip",
        {
            "site/index.html": b"<h1>zip</h1>",
            "site/assets/app.css": b"body{}",
        },
    )
    assert import_content.main([
        "--source", str(good), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]) == 0
    assert "imported 2 entries from zip site.zip" in capsys.readouterr().out
    assert (webroot / "index.html").is_file()
    assert (webroot / "assets" / "app.css").is_file()
    assert not (webroot / "site").exists(), "single top-level directory is stripped"
    assert not (webroot / "old.txt").exists()
    env_file = run_dir / "import.env"
    fields = dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines())
    assert fields["KIND"] == "zip" and fields["SOURCED_FROM"] == "site.zip"
    assert stat.S_IMODE((webroot / "index.html").stat().st_mode) == 0o644
    assert stat.S_IMODE((webroot / "assets").stat().st_mode) == 0o755

    # Two top-level roots are not stripped.
    flat = _write_zip(imports / "flat.zip", {"a.txt": b"a", "b.txt": b"b"})
    assert import_content.main([
        "--source", str(flat), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]) == 0
    capsys.readouterr()
    assert (webroot / "a.txt").is_file() and (webroot / "b.txt").is_file()

    bad_cases = {
        "traversal.zip": {"members": {"../evil.txt": b"x"}},
        "absolute.zip": {"members": {"/abs.txt": b"x"}},
        "backslash.zip": {"members": {"site\\evil.txt": b"x"}},
        "dot_component.zip": {"members": {"site/./evil.txt": b"x"}},
        "empty_component.zip": {"members": {"site//evil.txt": b"x"}},
        "symlink.zip": {"members": {"a.txt": b"a"}, "symlinks": {"link.txt": "/etc/passwd"}},
        "empty.zip": {"members": {}},
    }
    for name, spec in bad_cases.items():
        archive = _write_zip(imports / name, spec["members"], symlinks=spec.get("symlinks"))
        assert import_content.main([
            "--source", str(archive), "--webroot", str(webroot),
            "--root", str(root), "--run-dir", str(run_dir),
        ]) == 2, name
        err = capsys.readouterr().err
        assert "import_content:" in err, name
        assert (webroot / "a.txt").is_file(), f"{name} must not replace the webroot on failure"

    # A folder with a symlink, an empty folder, a symlink source and a source
    # outside the CIU root are all refused.
    sym_folder = imports / "symfolder"
    sym_folder.mkdir()
    (sym_folder / "index.html").write_text("x", encoding="utf-8")
    os.symlink("/etc/passwd", sym_folder / "escape.txt")
    with pytest.raises(ValueError):
        import_content.stage(sym_folder, webroot, webroot.parent, allowed_root=root)
    empty_folder = imports / "empty"
    empty_folder.mkdir()
    with pytest.raises(ValueError):
        import_content.stage(empty_folder, webroot, webroot.parent, allowed_root=root)
    link_source = imports / "link.zip"
    os.symlink(good, link_source)
    assert import_content.main([
        "--source", str(link_source), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]) == 2
    capsys.readouterr()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "index.html").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        import_content.stage(outside, webroot, webroot.parent, allowed_root=root)
    not_zip = imports / "plain.txt"
    not_zip.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        import_content.validate_source(not_zip, root)


def test_bootstrap_wires_import_and_csp_and_configure_skips_demo_page():
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
    for needle in (
        "--import PATH",
        "--import)",
        "import_content.py",
        "import.env",
        "content_csp.py",
        "csp.env",
        "csp-report.txt",
        "APACHE_MARIADB_IMPORTED",
        "APACHE_MARIADB_CSP",
        "resolve_docker_gid",
        "--docker-gid",
        "derive_content_csp",
        "export_csp_env",
        "--own-host=",
        "--domains",
        "--read-env",
    ):
        assert needle in bootstrap, needle
    # The import path is checked against the CIU root and tells the operator
    # where to put it.
    assert "imports/" in bootstrap
    assert "outside this CIU root" in bootstrap
    # Every render path exports the recorded CSP (or clears it).
    run_body = bootstrap.split("run_mode() {", 1)[1].split("\ncmd_init() {", 1)[0]
    assert "export_csp_env" in run_body
    up_body = bootstrap.split("cmd_up() {", 1)[1].split("\ncmd_status() {", 1)[0]
    assert "export_csp_env" in up_body
    configure_body = bootstrap.split("cmd_configure() {", 1)[1].split("\ncmd_up() {", 1)[0]
    parse_body = _extract_bootstrap_function("parse_configure_args")
    resolve_body = _extract_bootstrap_function("resolve_import_path")
    for needle in (
        "derive_content_csp",
        "APACHE_MARIADB_IMPORTED=1",
        "APACHE_MARIADB_IMPORTED=\"\"",
        "import_content.py",
        "--docker-gid",
        "run_mode configure",
        'import_path=$(resolve_import_path "$import_path")',
        'rm -f "$RUN_DIR/import.env"',
    ):
        assert needle in configure_body, needle
    assert 'path="$HERE/$path"' in resolve_body
    assert 'only one --import may be given' in parse_body
    assert '[ -n "$2" ]' in parse_body
    assert 'chmod 0750 "$RUN_DIR"' in bootstrap
    assert 'chmod 1777 "$RUN_DIR"' not in bootstrap
    import_eq = parse_body.split("--import=*)", 1)[1].splitlines()[0]
    assert '[ -n "$CONFIGURE_IMPORT" ]' in import_eq
    assert configure_body.index("derive_content_csp") < configure_body.index(
        "run_mode configure"
    )
    status_body = bootstrap.split("cmd_status() {", 1)[1].split("\nif [ \"$#\" -lt 1 ]", 1)[0]
    assert "csp: derived" in status_body
    assert "csp: absent" in status_body
    assert "import.env" in status_body

    configure_site = HOOKS_BY_NAME["configure_site.sh"]
    assert 'APACHE_MARIADB_IMPORTED="${APACHE_MARIADB_IMPORTED:-}"' in configure_site
    assert 'if [ "$APACHE_MARIADB_IMPORTED" = "1" ]; then' in configure_site
    assert "demo page skipped: imported content present" in configure_site
    assert configure_site.index('if [ "$APACHE_MARIADB_IMPORTED" = "1" ]') < configure_site.index(
        'cp /apache-mariadb/templates/site-index.php "$APACHE_MARIADB_WEBROOT/index.php"'
    )

    env_text = BOOTSTRAP_ENV.read_text(encoding="utf-8")
    assert "APACHE_MARIADB_CSP" in env_text
    assert "APACHE_MARIADB_IMPORTED" in env_text
    assert "content_csp.py" in env_text


HOOKS_BY_NAME = {path.name: path.read_text(encoding="utf-8") for path in HOOKS}


def test_configure_overlay_passes_imported_flag_and_keeps_table_seeding():
    with_flag = _render_configure_overlay({"APACHE_MARIADB_IMPORTED": "1"})
    assert with_flag["APACHE_MARIADB_IMPORTED"] == "1"
    without_flag = _render_configure_overlay()
    assert without_flag["APACHE_MARIADB_IMPORTED"] == ""
    # The demo table seeding stays unconditional in configure_site.sh.
    configure_site = HOOKS_BY_NAME["configure_site.sh"]
    assert 'step="seed-demo-table"' in configure_site
    assert 'step="install-page"' in configure_site


def test_docs_cover_import_and_derived_csp_and_no_old_origin():
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    install = (PROJECT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    security = (PROJECT / "docs" / "SECURITY.md").read_text(encoding="utf-8")
    design = (PROJECT / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    flat_readme = re.sub(r"\s+", " ", readme)
    for needle in ("configure --import PATH", "strict generic default", "content_csp.py"):
        assert needle in flat_readme, needle
    assert "## Generic content import: `configure --import PATH` and the derived CSP" in readme
    assert "scripts/httpdocs-relink" in readme
    assert "--import" in install
    assert "derived" in install.lower()
    assert "derived" in security.lower()
    assert "object-src 'none'" in re.sub(r"\s+", " ", security)
    assert "configure" in design and "CSP" in design
    for path in (PROJECT / "README.md", *sorted((PROJECT / "docs").glob("*.md"))):
        body = path.read_text(encoding="utf-8")
        for origin in _OLD_ORIGINS:
            assert origin not in body, f"{origin} in {path.name}"


def test_content_csp_validation_rejects_jinja_and_control_chars(tmp_path, capsys):
    good = content_csp.policy_from(content_csp.Findings())
    for bad in (
        good.replace("'self'", "{{7*7}}"),
        good.replace("'self'", "{% raw %}"),
        good.replace("'self'", "{# comment #}"),
        good.replace("'self'", "s\x01elf"),
        good.replace("'self'", "s\x7felf"),
    ):
        with pytest.raises(ValueError):
            content_csp.validate_csp(bad)
    for payload, expected in (
        ("{{7*7}}", "Jinja"),
        ("s\x01elf", "control character"),
    ):
        env_file = tmp_path / ("csp-" + expected.split()[0] + ".env")
        env_file.write_text(
            "CSP=" + good.replace("'self'", payload) + "\nEXPORTED_AT=now\n",
            encoding="utf-8",
        )
        assert content_csp.main(["--read-env", str(env_file)]) == 2
        assert expected in capsys.readouterr().err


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
    directives = _parse_policy(policy)
    assert "'unsafe-inline'" in directives["script-src"]
    for origin in ("https://js.example.test", "https://module.example.test"):
        assert origin in directives["connect-src"], origin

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
    directives = _parse_policy(policy)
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
    template_dirs = _parse_policy(template_policy)
    assert "https://sty.example.test" not in template_policy
    assert "https://sty2.example.test" not in template_policy
    assert "'unsafe-inline'" not in template_dirs.get("style-src", [])

    js_root = tmp_path / "style-in-js-string"
    js_root.mkdir()
    (js_root / "index.html").write_text(
        '<html><body><script>var s = "<style>@import url(https://jssty.example.test/x.css);</style>";</script></body></html>',
        encoding="utf-8",
    )
    js_dirs = _parse_policy(content_csp.policy_from(content_csp.scan(js_root)))
    assert "'unsafe-inline'" in js_dirs["script-src"]
    assert "https://jssty.example.test" in js_dirs["style-src"]
    assert "'unsafe-inline'" not in js_dirs["style-src"]

    ok_root = tmp_path / "style-normal"
    ok_root.mkdir()
    (ok_root / "index.html").write_text(
        '<html><head><style>@import url("https://ok.example.test/x.css");</style></head></html>',
        encoding="utf-8",
    )
    ok_dirs = _parse_policy(content_csp.policy_from(content_csp.scan(ok_root)))
    assert "'unsafe-inline'" in ok_dirs["style-src"]
    assert "https://ok.example.test" in ok_dirs["style-src"]

    php_template_root = tmp_path / "style-in-php-template"
    php_template_root.mkdir()
    (php_template_root / "index.php").write_text(
        '<?php echo "hi"; ?><script type="text/template">'
        '<style>@import url("https://phptplsty.example.test/x.css");</style>'
        '</script>\n',
        encoding="utf-8",
    )
    php_template_policy = content_csp.policy_from(content_csp.scan(php_template_root))
    php_template_dirs = _parse_policy(php_template_policy)
    assert "phptplsty.example.test" not in php_template_policy
    assert "'unsafe-inline'" not in php_template_dirs.get("style-src", [])

    php_root = tmp_path / "style-php-emitted"
    php_root.mkdir()
    (php_root / "index.php").write_text(
        '<?php echo "<style>@import url(https://phpsty.example.test/x.css);</style>"; ?>\n',
        encoding="utf-8",
    )
    php_dirs = _parse_policy(content_csp.policy_from(content_csp.scan(php_root)))
    assert "'unsafe-inline'" in php_dirs["style-src"]
    assert "https://phpsty.example.test" in php_dirs["style-src"]


def _scan_php_fixture(tmp_path, name, source):
    root = tmp_path / name
    root.mkdir()
    (root / "index.php").write_text(source, encoding="utf-8")
    return _parse_policy(content_csp.policy_from(content_csp.scan(root)))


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
    directives = _parse_policy(content_csp.policy_from(content_csp.scan(root)))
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
    fallback = _parse_policy(content_csp.policy_from(content_csp.scan(root)))
    assert fallback["script-src"] == ["'self'", "https://cdn.example.test"]
    assert "'unsafe-inline'" not in fallback["script-src"]

    inline_root = tmp_path / "inline-script"
    inline_root.mkdir()
    (inline_root / "inline.html").write_text("<script>inline()</script>", encoding="utf-8")
    inline = _parse_policy(content_csp.policy_from(content_csp.scan(inline_root)))
    assert "'unsafe-inline'" in inline["script-src"]


def test_content_csp_php_emitted_inline_script_sets_unsafe_inline(tmp_path):
    root = tmp_path / "php-inline"
    root.mkdir()
    (root / "page.php").write_text(
        "<?php echo '<script>alert(1)</script>'; ?>\n", encoding="utf-8"
    )
    directives = _parse_policy(content_csp.policy_from(content_csp.scan(root)))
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
    directives = _parse_policy(policy)
    assert "https://mention.example.test" not in policy
    assert "https://later.example.test" not in policy
    for origin in (
        "https://call.example.test",
        "https://fetch.example.test",
        "https://axios.example.test",
    ):
        assert origin in directives["connect-src"], origin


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
    directives = _parse_policy(policy)
    assert "https://proto.example.test" in directives["script-src"]
    assert "https://events.example.test" in directives["connect-src"]
    assert "https://ajax.example.test" in directives["connect-src"]
    assert "https://curlap.example.test" in directives["connect-src"]
    assert "https://curlop.example.test" in directives["connect-src"]
    assert "https://svg.example.test" in directives["img-src"]
    assert "https://ogmeta.example.test" in directives["img-src"]
    assert "https://cdn2.example.test" in directives["script-src"]
    assert directives["font-src"] == ["'self'", "data:"]
    assert "https://srcimg.example.test" in directives["img-src"]
    assert "https://srcvid.example.test" in directives["media-src"]
    assert "https://object.example.test" in directives["frame-src"]
    assert "https://frametag.example.test" in directives["frame-src"]
    assert "https://norel.example.test" not in policy
    assert "https://preloads.example.test" in directives["script-src"]
    assert "'unsafe-inline'" in directives["script-src"]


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
    assert "https://tagimg.example.test" in _parse_policy(policy)["img-src"]


def test_import_content_refuses_root_and_staging_inside_source(tmp_path):
    root = tmp_path / "root"
    webroot = root / "vol-web-html"
    webroot.mkdir(parents=True)
    with pytest.raises(ValueError) as excinfo:
        import_content.validate_source(root, root)
    assert "imports/" in str(excinfo.value)
    with pytest.raises(ValueError):
        import_content.stage(root, webroot, webroot.parent, allowed_root=root)
    imports = root / "imports"
    nested = imports / "inner"
    nested.mkdir(parents=True)
    (imports / "index.html").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        import_content.stage(imports, webroot, nested)
    assert "staging parent" in str(excinfo.value)


def test_import_content_zip_refuses_duplicate_special_conflict_and_encrypted(tmp_path, capsys):
    root = tmp_path / "root"
    imports = root / "imports"
    imports.mkdir(parents=True)
    webroot = root / "vol-web-html"
    webroot.mkdir()
    (webroot / "keep.txt").write_text("keep", encoding="utf-8")
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    run_dir.mkdir(parents=True)

    def run_zip(path):
        return import_content.main([
            "--source", str(path), "--webroot", str(webroot),
            "--root", str(root), "--run-dir", str(run_dir),
        ])

    duplicate = imports / "duplicate.zip"
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("site/index.html", b"one")
        archive.writestr("site/index.html", b"two")
    assert run_zip(duplicate) == 2
    assert "duplicate zip member" in capsys.readouterr().err
    assert (webroot / "keep.txt").is_file()

    fifo = imports / "fifo.zip"
    with zipfile.ZipFile(fifo, "w") as archive:
        info = zipfile.ZipInfo("fifo")
        info.external_attr = (stat.S_IFIFO | 0o644) << 16
        archive.writestr(info, b"x")
    assert run_zip(fifo) == 2
    assert "special zip member" in capsys.readouterr().err
    assert (webroot / "keep.txt").is_file()

    conflict = imports / "conflict.zip"
    with zipfile.ZipFile(conflict, "w") as archive:
        archive.writestr("a", b"file")
        archive.writestr("a/b.txt", b"nested")
    assert run_zip(conflict) == 2
    assert "conflicting zip member" in capsys.readouterr().err
    assert (webroot / "keep.txt").is_file()

    encrypted = imports / "encrypted.zip"
    with zipfile.ZipFile(encrypted, "w") as archive:
        archive.writestr("index.html", b"secret")
    data = bytearray(encrypted.read_bytes())
    assert data[:4] == b"PK\x03\x04"
    data[6:8] = (1).to_bytes(2, "little")
    central = data.find(b"PK\x01\x02")
    assert central != -1
    data[central + 8:central + 10] = (1).to_bytes(2, "little")
    encrypted.write_bytes(bytes(data))
    assert run_zip(encrypted) == 2
    err = capsys.readouterr().err
    assert "import_content:" in err and "Traceback" not in err
    assert (webroot / "keep.txt").is_file()


def test_import_content_creates_a_missing_run_dir(tmp_path, capsys):
    root = tmp_path / "root"
    source = root / "imports" / "site"
    source.mkdir(parents=True)
    (source / "index.html").write_text("x", encoding="utf-8")
    webroot = root / "vol-web-html"
    webroot.mkdir()
    run_dir = root / ".ciu" / "apache-mariadb" / "run"
    assert not run_dir.exists()
    assert import_content.main([
        "--source", str(source), "--webroot", str(webroot),
        "--root", str(root), "--run-dir", str(run_dir),
    ]) == 0
    capsys.readouterr()
    assert (run_dir / "import.env").is_file()


def _extract_bootstrap_function(name: str) -> str:
    text = BOOTSTRAP.read_text(encoding="utf-8")
    marker = f"{name}() {{"
    start = text.index(marker)
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def test_import_content_refuses_in_tree_folder_symlinks(tmp_path):
    for kind in ("file", "dir"):
        root = tmp_path / f"root-{kind}"
        source = root / "imports" / "linked"
        (source / "assets").mkdir(parents=True)
        (source / "index.html").write_text("x", encoding="utf-8")
        (source / "assets" / "a.txt").write_text("a", encoding="utf-8")
        if kind == "file":
            os.symlink(source / "index.html", source / "copy.html")
        else:
            os.symlink(source / "assets", source / "assets-link")
        webroot = root / "vol-web-html"
        webroot.mkdir()
        (webroot / "keep.txt").write_text("keep", encoding="utf-8")
        with pytest.raises(ValueError) as excinfo:
            import_content.stage(source, webroot, webroot.parent, allowed_root=root)
        assert "symlink" in str(excinfo.value)
        assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_import_content_refuses_top_level_symlink_source(tmp_path):
    root = tmp_path / "root"
    real = root / "imports" / "real"
    real.mkdir(parents=True)
    (real / "index.html").write_text("x", encoding="utf-8")
    link = root / "imports" / "link"
    link.symlink_to(real)
    webroot = root / "vol-web-html"
    webroot.mkdir()
    (webroot / "keep.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError) as excinfo:
        import_content.validate_source(link, root)
    assert "symlink" in str(excinfo.value)
    with pytest.raises(ValueError) as excinfo:
        import_content.stage(link, webroot, webroot.parent, allowed_root=root)
    assert "symlink" in str(excinfo.value)
    assert (webroot / "keep.txt").read_text(encoding="utf-8") == "keep"


def _configure_probe_script(tmp_path: Path, functions: tuple[str, ...]):
    here = tmp_path / "here"
    (here / "vol-web-html").mkdir(parents=True)
    (here / "imports" / "x").mkdir(parents=True)
    (here / "imports" / "x" / "index.html").write_text("x", encoding="utf-8")
    run_dir = here / ".ciu" / "apache-mariadb" / "run"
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
die() { printf 'apache-mariadb: %s\\n' "$*" >&2; exit 2; }
say() { :; }
usage_configure() { :; }
ensure_state_dir() { :; }
ensure_web_image() { :; }
ensure_php_image() { :; }
resolve_docker_gid() { :; }
derive_content_csp() { :; }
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
            'APACHE_MARIADB_PYTHON=$4; APACHE_MARIADB_CIU=$5; '
            'APACHE_MARIADB_CONFIGURE_TIMEOUT=10; . "$6"; shift 6; cmd_configure "$@"',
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
    assert f"--source {here / 'imports' / 'x'}" in call_log.read_text(encoding="utf-8"), (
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
