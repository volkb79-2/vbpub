#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2317 # the scanner is an embedded python3 program, not shell
set -uo pipefail
# The GENERAL form of the rule tests/test-controller-config.sh states narrowly
# (its job 6): NO controller script invents a default for a CONFIG key of its
# own. That narrower check reads five entrypoints and a fixed key list; this one
# reads every executable in scripts/controller and fails on any literal default
# it finds, so a new script cannot join the kit with an inline default and no
# test noticing. The sibling change that introduced it is the
# `controller-config-sweep` package.
#
# WHAT COUNTS (the rule, stated once):
#
#   1. an ENVIRONMENT-VARIABLE name -- `[A-Z][A-Z0-9_]*` -- with a literal
#      fallback is configuration: it belongs in `.env.controller`.
#      `${KEY:?message}` (a loud refusal) and `${KEY:-$derived}` (a DERIVATION,
#      such as a per-route table or an owner's accessor) are not findings.
#   2. a shell-LOCAL variable (lowercase) default is internal control flow or a
#      message fragment ("unknown", "RUNNING"), not a configuration surface: the
#      estate's config file is keyed by environment names, and a local default
#      cannot be set from any config layer, so moving it there would be a lie.
#   3. a default inside a single-quoted string is not a shell default at all
#      (bash never expands it), so it is not a finding.
#
# TWO ALLOWLISTED CLASSES, named here rather than in the exceptions file, because
# they are classes and not files: a new script using one must not need an
# exception (and an exception that no longer matches a finding is itself a
# failure -- see below).
#
#   PLATFORM_KEYS  a POSIX or terminal variable whose ABSENCE has a defined
#       meaning. Committing a value for it would export that value into every
#       child of every controller command, which is the shadowing default the
#       rule exists to prevent. `/tmp` in the absence of TMPDIR is the
#       platform's answer, not estate policy.
#   TEST_SEAM_KEYS a path or clock a test overrides to run the code against a
#       fake. The literal is only the value of a HAND run; every test sets the
#       key itself, so no test depends on it. These stay inline by design
#       (`ctl-keepalive.sh`'s header states the same list for its own seams).
#
# AND ONE DEAD-CONFIG CHECK in the other direction: a key declared in
# `.env.controller` that NO non-test controller file names is dead configuration
# -- a knob that does nothing, which reads as policy and is not. A key whose
# consumer lives outside these scripts (a host service, a lane harness, a
# caller that is not a controller script) is marked with a `# @external <why>`
# comment line directly above it in that file.
#
# Usage: test-config-centralized.sh [controller-dir]   (default: this file's ..)
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
CONTROLLER_DIR=${1:-$(cd -- "$SCRIPT_DIR/.." && pwd -P)}
command -v python3 >/dev/null 2>&1 || { echo 'FAIL: python3 is required to scan the controller scripts' >&2; exit 2; }
exec python3 -I - "$CONTROLLER_DIR" <<'PY'
import os
import re
import sys

CONTROLLER_DIR = sys.argv[1]
TESTS_DIR = os.path.join(CONTROLLER_DIR, "tests")
DEFAULTS = os.path.join(CONTROLLER_DIR, ".env.controller")
EXCEPTIONS = os.path.join(TESTS_DIR, "config-centralized-exceptions.txt")

