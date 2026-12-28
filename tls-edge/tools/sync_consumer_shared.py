#!/usr/bin/env python3
"""Vendor the canonical consumer-example shared modules into each stack.

The canonical sources live in ``consumer-examples/shared/``; each standalone
consumer-example bundle carries byte-for-byte copies under its own ``hooks/``
directory so the bundle remains self-contained. Edit the canonical file, run
this tool, and commit the canonical file plus every vendored copy together.

Mapping::

    shared/csp_core.py    -> apache-mariadb/hooks/_csp_core.py
                          -> nginx-mariadb/hooks/_csp_core.py
    shared/import_core.py -> apache-mariadb/hooks/_import_core.py
                          -> nginx-mariadb/hooks/_import_core.py

With no arguments the four vendored copies are written byte-exact (mode 0644).
With ``--check`` the copies are compared byte-for-byte against the canonical
files and the command exits 1 naming any drifted path plus the fix command
(``python3 tls-edge/tools/sync_consumer_shared.py``).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED = ROOT / "consumer-examples" / "shared"
STACKS = ("apache-mariadb", "nginx-mariadb")
MAPPING = {
    "csp_core.py": "_csp_core.py",
    "import_core.py": "_import_core.py",
}


def _copies() -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    for canonical_name, vendored_name in MAPPING.items():
        canonical = SHARED / canonical_name
        for stack in STACKS:
            pairs.append((canonical, ROOT / "consumer-examples" / stack / "hooks" / vendored_name))
    return pairs


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args != ["--check"]:
        print("usage: sync_consumer_shared.py [--check]", file=sys.stderr)
        return 2
    pairs = _copies()
    if args == ["--check"]:
        drifted: list[str] = []
        for canonical, vendored in pairs:
            rel_vendored = vendored.relative_to(ROOT.parent).as_posix()
            if not canonical.is_file():
                drifted.append(f"missing canonical {canonical.relative_to(ROOT.parent).as_posix()}")
                continue
            if not vendored.is_file():
                drifted.append(f"missing copy {rel_vendored}")
                continue
            if canonical.read_bytes() != vendored.read_bytes():
                drifted.append(f"drifted copy {rel_vendored}")
        if drifted:
            for line in drifted:
                print(line, file=sys.stderr)
            print(
                "fix: python3 tls-edge/tools/sync_consumer_shared.py",
                file=sys.stderr,
            )
            return 1
        return 0
    for canonical, vendored in pairs:
        vendored.parent.mkdir(parents=True, exist_ok=True)
        vendored.write_bytes(canonical.read_bytes())
        vendored.chmod(0o644)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
