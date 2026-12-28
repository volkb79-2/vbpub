"""Stdlib-only entry point emitting the Node JSON projection of the controller snapshot.

Node consumers spawn this module through ``python3 -I -c <bootstrap> <agctl_src>`` (the same
one-liner lives in ``scripts/controller/pi-ctl/controller-config.mjs`` and in
``build-deploy-tree.sh``): the ``-c`` bootstrap puts the checkout's ``agctl/src`` on ``sys.path``
and calls :func:`main`. It needs neither ``cli_extended`` nor an installed wheel, so a bare
``python3`` (a pi extension pane, the deployed-tree builder) can project.

The document is ``agctl-controller-config/1`` (``controller_config.json_projection``). This
entry asserts the schema string and version before printing and refuses a credential-shaped
key name: the schema already refuses secret names, so a document carrying one is a defect of
the evaluator, never something to project.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Mapping, TextIO

from . import controller_config as cc
from .config import ConfigError


def build_document(
    env: Mapping[str, str] | None = None, warn=None
) -> dict[str, Any]:
    """The validated projection document; malformed schema or a secret-shaped key refuses."""

    snap = cc.snapshot(env=env, warn=warn)
    doc = cc.json_projection(snap)
    if doc.get("schema") != cc.JSON_PROJECTION_SCHEMA or doc.get("schema_version") != cc.SCHEMA_VERSION:
        raise ConfigError(
            "controller configuration projection: expected schema "
            f"{cc.JSON_PROJECTION_SCHEMA} version {cc.SCHEMA_VERSION}, got "
            f"{doc.get('schema')!r} version {doc.get('schema_version')!r}"
        )
    # The schema is closed, so a field key outside it is a defect of the evaluator; a
    # credential-shaped ENV name (the `is_secret_name` vocabulary the import preview uses on
    # env names) is refused even when it arrived through a schema key. Field keys themselves
    # are not tested by that regex: `context.worker.soft_tokens` is a token BUDGET, not a secret.
    flat = cc.flatten_schema()
    for key, item in doc["fields"].items():
        env_name = item.get("env")
        if env_name is not None and cc.is_secret_name(env_name):
            raise ConfigError(
                f"controller configuration projection: credential-shaped env name {env_name!r} refused"
            )
        if key not in flat and not key.startswith("context.keepalive.observed."):
            raise ConfigError(
                f"controller configuration projection: field {key!r} is not a schema key"
            )
    for derivation in doc["derivations"]:
        if cc.is_secret_name(derivation["env"].split("/")[0]):
            raise ConfigError(
                f"controller configuration projection: credential-shaped derivation env "
                f"{derivation['env']!r} refused"
            )
    return doc


def main(argv: list[str], stdout: TextIO, *, warn=None) -> int:
    """Print one projection document to ``stdout``; 0 on success, 2 on a refusal."""

    if argv:
        print(
            f"controller-config-projection: unexpected argument {argv[0]!r}",
            file=sys.stderr,
        )
        return 2
    try:
        doc = build_document(warn=warn)
    except ConfigError as error:
        print(f"controller-config-projection: {error}", file=sys.stderr)
        return 2
    stdout.write(json.dumps(doc) + "\n")
    stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], sys.stdout))
