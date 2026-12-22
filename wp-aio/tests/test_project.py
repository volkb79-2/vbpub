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
from hooks.validate_public_host import run, validate_config  # noqa: E402

DEFAULTS = PROJECT / "ciu.defaults.toml.j2"
COMPOSE = PROJECT / "ciu.compose.yml.j2"
GLOBAL = PROJECT / "ciu.global.defaults.toml.j2"
INIT_OVERLAY = PROJECT / "ciu.compose.init.yml.j2"
CONFIGURE_OVERLAY = PROJECT / "ciu.compose.configure.yml.j2"
BOOTSTRAP_ENV = PROJECT / "bootstrap.env"
HOOKS = tuple(path for path in sorted((PROJECT / "hooks").iterdir()) if path.is_file())
# Every tracked file a credential could be committed INTO, not just the three
# the guard was written for: the mode overlays and bootstrap.env are exactly
# where a "temporary" literal is tempting, and the hooks run the secrets.
TRACKED_TEMPLATES = (COMPOSE, DEFAULTS, GLOBAL, INIT_OVERLAY, CONFIGURE_OVERLAY, BOOTSTRAP_ENV) + HOOKS

_WP_SALT_NAMES = {
    f"{prefix}_{suffix}"
    for prefix in ("AUTH", "SECURE_AUTH", "LOGGED_IN", "NONCE")
    for suffix in ("KEY", "SALT")
}
# TOML, Compose's env mapping, shell `NAME=value` and `export NAME=value` are
# the four forms a committed secret takes here; the old quoted-TOML-only pattern
# matched exactly one of them.
_ASSIGNMENT = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z0-9_.][A-Za-z0-9_.-]*)[ \t]*[:=][ \t]*(?P<value>.+)$"
)
_DEFINE_SALT = re.compile(
    r"define\s*\(\s*['\"](?:AUTH|SECURE_AUTH|LOGGED_IN|NONCE)_(?:KEY|SALT)['\"]\s*,\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_DYNAMIC_VALUE = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*|\$\([^)]*\)|{{.*?}}")


def _is_credential_name(name: str) -> bool:
    """True for a PASSWORD or a WordPress salt -- and NOT for an account name.

    The shipped account default (`siteowner`) is a policy value the operator
    overrides, not a credential: flagging it would make the guard refuse the
    documented configuration while catching nothing.
    """
    bare = name.upper().removeprefix("WORDPRESS_")
    return bare in _WP_SALT_NAMES or bool(re.search(r"(?:PASS|PASSWD|PASSWORD)", bare))


# The image runs as root and its entrypoint `tar --owner=33 --group=33` into
# /var/www/html, then chmods and reads files it no longer owns. Measured on an
# EMPTY volume with the shipped set: 3715 "Operation not permitted" and 3715
# "Permission denied", no wp-config, and the container never became healthy;
# FOWNER alone fixes the chmods and DAC_OVERRIDE is what lets root read the
# 0600 wp-config. CHOWN creates the copy; the other four are the pre-existing
# runtime contract.
_VOLUME_PREPARATION_CAPS = ("CHOWN", "DAC_OVERRIDE", "FOWNER", "NET_BIND_SERVICE", "SETGID", "SETUID")
_VOLUME_PREPARATION_MESSAGE = (
    "wordpress must carry CHOWN, DAC_OVERRIDE, FOWNER, NET_BIND_SERVICE, SETGID and SETUID "
    "so it can prepare a fresh volume"
)


def _literal_secret_lines(text: str) -> list[int]:
    """1-based line numbers whose assignment is a literal password or salt."""
    findings: list[int] = []
    for match in _ASSIGNMENT.finditer(text):
        name = match.group("name")
        value = match.group("value").strip()
        # A TOML inline table (`admin_password = { directive = ... }`) and a
        # Compose list are declarations, not values.
        if value.startswith(("{", "[")):
            continue
        if _DYNAMIC_VALUE.search(value):
            continue
        if _is_credential_name(name):
            findings.append(text.count("\n", 0, match.start()) + 1)
    for match in _DEFINE_SALT.finditer(text):
        if not _DYNAMIC_VALUE.search(match.group(1)):
            findings.append(text.count("\n", 0, match.start()) + 1)
    return findings


def _literal_secret_findings() -> list[str]:
    findings: list[str] = []
    for path in TRACKED_TEMPLATES:
        for line in _literal_secret_lines(path.read_text(encoding="utf-8")):
            findings.append(f"{path.name}:{line}")
    return findings


_LITERAL_SECRET_FINDINGS = _literal_secret_findings()
assert not _LITERAL_SECRET_FINDINGS, (
    "tracked templates, bootstrap.env and hooks must not contain literal WordPress passwords "
    "or salts: " + ", ".join(_LITERAL_SECRET_FINDINGS)
)


