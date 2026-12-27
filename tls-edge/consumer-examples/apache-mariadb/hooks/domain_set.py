"""Host-side domain-set validation for `bootstrap.sh configure`.

Validates the operator's `--domain` list as bare DNS hostnames (the same rule
`hooks/validate_public_host.py` applies to the rendered `public_hosts`),
deduplicates preserving order, and names the FIRST domain canonical. Nothing is
committed: the applied set lives in the checkout's ignored `.ciu/` state.

Usage (called by `bootstrap.sh`; not part of the container contract):

    domain_set.py --hosts "a.example b.example" --show
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:  # imported as a package (`hooks.domain_set`)
    from .validate_public_host import is_bare_hostname
except ImportError:  # run as a file: `python3 hooks/domain_set.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from validate_public_host import is_bare_hostname

_SEPARATORS = re.compile(r"[,\s]+")


def parse_domains(values: str | list[str]) -> list[str]:
    """Validate and de-duplicate the domain set, preserving the operator's order.

    Order is the contract: the FIRST entry is the canonical domain.
    """
    if isinstance(values, str):
        raw = [item for item in _SEPARATORS.split(values) if item]
    else:
        raw = [item for item in values if item]
    if not raw:
        raise ValueError("no --domain was supplied; at least one domain is required")
    domains: list[str] = []
    for entry in raw:
        if not is_bare_hostname(entry):
            raise ValueError(
                f"refusing domain {entry!r}: expected a bare DNS hostname "
                "(no scheme, port, path or space), e.g. site.example"
            )
        if entry.lower() not in domains:
            domains.append(entry.lower())
    return domains


def canonical_domain(domains: list[str]) -> str:
    """The first supplied domain."""
    return domains[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="apache-mariadb domain set")
    parser.add_argument("--hosts", default="", help="the domain set (space or comma separated)")
    parser.add_argument("--show", action="store_true", help="print the canonical domain and the set")
    args = parser.parse_args(argv)
    try:
        domains = parse_domains(args.hosts)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.show:
        print(f"canonical: {canonical_domain(domains)}")
        print(f"hosts: {' '.join(domains)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
