"""Diagnostics for the domain layer.

All output goes through the logger that cli-extended installs (`wpsalvage`), so
severity rendering, redaction, --quiet and --log-level are owned in one place by
the CLI contract instead of by this package.
"""

from __future__ import annotations

import logging

LOG = logging.getLogger("wpsalvage")


def debug(msg: str, *args) -> None:
    LOG.debug(msg, *args)


def info(msg: str, *args) -> None:
    LOG.info(msg, *args)


def warn(msg: str, *args, hint: str | None = None) -> None:
    LOG.warning(msg, *args, extra={"hint": hint} if hint else None)


def error(msg: str, *args, hint: str | None = None) -> None:
    LOG.error(msg, *args, extra={"hint": hint} if hint else None)