def _render(path: Path, context: dict[str, Any]) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    return env.from_string(path.read_text(encoding="utf-8")).render(**context)


def _config(public_fqdn: str = "example.test") -> dict[str, Any]:
    return tomllib.loads(_render(DEFAULTS, {"env": {"PUBLIC_FQDN": public_fqdn}}))


def _compose(container_prefix: str = "wp-aio-test") -> dict[str, Any]:
    config = _config()["wp_aio"]
    config["container_prefix"] = container_prefix
    return yaml.safe_load(_render(COMPOSE, {"wp_aio": config}))


def _assert_contract(compose: dict[str, Any]) -> None:
    services = compose["services"]
    wordpress = services["wordpress"]
    assert "ports" not in services["db"], "db must not declare ports"
    assert "ports" not in wordpress, "wordpress must not declare ports"
    edge_services = [n for n, s in services.items() if "ingress_public" in set(s.get("networks", []))]
    assert edge_services == ["wordpress"], "only wordpress may join ingress_public"

    labels = wordpress.get("labels", {})
    # The router and service names are DERIVED from the instance identity, so
    # the assertion derives them too. A literal here would pass for the one
    # hard-coded name while every second instance on the edge collided with it,
    # which is the defect this contract exists to catch.
    router = f"traefik.http.routers.{wordpress['container_name'].removesuffix('-wordpress')}-web"
    service = f"traefik.http.services.{wordpress['container_name'].removesuffix('-wordpress')}-web"
    assert labels.get(f"{router}.entrypoints") == "websecure", (
        "wordpress router entrypoint must be websecure"
    )
    assert labels.get(f"{router}.rule") == "Host(`wp-aio.example.test`)", (
        "wordpress router rule must match Host(`wp-aio.example.test`)"
    )
    assert labels.get(f"{service}.loadbalancer.server.port") == "80", (
        "wordpress router service port must be 80"
    )
    for service in services.values():
        for key, value in service.get("labels", {}).items():
            pair = f"{key}={value}".lower()
            assert "tls=" not in pair, "TLS is configured by the edge entrypoint"
            assert "certresolver=" not in pair, "certresolver label is forbidden"
    # The two textual guards above need `tls=` / `certresolver=` in the value
    # pair, so they miss a router-level `tls` BLOCK spelled as sub-keys
    # (`...routers.<name>.tls.options`). That form replaces the entrypoint
    # default carrying the certResolver just as well, and it suppresses
    # issuance entirely (measured live: alert 112, ACME never attempted). Parse
    # the key instead of matching its text: `traefik.http.routers.<NAME>.<REST>`.
    for key in labels:
        parts = key.split(".")
        if len(parts) >= 5 and parts[:3] == ["traefik", "http", "routers"]:
            rest = ".".join(parts[4:])
            assert not (rest == "tls" or rest.startswith("tls.")), (
                "a router-level tls block replaces the entrypoint certResolver "
                f"and suppresses issuance ({key})"
            )

    environment = wordpress.get("environment", {})
    config_extra = str(environment.get("WORDPRESS_CONFIG_EXTRA", ""))
    assert re.search(
        r"define\s*\(\s*['\"]DISALLOW_FILE_EDIT['\"]\s*,\s*true\s*\)", config_extra
    ), "wordpress config must define DISALLOW_FILE_EDIT as true"
    assert "DISALLOW_FILE_MODS" not in config_extra, "DISALLOW_FILE_MODS is forbidden"
    assert not any(
        key in {"WP_HOME", "WP_SITEURL"} and isinstance(value, str) and value.lower().startswith("http://")
        for key, value in environment.items()
    ), "wordpress WP_HOME/WP_SITEURL must not use http"

    caps = set(wordpress.get("cap_add", []))
    assert set(_VOLUME_PREPARATION_CAPS) <= caps, _VOLUME_PREPARATION_MESSAGE

    health_test = wordpress.get("healthcheck", {}).get("test", [])
    health_script = " ".join(str(part) for part in health_test)
    assert "mysqli_connect(" in health_script and all(
        f"getenv('WORDPRESS_DB_{name}')" in health_script
        for name in ("HOST", "NAME", "USER", "PASSWORD")
    ), "wordpress healthcheck must verify database connectivity"

    for name, service in services.items():
        assert re.search(r"@sha256:[0-9a-f]{64}$", service.get("image", "")), name


def test_rendered_compose_contract() -> None:
    _assert_contract(_compose())


