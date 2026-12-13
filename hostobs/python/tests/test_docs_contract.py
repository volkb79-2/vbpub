#!/usr/bin/env python3
"""The adopter documents stay a contract a consumer can follow, and the checks they name stay wired
into the lane that runs them: both halves can go red."""

from __future__ import annotations

import json
import re
import tomllib
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
DOCS = HOSTOBS / "docs"
README = HOSTOBS / "README.md"
CONSUMERS = DOCS / "CONSUMERS.md"
DESIGN = DOCS / "DESIGN-GUIDE.md"
CONFIG = HOSTOBS / "deploy" / "hostobsd.toml"
RUN_GATE = HOSTOBS / "run-gate.toml"
PROBE_PROCESS = DOCS / "PROBE-PROCESS.md"
REGISTRY = HOSTOBS / "fixtures" / "registry" / "error-codes.json"
#: The one command `lint` runs to prove the two assay lanes judge the same files, and the form
#: that re-proves the check itself refuses (`tools/check-assay-roots.py --self-test`).
ASSAY_ROOTS_CHECK = "python3 -I tools/check-assay-roots.py"

#: Rule 2a, verbatim from assay's effective-CPU design (`assay/docs/DESIGN-EFFECTIVE-CPU-TIME.md` §2.3, the
#: amendment the M3 carve (`PLAN-M3-carve` §A3) adopts for A3 to write). Three sentences, one literal: an
#: editor cannot soften the amendment into something weaker. Comparison is on the paragraph with runs of
#: whitespace collapsed, never on the line wrapping, and never as a substring — a paragraph that merely
#: *contains* the amendment is a softened amendment and must fail.
RULE_2A = (
    "assay and run-gate may import `hostobs_client` for read verbs (`current`, `subscribe`, `events`) behind an "
    "optional resource source whose default is off. The import is lazy and its absence changes no verdict. Spans "
    "are still written as raw lines (rule 2)."
)

#: Rule 2's own sentence, which rule 2a refines rather than replaces.
RULE_2_SENTENCE = "they write that line themselves"

#: Every value a consumer must type, in the documents' own spelling. Presence is the assertion;
#: a token that disappears from all three documents fails here.
#:
#: The `resource-limits/1` refusals are the ten WIRE §10 lists after `internal`; they are named as
#: data here (`RESOURCE_LIMITS_CODES`) because this tuple is also compared to the registry, so a
#: code added to the wire without this contract fails instead of shipping undocumented.
VOCABULARY = {
    "annotate kinds": ("begin", "end", "point"),
    "outcomes": ("ok", "fail", "error", "skipped", "cancelled", "timeout", "abandoned"),
    "ctx keys": ("run", "lane", "candidate", "txn", "session"),
    "reserved attrs keys": ("uid", "gid", "pid", "comm", "peer", "issuer"),
    "events args": ("from_real_ns", "to_real_ns", "names", "limit", "cursor"),
    "rule 2a read verbs": ("current", "subscribe", "events"),
    "resource-limits refusals": (
        "unit-unresolvable",
        "unit-not-loaded",
        "unit-not-running",
        "cgroup-path-not-absolute",
        "cgroup-path-not-normalised",
        "facts-cold",
        "facts-stale",
        "facts-overloaded",
        "facts-source-lost",
        "facts-too-large",
    ),
    # The wire-visible bound and the grammar the reader enforces (WIRE §4.13), which is
    # systemd's own charset rather than §4.2's `name` grammar.
    "resource-limits unit-name grammar": (r"[A-Za-z0-9:_.@\-]",),
    "resource-limits fact states": ("value", "unsupported", "not-implemented", "unknown"),
    # The five keys the shipped `[resource_limits]` table carries. The two path keys are named
    # with their table in the adopter documents; the three map bounds by their own name.
    "required resource-limits config": (
        "[resource_limits].authored_fragment_roots",
        "[resource_limits].systemctl_path",
        "facts_max_age_ms",
        "facts_max_entries",
        "facts_max_bytes",
    ),
}

#: The first registry position that carries a `resource-limits/1` refusal: the block runs from
#: here to the end of the registry. WIRE §10 places the ten after `internal` (position 25 today);
#: the number is the contract's own declaration, not a consequence of where `internal` sits, so
#: an unrelated code inserted before it is a refusal this test reports rather than one it misses.
FIRST_RESOURCE_LIMITS_POSITION = 26

