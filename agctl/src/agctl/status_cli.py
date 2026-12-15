"""``agctl status`` verbs: the live, read-only availability view (AGC-6).

DESIGN §5.3 names the CLI as non-flat: `agctl status providers` shows provider and account
rows, and it is the surface that carries the per-model effort set from the harness's own
introspection (§5.4 source 2). The reasoning for why this waited until the RPC adapter
existed is in AGC-6: an `unknown`-only surface promises more than it answers.

This module holds only the delegated registry; the payload and the live probe live in
`cli.py` beside `providers_payload`/`routes_payload`, which read the same two registries.
"""

from __future__ import annotations

from cli_extended import CliIdentity, CliRegistry, OptionSpec, VerbSpec

from .config import ConfigError


def build_status_cli(parent_identity: CliIdentity, handlers: dict[str, object]):
    """Build the delegated child registry used by ``agctl status``.

    `handlers` is passed in rather than imported: `cli.py` owns the views and this module
    owns the surface, which keeps the delegation acyclic (the same shape `jobs_cli` uses).
    """

    identity = CliIdentity(
        parent_identity.name,
        parent_identity.version,
        "agent control: live status",
        "agctl",
    )
    registry = CliRegistry(
        identity,
        prog="agctl status",
        description=(
            "Live, read-only views of what the estate ACTUALLY offers -- the configured route "
            "tuple beside the effort set the harness itself reported (DESIGN section 5.3)."
        ),
        logging_logger="agctl",
        unexpected_exceptions="report",
        # A registry refusal is a CONFIGURATION fact (exit 2), the same one every other
        # registry-reading verb reports: an unregistered provider or an account its provider
        # does not declare. Without this the loader's refusal escapes as an unexpected
        # exception and exits 1, which reads to a caller as "the tool crashed".
        expected_exceptions=(ConfigError,),
    )
    registry.register(
        VerbSpec(
            "providers",
            description="each route's configured model/effort beside the LIVE effort set the "
            "harness reports for that model, with `unknown` and its reason where it cannot "
            "answer (AGC-6; read-only, no generation)",
            group="EXPLORATION",
            examples=(
                "agctl status providers",
                "agctl status providers --json",
                "agctl status providers --registry ~/controller/routes.toml",
            ),
            include_progress=False,
            options=(
                OptionSpec(
                    ("--registry",),
                    "the routes.toml to read (default: $CONTROLLER_HOME/routes.toml); its "
                    "neighbour providers.toml is resolved beside it",
                    group="INPUT",
                    metavar="PATH",
                ),
            ),
            handler=handlers["providers"],
        )
    )
    return registry.build()
