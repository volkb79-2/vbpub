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
    r"(?<![A-Za-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:de|com|net|org|io|test|example)\b"
)
_ALLOWED_DOMAIN_SUFFIXES = (".example", ".test")
# Image-registry host names, not site identities: `docker.io/library/httpd` is
# an image reference the versions record names, never a domain this stack serves.
_REGISTRY_HOSTS = frozenset({"docker.io"})
# Third-party origins named in the site's relaxed CSP (CDNs, maps, video,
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
    for path in TRACKED_TEMPLATES + DOC_FILES + (Path(__file__),):
        if not path.is_file():
            continue
        for match in _DOMAIN_LITERAL.finditer(path.read_text(encoding="utf-8")):
            token = match.group(0).rstrip(".")
            if token.lower().endswith(_ALLOWED_DOMAIN_SUFFIXES):
                continue
            if token.lower() in _REGISTRY_HOSTS | _THIRD_PARTY_HOSTS | _TOOLING_HOSTS:
                continue
            findings.append(f"{path.name}:{token}")
    assert findings == [], "a concrete domain is committed: " + ", ".join(findings)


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
    # Relaxed CSP pieces.
    assert "script-src 'self' 'unsafe-inline'" in text
    assert "https://*.supabase.co" in text
    assert "wss://*.supabase.co" in text
    assert "https://cdn.jsdelivr.net" in text
    assert "https://cdnjs.cloudflare.com" in text
    # No User/Group directives, no second Listen, no concrete site domain.
    assert not re.search(r"(?m)^\s*User\s", text), "httpd.conf must not set User"
    assert not re.search(r"(?m)^\s*Group\s", text), "httpd.conf must not set Group"
    listens = [line.strip() for line in text.splitlines() if line.strip().startswith("Listen")]
    assert listens == ["Listen 8080"], listens
    tokens = {
        match.group(0).rstrip(".")
        for match in _DOMAIN_LITERAL.finditer(text)
        if not match.group(0).rstrip(".").endswith(_ALLOWED_DOMAIN_SUFFIXES)
    }
    assert tokens <= _THIRD_PARTY_HOSTS, sorted(tokens - _THIRD_PARTY_HOSTS)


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