def test_two_instances_on_one_edge_render_DIFFERENT_router_names() -> None:
    """A literal router name is ONE router for every instance on an edge.

    traefik refuses to publish either router when two containers declare the
    same name with different configurations (`ERR HTTP router defined multiple
    times`), so a second instance silently breaks the FIRST one's site. This
    renders two real instances and asserts the names are disjoint; the shipped
    defect rendered the identical name `wp-aio-web` for both.
    """
    first = _compose("wp-aio-a1b2c3")
    second = _compose("wp-aio-z9y8x7")
    first_labels = first["services"]["wordpress"]["labels"]
    second_labels = second["services"]["wordpress"]["labels"]
    routers = {
        "first": {k.split(".", 3)[3].split(".")[0] for k in first_labels if k.startswith("traefik.http.routers.")},
        "second": {k.split(".", 3)[3].split(".")[0] for k in second_labels if k.startswith("traefik.http.routers.")},
    }
    services = {
        "first": {k.split(".", 3)[3].split(".")[0] for k in first_labels if k.startswith("traefik.http.services.")},
        "second": {k.split(".", 3)[3].split(".")[0] for k in second_labels if k.startswith("traefik.http.services.")},
    }
    assert routers["first"] and routers["second"] and services["first"] and services["second"], (
        "both instances must publish a router and a service"
    )
    assert routers["first"].isdisjoint(routers["second"]), (
        f"two instances declare the SAME traefik router name: {sorted(routers['first'] & routers['second'])}"
    )
    assert services["first"].isdisjoint(services["second"]), (
        f"two instances declare the SAME traefik service name: {sorted(services['first'] & services['second'])}"
    )
    # The name is derived from the instance's OWN identity, not the published
    # host: a site that changes domain must not silently change its router.
    assert routers["first"] == {"wp-aio-a1b2c3-web"}, routers["first"]
    assert routers["second"] == {"wp-aio-z9y8x7-web"}, routers["second"]


def test_wordpress_service_carries_the_volume_preparation_caps() -> None:
    """On a FRESH volume the root entrypoint tar/chmods/reads as a non-owner."""
    wordpress = _compose()["services"]["wordpress"]
    assert wordpress["cap_drop"] == ["ALL"]
    assert set(_VOLUME_PREPARATION_CAPS) <= set(wordpress["cap_add"]), _VOLUME_PREPARATION_MESSAGE


def test_tracked_templates_have_no_literal_wordpress_secrets() -> None:
    assert not _literal_secret_findings(), (
        "tracked templates, bootstrap.env and hooks must not contain literal "
        "WordPress passwords or salts"
    )


def test_the_secret_guard_scans_every_tracked_source_that_could_carry_one() -> None:
    """A guard that reads three files certifies everything else as clean."""
    expected = {COMPOSE, DEFAULTS, GLOBAL, INIT_OVERLAY, CONFIGURE_OVERLAY, BOOTSTRAP_ENV}
    assert HOOKS, "the hooks directory is where the secrets are USED, so it must be scanned"
    missing = sorted(path.name for path in (expected | set(HOOKS)) - set(TRACKED_TEMPLATES))
    assert missing == [], f"the secret guard does not scan: {missing}"


@pytest.mark.parametrize(
    "text",
    (
        'WP_AIO_ADMIN_PASSWORD=literal\n',
        'export WP_AIO_ADMIN_PASSWORD=literal\n',
        'WP_AIO_DB_PASSWORD: "literal"\n',
        "admin_password = 'literal'\n",
        'WORDPRESS_AUTH_KEY="literal"\n',
        "define('AUTH_KEY', 'literal');\n",
    ),
)
def test_the_secret_guard_recognises_a_literal_credential_in_every_form(text: str) -> None:
    """A shell/env assignment was invisible to the quoted-TOML-only pattern."""
    assert _literal_secret_lines(text) == [1], f"the guard missed a literal credential: {text!r}"


@pytest.mark.parametrize(
    "text",
    (
        'WP_AIO_ADMIN_USER: "siteowner"\n',
        "admin_password = { directive = \"GEN_LOCAL:wp_aio/admin_password\", mode = \"0600\" }\n",
        'WP_AIO_ADMIN_PASSWORD: "${WP_AIO_ADMIN_PASSWORD:?CIU admin secret is required}"\n',
        '# WP_AIO_ADMIN_PASSWORD=literal in a comment, not an assignment\n',
    ),
)
def test_the_secret_guard_does_not_flag_an_account_name_or_a_reference(text: str) -> None:
    """A refusal must not fire on a legitimate state: the account is not a credential."""
    assert _literal_secret_lines(text) == [], f"the guard flagged something legitimate: {text!r}"


