"""Test-only entry point: build the CLI with a pinned identity.

The shipped ``main()`` resolves the version from distribution metadata or the
release tag (``CliIdentity.resolve``, no literal fallback), which is deliberately
unavailable in an untagged source checkout. Contract tests still need a working
surface, so they launch this helper and pin ``0.0.0`` here instead.
"""

from __future__ import annotations

import sys

from cli_extended import CliIdentity

from wpsalvage.cli import build_cli

IDENTITY = CliIdentity(
    name="wpsalvage",
    version="0.0.0",
    long_name="WordPress Salvage",
    command="wpsalvage",
)

raise SystemExit(build_cli(IDENTITY).run(argv=sys.argv[1:]))
