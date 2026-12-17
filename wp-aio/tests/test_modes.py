"""Contract tests for the `init` / `configure` operational modes (CIU-249).

The modes are declared in ``ciu.global.defaults.toml.j2``, the one-shot services
live in the two mode overlays, and the WordPress work is done by the hook
scripts the overlays run (``hooks/init_wordpress.sh`` / ``hooks/configure_wordpress.sh``).
These tests are offline: ``php`` is not installed in the gate image and no
Docker is reachable, so the "runtime" contract is witnessed against the REAL
artifacts (rendered templates, the hook scripts under stub tools, and the
generated drop-in) rather than against a copy of them.
"""
from __future__ import annotations

import importlib.util
import os
import re
import stat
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

GLOBAL = PROJECT / "ciu.global.defaults.toml.j2"
COMPOSE = PROJECT / "ciu.compose.yml.j2"
DEFAULTS = PROJECT / "ciu.defaults.toml.j2"
INIT_OVERLAY = PROJECT / "ciu.compose.init.yml.j2"
CONFIGURE_OVERLAY = PROJECT / "ciu.compose.configure.yml.j2"
BOOTSTRAP = PROJECT / "bootstrap.sh"
INIT_HOOK = PROJECT / "hooks/init_wordpress.sh"
CONFIGURE_HOOK = PROJECT / "hooks/configure_wordpress.sh"
URLS_MODULE = PROJECT / "hooks/wordpress_urls.py"

# Project-owned, non-internal bridge: egress for the import job only. It is NOT
# the edge's shared network, so an installer that can reach the database never
# sits next to the public ingress.
_EGRESS_NETWORK = "bootstrap_egress"


def _render(path: Path, context: dict[str, Any]) -> str:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    return env.from_string(path.read_text(encoding="utf-8")).render(**context)


def _urls():
    """Import hooks/wordpress_urls.py by path so a missing module fails one test."""
    spec = importlib.util.spec_from_file_location("wp_aio_wordpress_urls", URLS_MODULE)
    assert spec and spec.loader, f"missing {URLS_MODULE}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _config(**overrides: str) -> dict[str, Any]:
    config = tomllib.loads(_render(DEFAULTS, {"env": {"PUBLIC_FQDN": "example.test", **overrides}}))["wp_aio"]
    config["container_prefix"] = "wp-aio-test"
    return config


def _mode_context(mode: str) -> dict[str, Any]:
    return {"mode": {"name": mode, "repeat": "allow"}}


def _compose(mode: str, **env: str) -> dict[str, Any]:
    return yaml.safe_load(
        _render(COMPOSE, {"wp_aio": _config(**env), "ciu": _mode_context(mode), "env": dict(os.environ)})
    )


def _overlay(path: Path, **env: str) -> dict[str, Any]:
    base_env = {
        "PHYSICAL_REPO_ROOT": "/host/checkout/wp-aio",
        "REPO_ROOT": "/workspace/checkout/wp-aio",
        "WP_AIO_DOMAINS": "alpha.example beta.example",
        "WP_AIO_CANONICAL_HOST": "alpha.example",
        "WP_AIO_EXPORT_PATH": "",
    }
    base_env.update(env)
    return yaml.safe_load(
        _render(path, {"wp_aio": _config(**env), "ciu": _mode_context("configure"), "env": base_env})
    )


# --------------------------------------------------------------------------
# 1. mode declaration
# --------------------------------------------------------------------------


def test_root_declares_the_three_operational_modes() -> None:
    config = tomllib.loads(GLOBAL.read_text(encoding="utf-8"))
    deploy = config["deploy"]
    assert deploy["default_mode"] == "normal", "a bare `ciu up` must name the steady-state mode explicitly"
    modes = deploy["modes"]
    assert set(modes) == {"normal", "init", "configure"}
    assert modes["normal"]["compose_templates"] == [], "normal renders the base template only"
    assert modes["init"]["compose_templates"] == ["ciu.compose.init.yml.j2"]
    assert modes["configure"]["compose_templates"] == ["ciu.compose.configure.yml.j2"]
    # `repeat` is DECLARED only: CIU-249 carve (a) exposes it but enforcement is
    # carve (b). init's "refuse" is the intent our own hook script enforces.
    assert modes["init"]["repeat"] == "refuse"
    assert modes["configure"]["repeat"] == "allow"


# --------------------------------------------------------------------------
# 2. init publishes NOTHING (review finding #1)
# --------------------------------------------------------------------------


def test_normal_mode_publishes_the_site() -> None:
    """Witness for the next test: the mode branch really does remove a surface."""
    wordpress = _compose("normal")["services"]["wordpress"]
    assert wordpress["labels"]["traefik.enable"] == "true"
    assert wordpress["labels"]["traefik.http.routers.wp-aio-web.rule"] == "Host(`wp-aio.example.test`)"
    assert wordpress["networks"] == ["private", "ingress_public"]