# See the header of the wrapping shell file for why these are classes.
PLATFORM_KEYS = {"TMPDIR", "TMUX_TMPDIR", "TERM", "LANG", "PATH", "HOME"}
TEST_SEAM_KEYS = {
    "CONTROLLER_PROC_ROOT",
    "CONTROLLER_SELF_STAT",
    "KEEPALIVE_PROC",
    "KEEPALIVE_READBACK_WAIT",
    "AGENT_DEV_TEST_PSI_DIR",
    "CONTROLLER_GATE_PSI_FILE",
    "RELEASE_PSI_FILE",
    "CLAUDE_JOB_CLAUDE",
    # CTL-158 added the ctl-doctor resolution seam and never registered it here, so the
    # first-ever run of this check (the run-suite shellcheck gate had exited before any
    # test) reported `ctl-doctor.sh:107` as an inline default. It is a seam by the class
    # definition: `test-ctl-doctor.sh:92` and `:515` both SET it to a literal path, and no
    # real run depends on the fallback's value.
    "AGCTL_RESOLVE_CMD",
}
ALLOWLISTED = PLATFORM_KEYS | TEST_SEAM_KEYS

ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
CODE_SUFFIXES = (".sh", ".py", ".mjs", ".js")
# Files with no suffix that are executable programs of the kit.
EXTRA_FILES = {"dev", "pi-pidns-bash", "pi-review-argv"}


def is_code_file(name):
    # `test-*` / `test_*` programs are tests even when they live beside the code
    # they cover (pi-ctl/test-core.mjs): their literals are the point, like
    # everything under tests/.
    if name.startswith(("test-", "test_")):
        return False
    return name.endswith(CODE_SUFFIXES) or name in EXTRA_FILES


def code_files():
    for dirpath, dirnames, filenames in os.walk(CONTROLLER_DIR):
        # tests/ holds fixtures whose literals are the point; never scanned.
        dirnames[:] = [d for d in dirnames if os.path.join(dirpath, d) != TESTS_DIR]
        for name in sorted(filenames):
            if is_code_file(name):
                yield os.path.join(dirpath, name)


def rel(path):
    return os.path.relpath(path, CONTROLLER_DIR)


def mask_comments_and_single_quotes(text, lang):
    """Return text with comments and non-expanding strings blanked out.

    A `${KEY:-literal}` inside a comment or inside a single-quoted string is not
    a shell default: bash never expands either. Blanking them (keeping the
    newlines, so line numbers stay true) is what keeps the finding list honest
    instead of noisy.
    """
    out = []
    i = 0
    n = len(text)
    in_single = in_double = False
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
        if in_double:
            if c == '"':
                in_double = False
                out.append(c)
            else:
                out.append(c)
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
        if c == '"':
            in_double = True
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def strip_quotes(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    for quote in ('"', "'"):
        if value.startswith(quote):
            value = value[1:]
    return value


def bash_findings(text):
    """`${NAME:-literal}` / `:=` / `-` / `=` with a literal fallback."""
    findings = []
    masked = mask_comments_and_single_quotes(text, "bash")
    for match in re.finditer(r"\$\{", masked):
        start = match.end()
        depth = 1
        i = start
        while i < len(masked):
            if masked[i] == "{":
                depth += 1
            elif masked[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            continue
        inner = masked[start:i]
        outer = text[match.end():i]
        name_match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)(:?[=-])", inner)
        if not name_match:
            continue
        name = name_match.group(1)
        if not ENV_NAME.match(name) or name in ALLOWLISTED:
            continue
        fallback = strip_quotes(outer[len(name_match.group(0)):])
        if not fallback or fallback.startswith("$"):
            continue
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, name, fallback))
    return findings


def py_findings(text):
    findings = []
    masked = mask_comments_and_single_quotes(text, "py")
    pattern = re.compile(
        r"(?:os\.environ\.get|os\.getenv)\s*\(\s*([\"'])([A-Z][A-Z0-9_]*)\1\s*,"
        r"\s*([\"'])(.*?)\3"
    )
    for match in pattern.finditer(masked):
        name, value = match.group(2), match.group(4)
        if name in ALLOWLISTED or not value.strip() or value.strip().startswith("$"):
            continue
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, name, value))
    # A named constant or a bare number is a default too; a DERIVATION (a value
    # read from context-policy.json) is a call expression, not a name, and is
    # deliberately not matched here.
    bare = re.compile(
        r"(?:os\.environ\.get|os\.getenv)\(\s*([\"'])([A-Z][A-Z0-9_]*)\1\s*,"
        r"\s*(\d[\d_]*|[A-Z_][A-Z0-9_]*)"
    )
    # A helper call is another shape of the same defect: `env_int("CTX_X", 300000)`
    # invents the value even though the direct get has been replaced by a helper.
    helper = re.compile(
        r"env_int\s*\(\s*([\"'])([A-Z][A-Z0-9_]*)\1\s*,\s*(\d[\d_]*)"
    )
    for match in helper.finditer(masked):
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, match.group(2), match.group(3)))
    for match in bare.finditer(masked):
        name, value = match.group(2), match.group(3)
        if name in ALLOWLISTED:
            continue
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, name, value))
    return findings


