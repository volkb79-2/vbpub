#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2317 # the checks are an embedded python3 program, not shell
set -uo pipefail
# Step 7C C2: the shell-key REGEX scanner is replaced by three checks over the
# centralised typed controller configuration:
#
#   1. SCHEMA: every key declared in `.env.controller` is classified in
#      `agctl/src/agctl/controller-key-map.toml` (setting / derivation / external),
#      every setting binds a valid leaf of `agctl/src/agctl/controller.defaults.toml`,
#      no env binding is duplicated, and the wheel defaults validate against the
#      closed schema. The ONE evaluator (`agctl.controller_config`: load_key_map,
#      import_preview, snapshot) is called; no TOML parser is re-implemented here.
#   2. LIVE CONSUMER (the former dead-config check): every declared `.env.controller`
#      key must be named by a non-test controller code file (comment-masked text),
#      unless it carries a `# @external <why>` marker directly above it.
#   3. MUTATION OWNERSHIP: every production file under `scripts/controller` AND
#      every `agctl/src/agctl/**/*.py` module (excluding test-named files) must own
#      >=1 row in the manifest `mutate-sources.py` writes, or be named in the
#      documented exclusion list `tests/mutation-ownership-exclusions.txt` (a stale
#      exclusion is a failure). Controller entries in that file are relative to
#      `scripts/controller/`; agctl entries are repository-relative
#      (`agctl/src/agctl/...`). The auto-scope guard in `tests/test-suite-coverage.sh`
#      (DEC-011 / CTL-230) additionally requires each CHANGED production file to own
#      a mutant (or carry a documented exclusion) when CONTROLLER_MUTATION_SCOPE=auto.
#
# Each check ships a RED-FIRST positive control (a fixture that must make it fail).
#
# Usage: test-config-centralized.sh [controller-dir]   (default: this file's ..)
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=${1:-$(cd -- "$SCRIPT_DIR/.." && pwd -P)}
REPO_ROOT=$(cd -- "$CONTROLLER_DIR/../.." && pwd -P)
AGCTL_SRC=${AGCTL_SRC:-$REPO_ROOT/agctl/src}
command -v python3 >/dev/null 2>&1 || { echo 'FAIL: python3 is required to run the config-centralized checks' >&2; exit 2; }
exec python3 -I - "$CONTROLLER_DIR" "$AGCTL_SRC" <<'PY'
import os
import re
import shutil
import subprocess
import sys
import tempfile

CONTROLLER_DIR = sys.argv[1]
AGCTL_SRC = sys.argv[2]
REPO_ROOT = os.path.realpath(os.path.join(CONTROLLER_DIR, "..", ".."))
CONTROLLER_REL_PREFIX = os.path.relpath(CONTROLLER_DIR, REPO_ROOT).replace(os.sep, "/") + "/"
TESTS_DIR = os.path.join(CONTROLLER_DIR, "tests")
DEFAULTS = os.path.join(CONTROLLER_DIR, ".env.controller")
EXCLUSIONS = os.path.join(TESTS_DIR, "mutation-ownership-exclusions.txt")
CODE_SUFFIXES = (".sh", ".py", ".mjs", ".js")
EXTRA_FILES = {"dev", "pi-pidns-bash", "pi-review-argv", "ctl"}

sys.path.insert(0, AGCTL_SRC)
from agctl import controller_config as cc  # noqa: E402
from agctl.config import ConfigError  # noqa: E402


def rel(path):
    return os.path.relpath(path, CONTROLLER_DIR)


def is_code_file(name):
    if name.startswith(("test-", "test_")):
        return False
    return name.endswith(CODE_SUFFIXES) or name in EXTRA_FILES


def code_files():
    for dirpath, dirnames, filenames in os.walk(CONTROLLER_DIR):
        rel_dir = os.path.relpath(dirpath, CONTROLLER_DIR)
        if rel_dir.split(os.sep)[0] in ("tests", "docs", "reports", "__pycache__", ".run-gate"):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in sorted(filenames):
            if is_code_file(name):
                yield os.path.join(dirpath, name)