# --------------------------------------------------------------------------
# 2b. the published host set renders a VALID traefik rule (defect C)
# --------------------------------------------------------------------------


def _rule(compose: dict[str, Any]) -> str:
    return compose["services"]["wordpress"]["labels"]["traefik.http.routers.wp-aio-web.rule"]


def test_multi_host_rule_is_valid_traefik_grammar() -> None:
    """A rule traefik cannot parse DISCARDS THE WHOLE ROUTER (measured 2026-12-17:
    ``Host(`a`, `b`)`` answers 404 on every host, the canonical one included).
    ``Host`` takes EXACTLY ONE parameter, so the published set must be
    OR-joined single-parameter Hosts, and one domain must keep the plain form.
    """
    canonical = _config()["public_host"]
    # Both separators, padded: whitespace is trimmed and empty entries skipped.
    declared = " a.example.test , b.example.test "
    rule = _rule(_compose("normal", WP_AIO_PUBLIC_HOSTS=declared))

    terms = rule.split(" || ")
    assert terms == [f"Host(`{host}`)" for host in (canonical, "a.example.test", "b.example.test")], (
        f"one single-parameter Host per published domain, OR-joined: {rule}"
    )
    assert all(re.fullmatch(r"Host\(`[^`,()]+`\)", term) for term in terms), (
        f"every term is exactly one Host(`host`): {rule}"
    )
    # The multi-parameter form is the defect: `Host(`a`, `b`)` never parses.
    assert "," not in rule, f"invalid traefik grammar (Host got 2 parameters): {rule}"

    # Steady state must not regress: one published domain, one Host, no join.
    assert _rule(_compose("normal")) == f"Host(`{canonical}`)", "a single domain keeps the plain rule"


def test_init_mode_render_carries_no_traefik_label() -> None:
    compose = _compose("init")
    labels = {
        name: {key.lower() for key in (service.get("labels") or {})}
        for name, service in compose["services"].items()
    }
    traefik = {name: keys for name, keys in labels.items() if any("traefik" in key for key in keys)}
    assert traefik == {}, f"the init render must publish nothing: {traefik}"
    assert compose["services"]["wordpress"]["networks"] == ["private"], (
        "wordpress must not join the public ingress network while the installer is open"
    )
    assert "ports" not in compose["services"]["wordpress"]
    assert "ports" not in compose["services"]["db"]


def test_init_overlay_itself_carries_no_traefik_label() -> None:
    # The overlay's own comments explain WHY it carries no label, so the check
    # is on the rendered declaration, not on the raw text.
    overlay = _overlay(INIT_OVERLAY)
    for service in overlay["services"].values():
        assert not [key for key in (service.get("labels") or {}) if "traefik" in str(key).lower()]


# --------------------------------------------------------------------------
# 3. the overlay declares the one-shot with the measured container contract
# --------------------------------------------------------------------------


def test_init_overlay_declares_a_contained_one_shot() -> None:
    overlay = _overlay(INIT_OVERLAY)
    service = overlay["services"]["wp-cli-init"]
    assert service["image"].startswith("wordpress:cli-")
    assert service["image"].endswith("@sha256:" + _config()["cli"]["image"].split("@sha256:")[1])
    # Measured (WRAPPER-PLAN 2026-12-17): the Alpine cli image is UID 82 while the
    # WordPress volume is Debian UID 33, so the volume owner must run the job.
    assert service["user"] == "33:33"
    assert "private" in service["networks"]
    assert "ingress_public" not in service["networks"]
    assert "wordpress_data:/var/www/html" in service["volumes"]
    assert service["depends_on"] == {
        "db": {"condition": "service_healthy"},
        "wordpress": {"condition": "service_healthy"},
    }
    assert service["restart"] == "no", "a one-shot must not restart"
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["cap_drop"] == ["ALL"]
    assert service["entrypoint"] == ["/bin/sh", "/wp-aio/hooks/init_wordpress.sh"]
    assert "WP_AIO_ADMIN_PASSWORD" in service["environment"]
    assert service["environment"]["WP_AIO_ADMIN_PASSWORD"].startswith("${WP_AIO_ADMIN_PASSWORD:")


def test_init_job_gets_egress_without_publishing() -> None:
    """The pinned cli image has no wordpress-importer, so the job must install it."""
    service = _overlay(INIT_OVERLAY)["services"]["wp-cli-init"]
    assert "private" in service["networks"]
    assert _EGRESS_NETWORK in service["networks"], (
        "the init job must reach downloads.wordpress.org to install wordpress-importer"
    )
    assert "ingress_public" not in service["networks"], (
        "a DB-adjacent installer must not join the edge's shared network"
    )
    declared = _compose("init")["networks"][_EGRESS_NETWORK]
    assert declared["driver"] == "bridge"
    assert declared.get("internal") is not True, (
        "an internal network has no egress, so the plugin install cannot resolve"
    )


