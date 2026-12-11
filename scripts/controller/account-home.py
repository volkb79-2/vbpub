#!/usr/bin/env python3
"""Resolve an account label to its home directory, from the ONE account registry.

Usage: account-home.py <harness:account> [registry]
Example: account-home.py codex:github2   ->  /home/vscode/.codex2

The registry is `model-defaults.json` beside this script (its `accounts` object).
Exit 2 when the account is unknown or the registry is unreadable: a launcher must
never guess a home, because guessing is how a turn lands on the wrong account.
"""
import json
import os
import sys


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print("usage: account-home.py <harness:account> [registry]", file=sys.stderr)
        return 2
    label = sys.argv[1]
    registry = sys.argv[2] if len(sys.argv) == 3 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "model-defaults.json")
    try:
        with open(registry, encoding="utf-8") as handle:
            config = json.load(handle)
    except OSError as exc:
        print(f"ERROR cannot read account registry {registry}: {exc}", file=sys.stderr)
        return 2
    account = (config.get("accounts") or {}).get(label)
    if not account or not account.get("home"):
        known = ", ".join(sorted((config.get("accounts") or {})))
        print(f"ERROR account {label!r} is not in {registry}; known: {known}", file=sys.stderr)
        return 2
    print(os.path.expanduser(account["home"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