def js_findings(text):
    findings = []
    masked = mask_comments_and_single_quotes(text, "js")
    pattern = re.compile(
        r"env\.([A-Z][A-Z0-9_]*)\s*(?:\?\?|\|\|)\s*([\"'])(.*?)\2"
    )
    # A fallback need not be a STRING to be a default: `|| 15` and
    # `|| SOME_CONSTANT` invent policy just as much. Named DERIVATIONS are
    # dotted and lowercase (`policy.note_every_calls`) or call expressions, so
    # only numbers and shouty (ALL-CAPS, non-dotted) names are findings.
    bare = re.compile(
        r"process\.env\.([A-Z][A-Z0-9_]*)\s*(?:\?\?|\|\|)\s*(\d[\d_]*|[A-Z_][A-Z0-9_]*)"
    )
    # envInteger(env, "KEY", 150000, ...) is the helper shape core.mjs uses.
    helper = re.compile(
        r"envInteger\s*\(\s*env\s*,\s*([\"'])([A-Z][A-Z0-9_]*)\1\s*,\s*(\d[\d_]*)"
    )
    for match in helper.finditer(masked):
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, match.group(2), match.group(3)))
    for match in pattern.finditer(masked):
        name, value = match.group(1), match.group(3)
        if name in ALLOWLISTED or not value.strip() or value.strip().startswith("$"):
            continue
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, name, value))
    for match in bare.finditer(masked):
        name, value = match.group(1), match.group(2)
        if name in ALLOWLISTED:
            continue
        line = masked.count("\n", 0, match.start()) + 1
        findings.append((line, name, value))
    return findings


def scan(path):
    with open(path, "r", errors="replace") as handle:
        text = handle.read()
    if path.endswith(".py"):
        return py_findings(text)
    if path.endswith((".mjs", ".js")):
        return js_findings(text)
    if path == os.path.join(CONTROLLER_DIR, "pi-review-argv"):
        return []  # an argument list, never a shell program
    return bash_findings(text)


def read_exceptions():
    """`path<TAB>reason<TAB>owner`, comments and blank lines ignored."""
    entries = []
    if not os.path.exists(EXCEPTIONS):
        return None
    with open(EXCEPTIONS, "r", errors="replace") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 3 or not all(field.strip() for field in fields):
                raise SystemExit(
                    "FAIL: %s:%d: expected `path<TAB>reason<TAB>owner`, got %r"
                    % (rel(EXCEPTIONS), number, line)
                )
            path, reason, owner = (field.strip() for field in fields)
            entries.append({"path": path, "reason": reason, "owner": owner, "line": number})
    return entries


def defaults_keys():
    """Keys declared in .env.controller, with their @external marker."""
    keys = []
    if not os.path.exists(DEFAULTS):
        raise SystemExit("FAIL: %s is missing" % rel(DEFAULTS))
    block = []
    with open(DEFAULTS, "r", errors="replace") as handle:
        for raw in handle:
            line = raw.rstrip("\n")
            stripped = line.strip()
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


SCAN_FIXTURES = os.path.join(TESTS_DIR, "fixtures", "config-scan")