def test_only_the_init_job_joins_the_egress_network() -> None:
    base = _compose("init")
    assert _EGRESS_NETWORK not in base["services"]["db"]["networks"]
    assert _EGRESS_NETWORK not in base["services"]["wordpress"]["networks"]
    configure = _overlay(CONFIGURE_OVERLAY)["services"]["wp-cli-configure"]
    assert configure["networks"] == ["private"], "the cutover job installs nothing and needs no egress"


def test_configure_overlay_declares_a_contained_one_shot() -> None:
    overlay = _overlay(CONFIGURE_OVERLAY)
    service = overlay["services"]["wp-cli-configure"]
    assert service["image"].startswith("wordpress:cli-")
    assert service["user"] == "33:33"
    assert "private" in service["networks"]
    assert "wordpress_data:/var/www/html" in service["volumes"]
    assert service["restart"] == "no"
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["entrypoint"] == ["/bin/sh", "/wp-aio/hooks/configure_wordpress.sh"]
    assert "WP_AIO_DOMAINS" in service["environment"]


# --------------------------------------------------------------------------
# 4. init hook: idempotency is enforced by the SCRIPT, not by `repeat`
# --------------------------------------------------------------------------


# The stub is `bash`, not `sh`, for one reason: `wp search-replace` is a PLAIN
# string replace over stored rows, and the simulated case below has to behave
# the same way (a later pass may match what an earlier pass just wrote, which
# is exactly the cutover bug under test). bash's `${var//pat/rep}` is a literal
# replace; a sed/awk one would be a regex on the dots of a hostname.
_STUB_WP = """#!/usr/bin/env bash
printf '%s [admin-password:%s]\\n' "$*" "${WP_AIO_ADMIN_PASSWORD:+present}" >> "$STUB_LOG"
case "$1 $2" in
  "core is-installed") exit "${STUB_INSTALLED_EXIT:-1}" ;;
  "db check") exit 0 ;;
  "core install") printf 'home=%s\\n' "https://${STUB_JUST_INSTALLED_HOST:-canonical.example}" > "$STUB_STATE" ;;
  "option get") case "$3" in home|siteurl) sed -n "s/^$3=//p" "$STUB_STATE" 2>/dev/null ;; esac ;;
  "option update") case "$3" in home|siteurl) printf '%s=%s\\n' "$3" "$4" >> "$STUB_STATE" ;; esac ;;
  "plugin install") exit "${STUB_PLUGIN_EXIT:-0}" ;;
  "import "*) exit "${STUB_IMPORT_EXIT:-0}" ;;
esac
case "$1" in
  search-replace)
    # Same literal replace the real command performs, applied to STUB_CONTENT so
    # a test can read the resulting rows instead of guessing from the argv.
    if [ -n "${STUB_CONTENT:-}" ] && [ -f "$STUB_CONTENT" ]; then
      _rows=$(<"$STUB_CONTENT")
      printf '%s\\n' "${_rows//"$2"/"$3"}" > "$STUB_CONTENT"
    fi
    exit "${STUB_SEARCH_REPLACE_EXIT:-0}" ;;
esac
exit 0
"""


def _stub_wp(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "wp"
    stub.write_text(_STUB_WP, encoding="utf-8")
    stub.chmod(0o755)
    state_dir = tmp_path / "state"
    state_dir.mkdir(mode=0o777, exist_ok=True)
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(tmp_path / "wp.log"),
        "STUB_STATE": str(tmp_path / "wp.state"),
        "WP_AIO_STATE_DIR": str(state_dir),
        "WP_AIO_CANONICAL_HOST": "canonical.example",
        "WP_AIO_ADMIN_USER": "siteadmin",
        "WP_AIO_ADMIN_PASSWORD": "stub-only-not-a-secret",
        "WP_AIO_ADMIN_EMAIL": "siteadmin@canonical.example",
        "WP_AIO_TITLE": "A generic site",
        "WP_AIO_DB_RETRIES": "2",
        "WP_AIO_DB_INTERVAL": "0",
    }
    return state_dir, env


def _run_hook(script: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(script)], env={**os.environ, **env}, capture_output=True, text=True, timeout=120
    )


def _wp_calls(tmp_path: Path) -> list[str]:
    log = tmp_path / "wp.log"
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


def _receipt(state_dir: Path, mode: str) -> dict[str, str]:
    path = state_dir / f"{mode}.receipt"
    assert path.is_file(), f"no receipt written at {path}"
    return dict(
        line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line
    )


def test_init_hook_is_idempotent_when_core_is_installed(tmp_path: Path) -> None:
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "0"
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    calls = _wp_calls(tmp_path)
    assert any(call.startswith("core is-installed") for call in calls), (
        "the script must probe with `wp core is-installed`"
    )
    assert not [call for call in calls if call.startswith("core install")], (
        "an installed site must never be re-installed"
    )
    receipt = _receipt(state_dir, "init")
    assert receipt["STATUS"] == "ok"
    assert receipt["STEP"] == "probe-installed"