#: The `resource-limits/1` refusal codes, in WIRE §10's order (the codes it lists after
#: `internal`). Ten, not the four the contract listed before P-2: `cgroup-path-not-normalised`
#: and the five `facts-*` states are served answers too. `internal` itself is not in this tuple:
#: it is the shared build/transport refusal, documented in §10 and named by the documents anyway.
RESOURCE_LIMITS_CODES = (
    "unit-unresolvable",
    "unit-not-loaded",
    "cgroup-path-not-absolute",
    "unit-not-running",
    "cgroup-path-not-normalised",
    "facts-cold",
    "facts-stale",
    "facts-overloaded",
    "facts-source-lost",
    "facts-too-large",
)

#: The five keys the shipped `[resource_limits]` table carries: the resolver's two path inputs and
#: the acquisition worker's three publication-map bounds. Every one is required configuration with
#: no compiled fallback, so a deployment missing one is a start-up refusal rather than a default.
RESOURCE_LIMITS_KEYS = (
    "authored_fragment_roots",
    "systemctl_path",
    "facts_max_age_ms",
    "facts_max_entries",
    "facts_max_bytes",
)

#: A markdown link target: `[text](target)` and `![alt](target)`.
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]*)\)")
#: An ATX heading, the only heading form these documents use.
HEADING = re.compile(r"^(#{1,6})\s+([^\n]+)$", re.MULTILINE)
#: An absolute URI rather than a path.
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:")

#: Link targets that are legitimately not a file in this checkout. Each entry names its reason;
#: there are none today, and adding one needs a reason a reader can check.
EXTERNAL_ALLOWLIST: tuple[str, ...] = ()


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def collapse(text: str) -> str:
    """One paragraph: runs of whitespace (including the markdown wrapping) become one space."""
    return " ".join(text.split())


#: A value a consumer must type, as the documents spell it inside `code`: presence as a code span is
#: the assertion, so a value that survives only as ordinary prose fails here.
CODE_SPAN = re.compile(r"`([^`\n]+)`")


def code_spans(text: str) -> set[str]:
    """Every inline-code spelling in a document."""
    return {match.group(1) for match in CODE_SPAN.finditer(text)}


def slug(heading: str) -> str:
    """The slug rules above model GitHub for these documents' current headings (lowercase, drop punctuation
    outside alnum/space/-/_ , spaces to hyphens). One narrow case is known and not handled: a duplicate heading
    gains a numeric suffix on GitHub, and `anchors()` returns a set, so a duplicate collapses to one entry — a
    link written `#name-1` is reported unresolved, and a bare `#name` link is not flagged as ambiguous. No
    duplicate heading exists in these three documents today. A heading containing inline code loses the
    backticks in the anchor, which the rules above model correctly."""
    text = heading.strip().lower()
    kept = "".join(character for character in text if character.isalnum() or character in " -_")
    return re.sub(" +", "-", kept.strip())


def anchors(text: str) -> set[str]:
    return {slug(match.group(2)) for match in HEADING.finditer(text)}


def paragraphs(text: str) -> list[str]:
    """Blank-line separated blocks, each with its internal wrapping collapsed."""
    return [collapse(block) for block in re.split(r"\n\s*\n", text) if block.strip()]


class ConsumerVocabulary(unittest.TestCase):
    """A consumer must be able to find, as inline code, every value it has to type."""

    def test_consumer_vocabulary_is_documented(self):
        corpus = code_spans(read(README)) | code_spans(read(CONSUMERS)) | code_spans(read(DESIGN))
        missing = [
            f"{group}: {name}"
            for group, names in VOCABULARY.items()
            for name in names
            if name not in corpus
        ]
        self.assertEqual(missing, [], f"vocabulary a consumer must type is not documented in a code span: {missing}")


