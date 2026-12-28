#!/usr/bin/env python3
"""``ctl-templates`` -- packaged prompt templates (``agctl.controller.templates``) for the wrappers.

The role rule paragraphs and the E-021 voluntary-yield block live in the versioned packaged
blocks under ``agctl/src/agctl/templates/blocks/`` and are composed by
``agctl.controller.templates``. This stdlib-only helper prints their delivered text for a shell
wrapper, so the wrapper keeps its byte-identical flat-file fallback when this helper or the agctl
source is not beside it (the deployed flat tree, or a copied fixture kit).

Subcommands (exit 0 and the exact text on stdout, with no newline added beyond the text itself):

  rules <role> <workflow>           the rule paragraph ``templates.compose(role, workflow).text()``
                                    (implementer/implement, reviewer/review,
                                    series-reviewer/series-review)
  yield <run> <prime> <soft> <hard> the rendered E-021 yield block ALONE -- the text a wrapper
                                    appends after the rule paragraph and the report line

``AGCTL_SRC`` names the agctl source root for a copied kit that has none beside it (the same
override ``lib.sh`` ``controller_agctl_src`` honours); unset, the source resolved is
``<repo>/agctl/src`` beside this script's controller kit.

Exit codes: 0 printed; 2 refusal (bad usage, a role/workflow pair outside the table, or a block
that cannot be composed); 3 the agctl source is not available (the wrapper's cue to use its own
flat ``$SCRIPT_DIR/<rule>.md`` fallback).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SOURCE_VAR = "AGCTL_SRC"
USAGE = "usage: ctl-templates.py {rules <role> <workflow>|yield <run> <prime> <soft> <hard>}"


def _source_root() -> Path:
    """The agctl source root: ``AGCTL_SRC`` when set, else ``agctl/src`` beside the kit."""

    override = os.environ.get(SOURCE_VAR, "").strip()
    if override:
        return Path(override)
    return SCRIPT_DIR.parents[1] / "agctl" / "src"


def _load():
    """(templates, ConfigError) from the agctl source, or None when it is not available."""

    root = _source_root()
    module_file = root / "agctl" / "controller" / "templates.py"
    if not module_file.is_file():
        print(f"ctl-templates: the agctl source is not available at {root}", file=sys.stderr)
        return None
    source = str(root)
    if source not in sys.path:
        sys.path.insert(0, source)
    try:
        from agctl.config import ConfigError
        from agctl.controller import templates
    except Exception as error:  # noqa: BLE001 - any import failure is the same unavailability
        print(
            f"ctl-templates: cannot import agctl.controller.templates from {root}: {error}",
            file=sys.stderr,
        )
        return None
    return templates, ConfigError


def main(argv: list[str]) -> int:
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command = argv[0] if argv else ""
    if command == "rules" and len(argv) == 3:
        loaded = _load()
        if loaded is None:
            return 3
        templates, ConfigError = loaded
        try:
            text = templates.compose(argv[1], argv[2]).text()
        except ConfigError as error:
            print(f"ctl-templates: {error}", file=sys.stderr)
            return 2
        sys.stdout.write(text)
        return 0
    if command == "yield" and len(argv) == 5:
        loaded = _load()
        if loaded is None:
            return 3
        templates, ConfigError = loaded
        values = {
            "E021_RUN": argv[1],
            "E021_PRIME": argv[2],
            "E021_SOFT": argv[3],
            "E021_HARD": argv[4],
        }
        try:
            text = templates.render_block(templates.YIELD_BLOCK, values)
        except ConfigError as error:
            print(f"ctl-templates: {error}", file=sys.stderr)
            return 2
        sys.stdout.write(text)
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
