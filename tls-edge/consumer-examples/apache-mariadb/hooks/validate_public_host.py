"""Validate the public host before CIU renders or starts this stack."""
from __future__ import annotations

import ipaddress
import re
from typing import Any

_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_HOST_SEPARATORS = re.compile(r"[,\s]+")


def is_bare_hostname(value: Any) -> bool:
    """True for a bare DNS hostname: LABEL.LABEL..., no scheme, port or path."""
    if not isinstance(value, str) or not value or len(value) > 253:
        return False
    labels = value.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return True
    return False


def validate_hosts(value: Any, *, field: str) -> list[str]:
    """Reject any entry of a space/comma separated domain set that is not bare.

    The set feeds the edge router rule (`Host(...)`) and the runtime Host
    display, so one bad entry would either break rendering or widen what the
    edge publishes. Empty is legitimate: it means "the stack's own fallback
    host only".
    """
    if value is None or value == "":
        return []
    if not isinstance(value, str):
        return [f"{field} must be a space or comma separated list of bare DNS hostnames"]
    findings: list[str] = []
    for entry in (item for item in _HOST_SEPARATORS.split(value) if item):
        if not is_bare_hostname(entry):
            findings.append(
                f"{field} entry {entry!r} must be a bare DNS hostname with no scheme, "
                "port, or path"
            )
    return findings


def validate_config(config: dict, ctx) -> list[str]:
    """Reject absent, URL-shaped, or otherwise invalid public host values."""
    public_host = config.get("apache_mariadb", {}).get("public_host")
    if not is_bare_hostname(public_host):
        return [
            "apache_mariadb.public_host must be a bare DNS hostname with no scheme, port, or "
            f"path; got {public_host!r}"
        ]
    return validate_hosts(
        config.get("apache_mariadb", {}).get("public_hosts"),
        field="apache_mariadb.public_hosts",
    )


def run(config: dict, ctx) -> dict:
    """Refuse to render with an invalid public host (the `pre_compose` hook).

    CIU calls this on every `ciu up`, and it is the ONLY validation `ciu up`
    performs: `validate_config` is otherwise reached just by the explicit
    `ciu check` preflight. A `PUBLIC_FQDN` carrying a port renders
    ``Host(`apache-mariadb.example.test:443`)``, which traefik cannot parse,
    and an unparseable rule DISCARDS THE WHOLE ROUTER, so the site answers 404
    on every host while `configure` writes an ok receipt. Raising here aborts
    the run before compose rendering.
    """
    findings = validate_config(config, ctx)
    if findings:
        raise ValueError("invalid public host: " + "; ".join(findings))
    return {}