def mask_comments(text, lang):
    """Blank comments and single-quoted strings so a key named only in a comment is dead."""
    out = []
    i = 0
    n = len(text)
    in_single = False
    block_comment = False
    while i < n:
        c = text[i]
        if block_comment:
            if c == "*" and text.startswith("*/", i):
                block_comment = False
                out.append("  ")
                i += 2
                continue
            out.append("\n" if c == "\n" else " ")
            i += 1
            continue
        if in_single:
            if c == "'":
                in_single = False
                out.append(c)
            else:
                out.append("\n" if c == "\n" else " ")
            i += 1
            continue
        if lang == "js" and text.startswith("//", i):
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if lang == "js" and text.startswith("/*", i):
            block_comment = True
            out.append("  ")
            i += 2
            continue
        if c == "#":
            at_line_start = not "".join(out).rsplit("\n", 1)[-1].strip()
            prev = out[-1] if out else "\n"
            if at_line_start or prev in " \t":
                while i < n and text[i] != "\n":
                    out.append(" ")
                    i += 1
                continue
        if c == "'" and lang in ("bash", "py"):
            in_single = True
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def defaults_keys(text):
    """[(key, @external reason or None)] declared in a .env.controller text."""
    keys = []
    block = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("#"):
            block.append(stripped)
            continue
        match = re.match(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)", stripped)
        if match:
            external = None
            for comment in reversed(block):
                found = re.search(r"@external\s+(.*)", comment)
                if found:
                    external = found.group(1).strip()
                    break
                if not comment.startswith("#"):
                    break
            keys.append((match.group(1), external))
        block = []
    return keys


def live_consumer_findings(keys, texts):
    joined = "\n".join(texts)
    failures = []
    for key, why in keys:
        if why is not None:
            continue
        if not re.search(r"\b%s\b" % re.escape(key), joined):
            failures.append(
                "%s is declared but no controller file names it (dead config; "
                "mark it `# @external <why>` if its consumer is outside these scripts)" % key
            )
    return failures


def schema_check(shell_keys):
    failures = []
    try:
        km = cc.load_key_map()
    except ConfigError as error:
        return ["key map refused: %s" % error]
    try:
        preview = cc.import_preview([], shell_keys=shell_keys)
        missing = preview["shipped_keys"]["missing_from_map"]
    except ConfigError as error:
        return ["import_preview refused: %s" % error]
    failures.extend(
        ".env.controller key %s is not classified in controller-key-map.toml" % key for key in missing
    )
    flat = cc.flatten_schema()
    for entry in km.entries:
        if entry.origin != "shipped":
            continue
        if entry.klass == cc.CLASS_SETTING and entry.toml not in flat:
            failures.append("key %s binds %r, not a schema leaf" % (entry.env, entry.toml))
    try:
        cc.snapshot(env={}, host_path="/nonexistent-controller-host.toml", warn=lambda _m: None)
    except ConfigError as error:
        failures.append("wheel defaults do not validate: %s" % error)
    return failures


def schema_positive_control():
    preview = cc.import_preview([], shell_keys=["__UNCLASSIFIED_FIXTURE_KEY__"])
    if "__UNCLASSIFIED_FIXTURE_KEY__" in preview["shipped_keys"]["missing_from_map"]:
        return []
    return ["RED-FIRST: an unclassified shell key was not reported missing from the key map"]


def read_exclusions():
    entries = []
    if not os.path.exists(EXCLUSIONS):
        raise SystemExit(
            "FAIL: %s is missing (create it, even empty, so a stale exclusion cannot "
            "become a permanent loophole)" % rel(EXCLUSIONS)
        )
    with open(EXCLUSIONS, "r", errors="replace") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 3 or not all(field.strip() for field in fields):
                raise SystemExit(
                    "FAIL: %s:%d: expected `path<TAB>reason<TAB>owner`, got %r"
                    % (rel(EXCLUSIONS), number, line)
                )
            path, reason, owner = (field.strip() for field in fields)
            entries.append({"path": path, "reason": reason, "owner": owner})
    return entries


def agctl_production_files():
    """agctl/src/agctl/**/*.py production modules, repository-relative."""
    base = os.path.join(AGCTL_SRC, "agctl")
    prod = []
    if not os.path.isdir(base):
        return prod
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in sorted(filenames):
            if not name.endswith(".py") or name.startswith(("test-", "test_")):
                continue
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            prod.append(os.path.relpath(path, REPO_ROOT).replace(os.sep, "/"))
    return prod


def production_files():
    prod = []
    for path in code_files():
        if os.path.islink(path):
            continue
        prod.append(rel(path).replace(os.sep, "/"))
    prod.extend(agctl_production_files())
    return sorted(prod)


def mutation_ownership_findings(prod, manifest_sources, excluded):
    failures = []
    for path in prod:
        if path in excluded or path in manifest_sources:
            continue
        failures.append(
            "%s has no mutant row in mutate-sources.py (add a row, or list it in %s with a reason)"
            % (path, rel(EXCLUSIONS))
        )
    for path in sorted(excluded):
        if path not in prod:
            failures.append(
                "%s: exclusion names %s, which is not a production file (stale exclusion)"
                % (rel(EXCLUSIONS), path)
            )
    return failures