def test_contract_oracle_rejects_each_forbidden_mutation() -> None:
    baseline = _compose()
    baseline["services"]["db"].pop("ports", None)
    wordpress = baseline["services"]["wordpress"]
    wordpress["environment"]["WORDPRESS_CONFIG_EXTRA"] = "define('DISALLOW_FILE_EDIT', true);"
    wordpress["healthcheck"]["test"] = [
        "CMD", "php", "-r",
        "mysqli_connect(explode(':', getenv('WORDPRESS_DB_HOST'), 2)[0], getenv('WORDPRESS_DB_USER'), getenv('WORDPRESS_DB_PASSWORD'), getenv('WORDPRESS_DB_NAME'))",
    ]
    router_label = "traefik.http.routers.wp-aio-test-web"
    service_label = "traefik.http.services.wp-aio-test-web"
    cases = (
        ("db must not declare ports", lambda c: c["services"]["db"].update(ports=[])),
        ("wordpress must not declare ports", lambda c: c["services"]["wordpress"].update(ports=[])),
        ("only wordpress may join ingress_public", lambda c: c["services"]["db"]["networks"].append("ingress_public")),
        ("wordpress router entrypoint must be websecure", lambda c: c["services"]["wordpress"]["labels"].update({f"{router_label}.entrypoints": "web,websecure"})),
        ("wordpress router entrypoint must be websecure", lambda c: c["services"]["wordpress"]["labels"].update({f"{router_label}.entrypoints": "web"})),
        ("wordpress router rule must match Host(`wp-aio.example.test`)", lambda c: c["services"]["wordpress"]["labels"].update({f"{router_label}.rule": "PathPrefix(`/`)"})),
        ("wordpress router service port must be 80", lambda c: c["services"]["wordpress"]["labels"].update({f"{service_label}.loadbalancer.server.port": "8080"})),
        ("TLS is configured by the edge entrypoint", lambda c: c["services"]["db"].update(labels={"traefik.http.routers.db.tls": "true"})),
        ("certresolver label is forbidden", lambda c: c["services"]["wordpress"]["labels"].update({f"{router_label}.certresolver": "le"})),
        # `tls: "true"` is caught by the `tls=` guard above; this block form
        # spells no `tls=` at all, so only the structural check sees it. It is
        # the same defect: any router-level tls config replaces the default.
        (
            "a router-level tls block replaces the entrypoint certResolver and suppresses issuance",
            lambda c: c["services"]["wordpress"]["labels"].update(
                {f"{router_label}.tls.options": "default"}
            ),
        ),
        ("DISALLOW_FILE_MODS is forbidden", lambda c: c["services"]["wordpress"]["environment"].update({"WORDPRESS_CONFIG_EXTRA": "define('DISALLOW_FILE_EDIT', true); define('DISALLOW_FILE_MODS', true);"})),
        ("wordpress config must define DISALLOW_FILE_EDIT as true", lambda c: c["services"]["wordpress"]["environment"].pop("WORDPRESS_CONFIG_EXTRA")),
        ("wordpress WP_HOME/WP_SITEURL must not use http", lambda c: c["services"]["wordpress"]["environment"].update({"WP_HOME": "http://example.test"})),
        ("wordpress healthcheck must verify database connectivity", lambda c: c["services"]["wordpress"]["healthcheck"].update(test=["CMD", "php", "-r", "exit(0);"])),
        (_VOLUME_PREPARATION_MESSAGE, lambda c: c["services"]["wordpress"]["cap_add"].remove("DAC_OVERRIDE")),
        (_VOLUME_PREPARATION_MESSAGE, lambda c: c["services"]["wordpress"]["cap_add"].remove("FOWNER")),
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


def test_the_pre_compose_hook_refuses_an_invalid_public_host() -> None:
    """`run` is what `ciu up` calls; `validate_config` only runs inside `ciu check`.

    A `PUBLIC_FQDN` carrying a port renders ``Host(`wp-aio.example.test:443`)``,
    a rule traefik cannot parse, and an unparseable rule DISCARDS THE WHOLE
    ROUTER -- so the site answers 404 on every host while `configure` still
    writes an ok receipt. Parsing the config is not validating it: the hook must
    abort `ciu up` before compose rendering.
    """
    for bad in ("example.test:443", "https://example.test/path", "two words.example"):
        with pytest.raises(ValueError) as refused:
            run({"wp_aio": {"public_host": f"wp-aio.{bad}"}}, None)
        assert "wp_aio.public_host" in str(refused.value), refused.value
        assert bad in str(refused.value), (
            f"the refusal must name the offending value: {refused.value}"
        )
    with pytest.raises(ValueError) as refused:
        run({"wp_aio": {"public_host": "wp-aio.example.test",
                        "public_hosts": "good.example bad.example:8443"}}, None)
    assert "public_hosts" in str(refused.value), refused.value
    # The legitimate state must not be refused: a healthy config passes untouched.
    assert run({"wp_aio": {"public_host": "wp-aio.example.test",
                           "public_hosts": "a.example b.example"}}, None) == {}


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