class ResourceLimitsContract(unittest.TestCase):
    """The ten refusals and the five keys are a named contract, and each side of it can go red."""

    def test_the_refusal_list_is_the_registrys(self):
        """The ten `resource-limits/1` refusals occupy ONE declared position block: every
        registry entry at or after `FIRST_RESOURCE_LIMITS_POSITION`, in position order, is the
        contract's tuple. That is what the message claims, and it fails in both directions a
        comparison of "everything after `internal`" missed: an `facts-*` code inserted *before*
        `internal` leaves nine in the block, and an unrelated wire code appended after it enters
        the block without being one of the ten."""
        registry = json.loads(read(REGISTRY))["codes"]
        by_position = {entry["position"]: entry["name"] for entry in registry}
        self.assertEqual(
            sorted(by_position),
            list(range(1, len(registry) + 1)),
            f"{REGISTRY.name}: the declared positions are not 1..{len(registry)}",
        )
        block = [
            by_position[position]
            for position in sorted(by_position)
            if position >= FIRST_RESOURCE_LIMITS_POSITION
        ]
        self.assertEqual(
            block,
            list(RESOURCE_LIMITS_CODES),
            f"{REGISTRY.name}: the codes declared at positions "
            f"{FIRST_RESOURCE_LIMITS_POSITION}..{len(registry)} are not the contract's ten",
        )

    def test_each_refusal_is_in_at_least_one_adopter_document(self):
        """The estate rule is *at least one* of the three adopter documents: a legitimate
        editorial split (README links to the list, CONSUMERS or DESIGN-GUIDE carries it) is not
        drift, so requiring all three would refuse an ordinary state. Each of the ten is an
        inline code span in at least one of README, CONSUMERS and DESIGN-GUIDE; a code that
        disappears from all three fails here with the documents that lack it."""
        spans = {path.name: code_spans(read(path)) for path in (README, CONSUMERS, DESIGN)}
        missing = [
            f"{code} is in none of: {', '.join(sorted(spans))}"
            for code in RESOURCE_LIMITS_CODES
            if not any(code in found for found in spans.values())
        ]
        self.assertEqual(
            missing,
            [],
            f"a resource-limits refusal is documented in no adopter document: {missing}",
        )

    def test_the_key_list_is_the_shipped_tables(self):
        """The five keys the contract names are the five `deploy/hostobsd.toml` carries. A new key
        in the shipped file fails here before it can ship undocumented; `test_deploy_units.py`
        holds the other half (the parser's own required set)."""
        deployed = tomllib.loads(read(CONFIG))["resource_limits"]
        self.assertEqual(sorted(deployed), sorted(RESOURCE_LIMITS_KEYS), f"{CONFIG}: keys")

    def test_every_key_is_in_the_configuration_reference_and_the_design_guide(self):
        """Each of the five appears as inline code in the configuration reference an operator
        edits from (`PROBE-PROCESS.md`) and in the design guide that explains what the bound
        means. README states the feature and CONSUMERS states the window; neither claims to be
        the key reference, so neither is required to list all five."""
        reference = code_spans(read(PROBE_PROCESS))
        design = code_spans(read(DESIGN))
        problems = [
            f"{name}: no code span names {key}"
            for name, spans in ((PROBE_PROCESS.name, reference), (DESIGN.name, design))
            for key in RESOURCE_LIMITS_KEYS
            if not any(key in span for span in spans)
        ]
        self.assertEqual(problems, [], f"a [resource_limits] key is undocumented: {problems}")


class BoundariesRule(unittest.TestCase):
    """Rule 2a is the amendment assay and run-gate adopt; it may not drift."""

    def test_rule_2a_paragraph_is_verbatim(self):
        text = read(CONSUMERS)
        # Rules 1, 2 and 3 of the Boundaries section are consecutive lines in ONE
        # blank-line-delimited block, so `paragraphs()` never yields a paragraph that
        # starts with rule 2. Scope the assertion to rule 2's own numbered item by
        # slicing the text: from its heading to the next numbered item at the same level.
        after = text.split("2. **A span is one JSON line", 1)
        self.assertEqual(len(after), 2, "rule 2's numbered item is missing from CONSUMERS.md")
        rule_2_body = after[1].split("\n3. **", 1)[0]
        self.assertIn(RULE_2_SENTENCE, " ".join(rule_2_body.split()),
                      "rule 2's own sentence is not in rule 2's numbered item")
        self.assertGreater(len(rule_2_body), 200,
                           "rule 2's slice is too short to be its numbered item")
        # The drift check is the DOCUMENT side: a paraphrase, a softened amendment or a
        # dropped sentence in CONSUMERS.md must fail here. Comparing the literal to itself
        # would only detect a change in the literal's own formatting, never in the document.
        found = any(collapse(RULE_2A) == paragraph for paragraph in paragraphs(text))
        self.assertTrue(found, "rule 2a's paragraph in CONSUMERS.md is not byte for byte RULE_2A")
        self.assertEqual(
            len([s for s in RULE_2A.split(".") if s.strip()]),
            3,
            "RULE_2A must be three sentences: the amendment is assay §2.3's three-sentence text",
        )