def mutation_positive_control():
    failures = []
    if not mutation_ownership_findings(["a.sh", "b.sh"], {"a.sh"}, set()):
        failures.append("RED-FIRST: an unowned production file was not reported")
    if mutation_ownership_findings(["a.sh", "b.sh"], {"a.sh"}, {"b.sh"}):
        failures.append("RED-FIRST: an excluded production file was still reported")
    if not mutation_ownership_findings(["a.sh"], {"a.sh"}, {"gone.sh"}):
        failures.append("RED-FIRST: a stale exclusion was not reported")
    agctl = "agctl/src/agctl/controller/orientation.py"
    if not mutation_ownership_findings([agctl], set(), set()):
        failures.append("RED-FIRST: an unowned agctl production file was not reported")
    if mutation_ownership_findings([agctl], set(), {agctl}):
        failures.append("RED-FIRST: an excluded agctl production file was still reported")
    owned = "agctl/src/agctl/controller/persistence.py"
    if mutation_ownership_findings([owned, agctl], {owned}, {agctl}):
        failures.append("RED-FIRST: an agctl file with a manifest row or exclusion was reported")
    if not mutation_ownership_findings([owned], {owned}, {"agctl/src/agctl/controller/gone.py"}):
        failures.append("RED-FIRST: a stale agctl exclusion was not reported")
    return failures


def main():
    failures = []
    if not os.path.exists(DEFAULTS):
        print("FAIL: %s is missing" % rel(DEFAULTS), file=sys.stderr)
        return 1
    with open(DEFAULTS, "r", errors="replace") as handle:
        keys = defaults_keys(handle.read())
    shell_keys = [key for key, _why in keys]

    # 1. schema
    failures.extend("schema: " + item for item in schema_check(shell_keys))
    failures.extend("schema: " + item for item in schema_positive_control())

    # 2. live consumer
    texts = []
    for path in code_files():
        with open(path, "r", errors="replace") as handle:
            text = handle.read()
        lang = "py" if path.endswith(".py") else "js" if path.endswith((".mjs", ".js")) else "bash"
        texts.append(mask_comments(text, lang))
    for finding in live_consumer_findings(keys, texts):
        failures.append("live-consumer: %s" % finding)
    # RED-FIRST: a declared key without @external that no text names must be reported.
    control = defaults_keys("# no marker\nDEAD_FIXTURE_KEY=1\n")
    if not live_consumer_findings(control, ["echo hi"]):
        failures.append("RED-FIRST: a dead declared key was not reported")
    if live_consumer_findings(control, ["echo $DEAD_FIXTURE_KEY"]):
        failures.append("RED-FIRST: a named declared key was reported dead")

    # 3. mutation ownership
    exclusions = read_exclusions()
    excluded = {entry["path"] for entry in exclusions}
    manifest_root = tempfile.mkdtemp(prefix="controller-mutation-manifest.XXXXXX")
    try:
        staged = subprocess.run(
            [sys.executable, os.path.join(TESTS_DIR, "mutate-sources.py"), manifest_root],
            env={**os.environ, "CONTROLLER_MUTATION_SCOPE": "all"},
            capture_output=True, text=True,
        )
        manifest = os.path.join(manifest_root, "mutation-manifest.tsv")
        if staged.returncode != 0 or not os.path.isfile(manifest):
            failures.append("mutation-ownership: mutate-sources.py did not stage cleanly: %s" % staged.stderr.strip()[:300])
            manifest_sources = set()
        else:
            with open(manifest, "r", encoding="utf-8") as handle:
                manifest_sources = set()
                for line in handle:
                    if not line.strip():
                        continue
                    source = line.split("\t")[1]
                    if source.startswith(CONTROLLER_REL_PREFIX):
                        source = source[len(CONTROLLER_REL_PREFIX):]
                    manifest_sources.add(source)
    finally:
        shutil.rmtree(manifest_root, ignore_errors=True)
    prod = production_files()
    for finding in mutation_ownership_findings(prod, manifest_sources, excluded):
        failures.append("mutation-ownership: %s" % finding)
    failures.extend("mutation-ownership: " + item for item in mutation_positive_control())

    if failures:
        for failure in failures:
            print(failure)
        print(
            "FAIL config-centralized: %d finding(s) across schema / live-consumer / mutation-ownership"
            % len(failures),
            file=sys.stderr,
        )
        return 1
    print(
        "PASS config-centralized: %d declared key(s) classified and schema-bound, all consumed, "
        "%d production file(s) with mutant ownership (%d documented exclusion(s))"
        % (len(shell_keys), len(prod), len(excluded))
    )
    return 0


sys.exit(main())
PY