def test_init_hook_installs_an_empty_site(tmp_path: Path) -> None:
    """Witness for the guard: the only difference is the probe's exit status."""
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "1"
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    calls = _wp_calls(tmp_path)
    assert any(call.startswith("core install") for call in calls)
    receipt = _receipt(state_dir, "init")
    assert receipt["STATUS"] == "ok"
    assert receipt["INSTALLED"] == "yes"


def test_init_hook_refuses_loudly_when_the_importer_cannot_install(tmp_path: Path) -> None:
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "1"
    env["STUB_PLUGIN_EXIT"] = "1"
    export = tmp_path / "export.xml"
    export.write_text("<rss/>", encoding="utf-8")
    env["WP_AIO_IMPORT_FILE"] = str(export)
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode != 0, "a failed import must never look like success"
    receipt = _receipt(state_dir, "init")
    assert receipt["STATUS"] == "failed"
    assert receipt["STEP"] == "importer-install"


def test_init_hook_unshadows_the_admin_password_after_core_install(tmp_path: Path) -> None:
    """The secret is needed ONCE, and the job's env is what a stopped job keeps.

    CIU injects `expose_env` into the compose process for every mode, so the
    admin credential sits in this container's environment; `wp core install`
    is its only consumer and every later call (importer install, import,
    search-replace, option update) runs fine without it.
    """
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "1"
    export = tmp_path / "export.xml"
    export.write_text("<rss/>", encoding="utf-8")
    env["WP_AIO_IMPORT_FILE"] = str(export)
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    calls = _wp_calls(tmp_path)
    install = next(i for i, call in enumerate(calls) if call.startswith("core install"))
    assert "[admin-password:present]" in calls[install], f"the install needs the secret: {calls}"
    later = calls[install + 1:]
    assert later, "the run must still make later wp calls, or this witness proves nothing"
    leaked = [call for call in later if "[admin-password:present]" in call]
    assert leaked == [], f"the admin secret outlived `wp core install`: {leaked}"


def test_init_hook_pins_the_importer_version(tmp_path: Path) -> None:
    """A floating `wp plugin install` runs whatever wordpress.org serves next.

    The importer runs inside the job that has egress, so an unpinned version is
    a supply-chain input nobody reviewed. 0.9.7 is what the acceptance run
    installed (the live init log).
    """
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "1"
    export = tmp_path / "export.xml"
    export.write_text("<rss/>", encoding="utf-8")
    env["WP_AIO_IMPORT_FILE"] = str(export)
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    installs = [call for call in _wp_calls(tmp_path) if call.startswith("plugin install wordpress-importer")]
    assert installs, _wp_calls(tmp_path)
    unpinned = [call for call in installs if "--version=0.9.7" not in call]
    assert unpinned == [], f"the importer must be pinned, not floating: {unpinned}"


# --------------------------------------------------------------------------
# 4b. the cutover passes: a bare-host pass re-matches its own output (finding 2)
# --------------------------------------------------------------------------

# The stored rows a cutover has to fix: one scheme-qualified link to the old
# host and one protocol-relative reference, which no scheme pass can catch.
_CONTENT = 'https://{origin}/a-page\n<img src="//{origin}/logo.png">\n'


def _cutover_content(tmp_path: Path, origin: str) -> Path:
    path = tmp_path / "content.txt"
    path.write_text(_CONTENT.format(origin=origin), encoding="utf-8")
    return path


def _configured_env(tmp_path: Path, canonical: str, domains: str) -> tuple[Path, dict[str, str]]:
    """An installed site + a generated drop-in, the two preconditions of configure."""
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "0"
    env["WP_AIO_CANONICAL_HOST"] = canonical
    env["WP_AIO_DOMAINS"] = domains
    env["STUB_CONTENT"] = str(tmp_path / "content.txt")
    mu_plugin = state_dir / "wp-aio-urls.php"
    mu_plugin.write_text("<?php // generated\n", encoding="utf-8")
    env["WP_AIO_MU_PLUGIN_SOURCE"] = str(mu_plugin)
    env["WP_AIO_WP_ROOT"] = str(tmp_path / "html")
    (tmp_path / "html/wp-content/mu-plugins").mkdir(parents=True, exist_ok=True)
    return state_dir, env


def _init_cutover_env(tmp_path: Path, canonical: str, origin: str) -> tuple[Path, dict[str, str]]:
    """An uninstalled site plus a WXR export whose source origin is `origin`."""
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "1"
    env["WP_AIO_CANONICAL_HOST"] = canonical
    env["STUB_CONTENT"] = str(tmp_path / "content.txt")
    env["STUB_JUST_INSTALLED_HOST"] = origin
    _cutover_content(tmp_path, origin)
    export = tmp_path / "export.xml"
    export.write_text(
        f"<rss><wp:base_site_url>https://{origin}</wp:base_site_url></rss>\n", encoding="utf-8"
    )
    env["WP_AIO_IMPORT_FILE"] = str(export)
    return state_dir, env


