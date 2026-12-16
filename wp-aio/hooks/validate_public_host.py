"""Validate the public host before CIU renders or starts this stack."""
from __future__ import annotations

import ipaddress
import re
from typing import Any

_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def _bare_hostname(value: Any) -> bool:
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


def validate_config(config: dict, ctx) -> list[str]:
    """Reject absent, URL-shaped, or otherwise invalid public host values."""
    public_host = config.get("wp_aio", {}).get("public_host")
    if not _bare_hostname(public_host):
        return [
            "wp_aio.public_host must be a bare DNS hostname with no scheme, port, or path"
        ]
    return []


def run(config: dict, ctx) -> dict:
    """The hook is validation-only; deployment behavior remains in Compose."""
    return {}