class LintLaneInvariants(unittest.TestCase):
    """The `lint` lane still runs the assay-root check, both ways, and cannot lose it silently."""

    def test_the_lint_lane_still_runs_the_assay_root_check_both_ways(self):
        """`tools/check-assay-roots.py` proves the two assay lanes judge the same files. This proves
        the `lint` lane still calls it: a check nothing calls cannot fail, and an edit that removes
        one invocation otherwise passes every suite. It lives in `conformance`, a DIFFERENT lane
        from the one it guards, because a `--lane-check` inside `lint` would be disarmed by the
        same edit it was added to catch.

        The claim is about the COMMANDS the lane runs, so the argv's own spelling is not asserted:
        a lane that carries the lines inline, wraps them in another shell, or names a committed
        script is compared through the commands it ends up running, not through `argv[:2]`.
        """
        lanes = tomllib.loads(read(RUN_GATE))["lanes"]
        self.assertIn("lint", lanes, f"{RUN_GATE.name} lost its [lanes.lint] table")
        argv = [str(argument) for argument in lanes["lint"].get("argv", [])]
        commands = [line.strip() for argument in argv for line in argument.splitlines()]
        # A lane may wrap the lines in a committed shell script, so a command line that names
        # one is followed one level: the claim is about the commands the lane ends up running,
        # not about whether the lines are inline in `argv` or live in a script it names.
        for line in list(commands):
            for token in line.split():
                script = HOSTOBS / token
                if token.endswith(".sh") and script.is_file():
                    commands.extend(nested.strip() for nested in read(script).splitlines())
        invocations = [line for line in commands if line.startswith(ASSAY_ROOTS_CHECK)]
        self.assertEqual(
            invocations,
            [ASSAY_ROOTS_CHECK, f"{ASSAY_ROOTS_CHECK} --self-test"],
            f"[lanes.lint] must run the assay-root equality check and its self-test, in that "
            f"order; it runs {invocations}",
        )


class DocumentLinks(unittest.TestCase):
    """Links in the three adopter documents A3 owns resolve inside this checkout."""

    def test_links_in_the_three_adopter_documents_resolve(self):
        """Every relative link in README.md, docs/CONSUMERS.md and docs/DESIGN-GUIDE.md resolves inside this
        checkout — the three documents A3 owns. Absolute-URI targets (`SCHEME`) are skipped without review, so
        they are outside this check; other documents' links are outside it too."""
        problems = []
        for path in (README, CONSUMERS, DESIGN):
            text = read(path)
            local = anchors(text)
            for target in LINK.findall(text):
                if not target or target in EXTERNAL_ALLOWLIST or SCHEME.match(target):
                    continue
                location, _, fragment = target.partition("#")
                if not location:
                    if fragment not in local:
                        problems.append(f"{path.name}: no heading for #{fragment}")
                    continue
                resolved = (path.parent / location).resolve()
                if not resolved.exists():
                    problems.append(f"{path.name}: {target} does not exist")
                if not fragment:
                    continue
                if resolved.suffix != ".md":
                    problems.append(f"{path.name}: {target} asks for an anchor in a non-document")
                elif fragment not in anchors(read(resolved)):
                    problems.append(f"{path.name}: {target}: no heading for #{fragment}")
        self.assertEqual(problems, [], f"unresolved document links: {problems}")


class DeployedConfig(unittest.TestCase):
    """The shipped configuration carries the keys the documents tell a consumer to set."""

    def test_deployed_config_example_still_parses(self):
        data = tomllib.loads(read(CONFIG))
        self.assertIn("limits", data, "deploy/hostobsd.toml lost its [limits] table")
        self.assertIn("store", data, "deploy/hostobsd.toml lost its [store] table")
        for key in ("annotate_rate_per_s", "annotate_burst"):
            self.assertIn(key, data["limits"], f"[limits] lost {key}")
        self.assertIn("events_ring_bytes", data["store"], "[store] lost events_ring_bytes")
        # HOB-124's required table ships with M5: the parser refuses a configuration
        # without it, and the installed roots are the ones the documents name.
        self.assertIn("resource_limits", data, "[resource_limits] is required")
        self.assertEqual(
            data["resource_limits"]["authored_fragment_roots"],
            ["/usr/lib/systemd/system", "/etc/systemd/system"],
            "[resource_limits] authored_fragment_roots",
        )
        # The program the resolver executes is a deployment fact, named here rather than
        # resolved from PATH inside the probe; the shipped value is the distro's location.
        self.assertEqual(
            data["resource_limits"]["systemctl_path"],
            "/usr/bin/systemctl",
            "[resource_limits] systemctl_path",
        )


if __name__ == "__main__":
    unittest.main()