def test_init_cutover_never_mints_a_double_prefix(tmp_path: Path) -> None:
    """The `www` cutover: old host `example.com`, canonical `www.example.com`.

    Passes 1-2 rewrite the scheme-qualified link to `https://www.example.com`;
    a third pass matching the BARE host re-matches that output and produces
    `https://www.www.example.com` (measured by simulation). The replacement
    must catch `//example.com` without matching `//www.example.com`.
    """
    state_dir, env = _init_cutover_env(tmp_path, canonical="www.example.com", origin="example.com")
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    rows = (tmp_path / "content.txt").read_text(encoding="utf-8")
    assert "www.www" not in rows, f"the bare-host pass re-matched its own output: {rows}"
    assert "https://www.example.com/a-page" in rows, rows
    assert "//www.example.com/logo.png" in rows, f"a protocol-relative reference must still be caught: {rows}"
    assert [call for call in _wp_calls(tmp_path) if call.startswith("search-replace example.com ")] == [], (
        "no pass may replace the bare host: it re-matches the canonical it just wrote"
    )


def test_init_cutover_upgrades_a_plain_http_canonical(tmp_path: Path) -> None:
    """`host == canonical` is not a reason to skip the http->https pass."""
    state_dir, env = _init_cutover_env(tmp_path, canonical="www.example.com", origin="www.example.com")
    (tmp_path / "content.txt").write_text("http://www.example.com/a-page\n", encoding="utf-8")
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    rows = (tmp_path / "content.txt").read_text(encoding="utf-8")
    assert "http://www.example.com" not in rows, f"the stored plain-HTTP canonical was never upgraded: {rows}"
    assert "https://www.example.com/a-page" in rows, rows


