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
    allowlist, so one bad entry would either break rendering or widen the
    allowlist to something a Host header can forge. Empty is legitimate: it
    means "the stack's own default host only".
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
    public_host = config.get("wp_aio", {}).get("public_host")
    if not is_bare_hostname(public_host):
        return [
            "wp_aio.public_host must be a bare DNS hostname with no scheme, port, or path"
        ]
    return validate_hosts(
        config.get("wp_aio", {}).get("public_hosts"), field="wp_aio.public_hosts"
    )


def run(config: dict, ctx) -> dict:
    """The hook is validation-only; deployment behavior remains in Compose."""
    return {}