def fixture_findings():
    """RED-FIRST self-check: the scanners must FIND what they claim to find.

    A scanner that quietly stopped matching would pass every real file; the
    fixtures under tests/fixtures/config-scan/ are excluded from the sweep, so
    their offenders can only be seen by this check. Named-constant DERIVATIONS
    (a value read from context-policy.json) are legitimate and are not fixtures.
    """
    expected = {
        "numeric-fallback.js": "PI_CTX_EVERY_CALLS",
        "numeric-fallback-unspaced.js": "PI_CTX_EVERY_CALLS",
        "named-constant.py": "PI_CTL_COMPACT_AT",
        "env-int-literal.py": "CTX_FORCE_AT",
        "env-integer-literal.js": "PI_CTL_COMPACT_AT",
    }
    failures = []
    for name, key in expected.items():
        path = os.path.join(SCAN_FIXTURES, name)
        if not os.path.exists(path):
            failures.append("%s: fixture is missing" % rel(path))
            continue
        found = [finding[1] for finding in scan(path)]
        if found != [key]:
            failures.append(
                "%s: expected the scanner to find %s, got %r"
                % (rel(path), key, found)
            )
    return failures


def main():
    exceptions = read_exceptions()
    if exceptions is None:
        print(
            "FAIL: %s is missing (create it, even empty, so a stale exception "
            "cannot become a permanent loophole)" % rel(EXCEPTIONS),
            file=sys.stderr,
        )
        return 1
    by_path = {}
    for entry in exceptions:
        by_path.setdefault(entry["path"], []).append(entry)

    findings = []
    text_by_path = {}
    for path in code_files():
        path_findings = scan(path)
        text_by_path[rel(path)] = path
        for line, name, value in path_findings:
            findings.append({"path": rel(path), "line": line, "key": name, "value": value})

    failures = []
    matched = set()
    for finding in findings:
        entries = by_path.get(finding["path"])
        if entries:
            matched.add(entries[0]["line"])
            continue
        failures.append("%s:%d: %s %s" % (finding["path"], finding["line"], finding["key"], finding["value"]))

    # An exception that no longer matches a finding is a failure too: a
    # permanent loophole outlives the defect it was written for.
    for entry in exceptions:
        if entry["line"] not in matched:
            failures.append(
                "%s: exception for %s matches no finding (%s, owner %s)"
                % (rel(EXCEPTIONS), entry["path"], entry["reason"], entry["owner"])
            )

    # Dead configuration: a declared key no controller file READS. The scan uses
    # COMMENT-MASKED text on purpose: a key that survives only in a comment is
    # still dead, and counting it would certify a knob that does nothing.
    all_text = ""
    for path in code_files():
        with open(path, "r", errors="replace") as handle:
            text = handle.read()
        if path.endswith(".py"):
            all_text += mask_comments_and_single_quotes(text, "py") + "\n"
        elif path.endswith((".mjs", ".js")):
            all_text += mask_comments_and_single_quotes(text, "js") + "\n"
        else:
            all_text += mask_comments_and_single_quotes(text, "bash") + "\n"
    external = []
    for key, why in defaults_keys():
        if why is not None:
            external.append((key, why))
            continue
        if not re.search(r"\b%s\b" % re.escape(key), all_text):
            failures.append(
                "%s: %s is declared but no controller file names it (dead config; "
                "mark it `# @external <why>` if its consumer is outside these scripts)"
                % (rel(DEFAULTS), key)
            )

    failures.extend(fixture_findings())

    if failures:
        for failure in failures:
            print(failure)
        print(
            "FAIL config-centralized: %d finding(s), %d exception(s) in %s"
            % (len(failures), len(exceptions), rel(EXCEPTIONS)),
            file=sys.stderr,
        )
        return 1
    print(
        "PASS config-centralized: %d environment-name default(s) found, all covered by "
        "%d documented exception(s); %d allowlisted class(es); no dead config key"
        % (len(findings), len(exceptions), len(ALLOWLISTED))
    )
    return 0


sys.exit(main())
PY