def test_configure_cutover_never_mints_a_double_prefix(tmp_path: Path) -> None:
    state_dir, env = _configured_env(tmp_path, "www.example.com", "www.example.com example.com")
    _cutover_content(tmp_path, "example.com")
    (Path(env["STUB_STATE"])).write_text(
        "home=https://example.com\nsiteurl=https://example.com\n", encoding="utf-8"
    )
    result = _run_hook(CONFIGURE_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    rows = (tmp_path / "content.txt").read_text(encoding="utf-8")
    assert "www.www" not in rows, f"the bare-host pass re-matched its own output: {rows}"
    assert "https://www.example.com/a-page" in rows, rows
    assert [call for call in _wp_calls(tmp_path) if call.startswith("search-replace example.com ")] == [], (
        "no pass may replace the bare host: it re-matches the canonical it just wrote"
    )


def test_configure_upgrades_a_plain_http_canonical(tmp_path: Path) -> None:
    """A stored `http://canonical` link is still a stale origin after configure."""
    state_dir, env = _configured_env(tmp_path, "www.example.com", "www.example.com")
    (tmp_path / "content.txt").write_text("http://www.example.com/a-page\n", encoding="utf-8")
    (Path(env["STUB_STATE"])).write_text(
        "home=http://www.example.com\nsiteurl=http://www.example.com\n", encoding="utf-8"
    )
    result = _run_hook(CONFIGURE_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    rows = (tmp_path / "content.txt").read_text(encoding="utf-8")
    assert "http://www.example.com" not in rows, f"the stored plain-HTTP canonical was never upgraded: {rows}"
    assert any(
        call.startswith("search-replace http://www.example.com https://www.example.com")
        for call in _wp_calls(tmp_path)
    ), _wp_calls(tmp_path)


def test_init_hook_refuses_a_second_import_on_an_installed_site(tmp_path: Path) -> None:
    """Re-`init --export` performed NO import and still reported success (finding 3).

    The natural retry for a first import that failed after `wp core install` is
    `init --export` again; the probe saw "installed", wrote `STATUS=ok` with
    `IMPORTED=no` and the wrapper printed "init ok". A second import cannot
    happen on an installed site, so the job must refuse and say what would work.
    """
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "0"
    export = tmp_path / "export.xml"
    export.write_text("<rss/>", encoding="utf-8")
    env["WP_AIO_IMPORT_FILE"] = str(export)
    result = _run_hook(INIT_HOOK, env)
    assert result.returncode != 0, "a refused import must never look like success"
    receipt = _receipt(state_dir, "init")
    assert receipt["STATUS"] == "failed", f"the receipt still claims success: {receipt}"
    assert receipt["STEP"] == "probe-installed"
    assert receipt["IMPORTED"] == "no", "no import was performed, so the receipt must say so"
    message = (state_dir / "init.log").read_text(encoding="utf-8")
    assert "fresh volume" in message.lower(), f"the refusal must name the way out: {message}"
    assert "wp import" in message, message


# --------------------------------------------------------------------------
# 5. configure: allowlist / Host-injection guard
# --------------------------------------------------------------------------


def test_allowlist_derives_urls_only_for_allowlisted_hosts() -> None:
    urls = _urls()
    allowed = ["alpha.example", "beta.example"]
    php = urls.render_mu_plugin(allowed)
    assert "evil.example" not in php, "an unlisted host must never reach the drop-in"
    # the generated drop-in gates on membership, it does not merely list hosts
    assert re.search(r"in_array\(\s*\$_SERVER\['HTTP_HOST'\]|in_array\(\s*\$host", php), php
    assert "mu-plugins" in php or "add_filter" in php
    monkey = urls.derived_site_url("evil.example", allowed)
    assert monkey is None, "a Host outside the allowlist must not derive a URL"
    assert urls.derived_site_url("beta.example", allowed) == "https://beta.example"
    assert urls.render_mu_plugin(allowed) == php, "the generator is deterministic"


def test_configure_hook_is_idempotent_and_rewrites_only_stale_origins(tmp_path: Path) -> None:
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "0"
    (Path(env["STUB_STATE"])).write_text("home=https://old.example\nsiteurl=https://old.example\n", encoding="utf-8")
    mu_plugin = state_dir / "wp-aio-urls.php"
    mu_plugin.write_text("<?php // generated\n", encoding="utf-8")
    env["WP_AIO_DOMAINS"] = "old.example canonical.example"
    env["WP_AIO_MU_PLUGIN_SOURCE"] = str(mu_plugin)
    env["WP_AIO_WP_ROOT"] = str(tmp_path / "html")
    (tmp_path / "html/wp-content/mu-plugins").mkdir(parents=True)
    result = _run_hook(CONFIGURE_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    calls = _wp_calls(tmp_path)
    assert any("search-replace http://old.example" in call for call in calls), calls
    assert (tmp_path / "html/wp-content/mu-plugins/wp-aio-urls.php").is_file()
    assert _receipt(state_dir, "configure")["STATUS"] == "ok"

    # Second run with the same domain set: the site is already canonical, so the
    # stored data must be untouched. The canonical host is never rewritten into
    # itself -- that is the skip guard, not a no-op call that happens to report
    # zero rows. The plain-HTTP pass is the one exception: `http://canonical` is
    # still a stale stored origin, so it runs and finds nothing to change here.
    (tmp_path / "wp.log").write_text("", encoding="utf-8")
    (Path(env["STUB_STATE"])).write_text(
        "home=https://canonical.example\nsiteurl=https://canonical.example\n", encoding="utf-8"
    )
    drop_in = (tmp_path / "html/wp-content/mu-plugins/wp-aio-urls.php").read_bytes()
    result = _run_hook(CONFIGURE_HOOK, env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    calls = _wp_calls(tmp_path)
    forbidden = [
        call for call in calls
        if call.startswith(("search-replace https://canonical.example",
                            "search-replace //canonical.example",
                            "search-replace canonical.example"))
    ]
    assert forbidden == [], f"the canonical host must never be rewritten into itself: {calls}"
    assert any(
        call.startswith("search-replace http://canonical.example https://canonical.example")
        for call in calls
    ), f"a repeat must still upgrade a stored plain-HTTP canonical: {calls}"
    state = dict(
        line.split("=", 1)
        for line in (Path(env["STUB_STATE"])).read_text(encoding="utf-8").splitlines() if "=" in line
    )
    assert state == {"home": "https://canonical.example", "siteurl": "https://canonical.example"}, (
        "a second configure must leave the stored URLs unchanged"
    )
    assert (tmp_path / "html/wp-content/mu-plugins/wp-aio-urls.php").read_bytes() == drop_in, (
        "the drop-in must not change when the domain set has not changed"
    )
    assert _receipt(state_dir, "configure")["STATUS"] == "ok"


# --------------------------------------------------------------------------
# 6. wrapper: help, refusals, no container start on a refusal
# --------------------------------------------------------------------------


# The stub CIU announces the merged overlay exactly as CIU does and, when
# STUB_CIU_RECEIPT_MODE names the mode being run, writes that mode's receipt
# into the wrapper's state directory -- that is how a test lets a one-shot
# "finish". STUB_CIU_RECEIPT_MODE unset means the job never finishes.
_STUB_CIU = """#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_CIU_LOG"
if [ "$1 $2" = "up --mode" ]; then
  printf '[INFO] [CIU-249] mode %s: merged ciu.compose.%s.yml.j2\\n' "$3" "$3"
  if [ -n "${STUB_CIU_RECEIPT_MODE:-}" ] && [ "$3" = "$STUB_CIU_RECEIPT_MODE" ]; then
    mkdir -p "$STUB_CIU_RECEIPT_DIR"
    printf 'MODE=%s\\nSTATUS=%s\\nSTEP=done\\nINSTALLED=yes\\nIMPORTED=no\\n' \
      "$3" "${STUB_CIU_RECEIPT_STATUS:-ok}" > "$STUB_CIU_RECEIPT_DIR/$3.receipt"
  fi
fi
exit 0
"""


def _run_dir(tmp_path: Path) -> Path:
    """The wrapper's one-shot state directory, pointed away from the checkout."""
    return tmp_path / "run"


def _wrapper_env(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "ciu"
    stub.write_text(_STUB_CIU, encoding="utf-8")
    stub.chmod(0o755)
    return {"PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_CIU_LOG": str(tmp_path / "ciu.log"),
            "WP_AIO_CIU": "ciu", "WP_AIO_POLL_INTERVAL": "1",
            # A wrapper test must never write a live checkout's `.ciu`: receipts,
            # logs and domains.env all land in this scratch tree instead.
            "WP_AIO_RUN_DIR": str(_run_dir(tmp_path)),
            "STUB_CIU_RECEIPT_DIR": str(_run_dir(tmp_path))}


def _init_receipt(
    tmp_path: Path, status: str = "ok", *, step: str = "done",
    installed: str = "yes", imported: str = "no",
) -> None:
    run_dir = _run_dir(tmp_path)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "init.receipt").write_text(
        f"MODE=init\nSTATUS={status}\nSTEP={step}\nINSTALLED={installed}\nIMPORTED={imported}\n"
        "CANONICAL=alpha.example\n",
        encoding="utf-8",
    )


def _ciu_calls(tmp_path: Path) -> list[str]:
    log = tmp_path / "ciu.log"
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


@pytest.mark.parametrize("argv", (["--help"], ["init", "--help"], ["configure", "--help"],
                                 ["status", "--help"], ["up", "--help"]))
def test_wrapper_help_works(argv: list[str]) -> None:
    result = subprocess.run(["bash", str(BOOTSTRAP), *argv], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "usage" in result.stdout.lower()


def test_wrapper_refuses_a_missing_export_file(tmp_path: Path) -> None:
    env = _wrapper_env(tmp_path)
    missing = tmp_path / "no-such-export.xml"
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "init", "--export", str(missing)],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    assert "no-such-export.xml" in (result.stdout + result.stderr)
    assert _ciu_calls(tmp_path) == [], "a refused export must not start anything"


def test_wrapper_refuses_a_domain_that_is_not_a_bare_hostname(tmp_path: Path) -> None:
    env = _wrapper_env(tmp_path)
    for bad in ("https://site.example/path", "site.example:8443", "localhost", "-bad.example", "two words.example"):
        result = subprocess.run(
            ["bash", str(BOOTSTRAP), "configure", "--domain", bad],
            env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
        )
        assert result.returncode != 0, f"{bad!r} must be refused"
        assert bad in (result.stdout + result.stderr), "the refusal must name the offending value"
    assert _ciu_calls(tmp_path) == [], "a refused domain must not start anything"


def test_configure_hook_refuses_an_empty_domain_set(tmp_path: Path) -> None:
    state_dir, env = _stub_wp(tmp_path)
    env["STUB_INSTALLED_EXIT"] = "0"
    env["WP_AIO_DOMAINS"] = "  "
    mu_plugin = state_dir / "wp-aio-urls.php"
    mu_plugin.write_text("<?php // generated\n", encoding="utf-8")
    env["WP_AIO_MU_PLUGIN_SOURCE"] = str(mu_plugin)
    env["WP_AIO_WP_ROOT"] = str(tmp_path / "html")
    (tmp_path / "html/wp-content/mu-plugins").mkdir(parents=True)
    result = _run_hook(CONFIGURE_HOOK, env)
    assert result.returncode != 0, "an empty domain set must refuse, not install a no-op drop-in"
    assert _receipt(state_dir, "configure")["STEP"] == "domain-set"
    assert not (tmp_path / "html/wp-content/mu-plugins/wp-aio-urls.php").exists()


def test_wrapper_reports_a_mode_whose_one_shot_never_finished(tmp_path: Path) -> None:
    """The receipt is the postcondition: CIU-249 has none, so the wrapper owns it."""
    env = _wrapper_env(tmp_path)
    env["WP_AIO_CONFIGURE_TIMEOUT"] = "1"
    env["WP_AIO_POLL_INTERVAL"] = "1"
    _init_receipt(tmp_path)
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "configure", "--domain", "alpha.example"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0, "an unfinished one-shot must never report success"
    assert "wrote no receipt" in (result.stdout + result.stderr)
    assert any("--mode configure" in call for call in _ciu_calls(tmp_path))
    # The validated domain set is recorded BEFORE the mode runs, so `status`
    # and a later `up` never lose the applied domains.
    domains = _run_dir(tmp_path) / "domains.env"
    assert domains.is_file()
    assert stat.S_IMODE(domains.stat().st_mode) & 0o077 == 0, "the domain record is not world-readable"
    assert "alpha.example" in domains.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# 7. configure publishes only after its postcondition exists (finding 1)
# --------------------------------------------------------------------------


def test_configure_mode_render_is_private_until_the_job_succeeded() -> None:
    """`configure` is not a publication event: it is a rewrite with a postcondition.

    Publishing is `mode_name == 'normal'`. A `configure` over an uninstalled or
    half-rewritten site must not answer `/wp-admin/install.php` on the edge, so
    the mode render is as private as `init` and the wrapper publishes with the
    normal `ciu up` only after the job's receipt says ok.
    """
    compose = _compose("configure")
    label_keys = {str(key).lower() for key in (compose["services"]["wordpress"].get("labels") or {})}
    assert not [key for key in label_keys if "traefik" in key], (
        f"the configure render must publish nothing: {label_keys}"
    )
    assert compose["services"]["wordpress"]["networks"] == ["private"]
    on_ingress = [name for name, service in compose["services"].items()
                  if "ingress_public" in set(service.get("networks", []))]
    assert on_ingress == [], f"no service may join the ingress network in configure: {on_ingress}"


@pytest.mark.parametrize("receipt", (None, "failed"))
def test_wrapper_configure_refuses_before_a_successful_init(tmp_path: Path, receipt: str | None) -> None:
    """The wrapper refuses to configure what `init` never installed."""
    env = _wrapper_env(tmp_path)
    env["WP_AIO_CONFIGURE_TIMEOUT"] = "1"
    if receipt is not None:
        _init_receipt(tmp_path, status=receipt)
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "configure", "--domain", "alpha.example"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    assert "init" in (result.stdout + result.stderr).lower()
    assert _ciu_calls(tmp_path) == [], "configure must start nothing before init has succeeded"
    assert not (_run_dir(tmp_path) / "domains.env").exists(), (
        "a refused configure must not record a domain set"
    )


def test_wrapper_publishes_only_after_the_configure_job_succeeded(tmp_path: Path) -> None:
    """Private mode first, normal `up` second -- in that order."""
    env = _wrapper_env(tmp_path)
    env["STUB_CIU_RECEIPT_MODE"] = "configure"
    _init_receipt(tmp_path)
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "configure", "--domain", "alpha.example"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert _ciu_calls(tmp_path) == ["up --mode configure", "up"], (
        "the rewrite runs privately, and only its receipt unlocks the publishing `up`"
    )
    assert (_run_dir(tmp_path) / "domains.env").is_file()


def test_wrapper_state_dir_is_not_the_live_checkout(tmp_path: Path) -> None:
    """Finding 7: a wrapper test must never rewrite a live checkout's `.ciu`."""
    live = PROJECT / ".ciu" / "wp-aio" / "run"
    before = sorted((p.name, p.stat().st_mtime_ns) for p in live.glob("*")) if live.is_dir() else []
    env = _wrapper_env(tmp_path)
    env["WP_AIO_CONFIGURE_TIMEOUT"] = "1"
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "configure", "--domain", "alpha.example"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode != 0
    after = sorted((p.name, p.stat().st_mtime_ns) for p in live.glob("*")) if live.is_dir() else []
    assert after == before, f"the wrapper wrote the checkout's live state directory: {set(after) - set(before)}"


# --------------------------------------------------------------------------
# 8. what the wrapper prints: the receipt's own fields (finding 3)
# --------------------------------------------------------------------------


def test_wrapper_init_prints_the_install_fields(tmp_path: Path) -> None:
    """`init ok (step: ...)` says a step finished, not what the run did."""
    env = _wrapper_env(tmp_path)
    env["STUB_CIU_RECEIPT_MODE"] = "init"
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "init"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    out = result.stdout + result.stderr
    for field in ("mode=init", "installed=yes", "imported=no"):
        assert field in out, f"{field} must be printed from the receipt: {out}"


def test_wrapper_status_reports_what_the_receipts_actually_say(tmp_path: Path) -> None:
    env = _wrapper_env(tmp_path)
    _init_receipt(tmp_path, status="failed", step="probe-installed", imported="no")
    result = subprocess.run(
        ["bash", str(BOOTSTRAP), "status"],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=120,
    )
    out = result.stdout + result.stderr
    assert "last init: failed" in out, out
    for field in ("mode=init", "installed=yes", "imported=no"):
        assert field in out, f"status must report the receipt's own fields: {out}"


# --------------------------------------------------------------------------
# 9. where the exposed secret actually reaches (finding 6)
# --------------------------------------------------------------------------


def test_the_exposed_secret_is_documented_as_reaching_every_mode() -> None:
    """`expose_env` is not scoped to a mode; the docs said it was."""
    defaults = DEFAULTS.read_text(encoding="utf-8")
    assert "init one-shot only" not in defaults, "the exposure is not init-only"
    assert "every mode" in defaults.lower(), (
        "the secrets comment must say CIU injects expose_env for EVERY mode"
    )
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    assert "exposed only to the containers that need them" not in readme
    assert "every mode" in readme.lower(), (
        "the README must say the compose process gets the secret on every mode"
    )
