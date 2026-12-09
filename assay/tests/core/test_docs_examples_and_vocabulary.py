"""Wave-1 item 5 (A-270) -- the three mechanical documentation checks ruled
in `decisions.md` A-270 and recorded in `docs/DESIGN-GUIDE.md` §16 and the
estate-wide `AGENTS.md`:

1. every TOML example in ``README.md``, ``docs/CONSUMERS.md`` and
   ``docs/DESIGN-GUIDE.md`` parses with the SHIPPED loader and declares the
   current :data:`assay.config.LANE_SCHEMA_VERSION`. Examples are extracted
   from the rendered documents' own fenced code blocks -- never a duplicated
   copy pasted into this module, which would drift silently. A deliberate
   fragment (not a runnable lane on its own) carries an explicit
   ``<!-- assay-doc-example:skip reason="..." -->`` marker on the line
   immediately before its fence; nothing is silently exempted otherwise.
2. every value of every closed public vocabulary a consumer must type --
   ``isolation.snapshot_selection``, ``judge.mode``, the rigor levels, the
   coverage ``format`` registry, the closed ``ReasonCode`` vocabulary
   (A-277), and (P34/A-287) the mutation-operator vocabulary of every
   REGISTERED language -- appears in at least one of the three documents.
   Each vocabulary is DERIVED from the shipped module, never hand-copied,
   and the derived sets are asserted non-empty so an import that silently
   yields nothing cannot make this check pass forever.
3. every cross-document ``.md#...`` anchor among the README, CONSUMERS and
   DESIGN-GUIDE resolves against a real heading or explicit HTML id.

Every check pairs a real must-succeed proof with a must-fail control that
proves the SAME checking logic can go red -- a check that cannot fail is
this project's most expensive recurring defect (A-124, A-131).
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

from conftest import PROJECT_ROOT
from typing import NamedTuple

import pytest

from assay.cli import _built_in_registry
from assay import mutation_witness
from assay.config import (
    EVIDENCE_SOURCES,
    JUDGE_BASE_SOURCES,
    JUDGE_MODES,
    LANE_SCHEMA_VERSION,
    RIGOR_LEVELS,
    SNAPSHOT_SELECTIONS,
    LaneConfigError,
    load_lane_file,
)
from assay.coverage import FORMAT_REGISTRY
from assay.verdict import (
    JUDGE_ARTIFACT_KINDS,
    ReasonCode,
    VERDICT_SCHEMA_VERSION,
)
from assay.vocabulary import (
    COVERAGE_PRODUCERS_BY_FORMAT,
    COVERAGE_PRODUCER_REQUIRED_FORMATS,
    MUTATION_OPERATORS,
    MUTATION_OPERATORS_BY_LANGUAGE,
    operator_language,
)

REPO_ROOT = PROJECT_ROOT
README = REPO_ROOT / "README.md"
CONSUMERS = REPO_ROOT / "docs" / "CONSUMERS.md"
DESIGN_GUIDE = REPO_ROOT / "docs" / "DESIGN-GUIDE.md"
DOCS = (README, CONSUMERS, DESIGN_GUIDE)
RUST_METHODOLOGY = REPO_ROOT / "docs" / "RUST-METHODOLOGY.md"
RUST_DESIGN = REPO_ROOT / "docs" / "DESIGN-RUST-ADAPTER.md"
RUST_SPIKES = REPO_ROOT / "docs" / "RUST-R0-SPIKES.md"
ASSAY_CLI_SKILL = REPO_ROOT / ".claude" / "skills" / "assay-cli" / "SKILL.md"

_LANGUAGE_DISPLAY_NAMES = {
    "python": "Python",
    "javascript": "JavaScript",
    "go": "Go",
    "rust": "Rust",
    "sql": "SQL",
}
_INGESTED_ONLY_SKILL_CAPABILITIES = {
    ("javascript", "R2"): " (ingested Stryker report; B046)",
    ("rust", "R2"): " (ingested cargo-mutants report; B245)",
}


def _required_cli_skill_capabilities() -> set[str]:
    """Derive native pairs from the same registry the CLI run path uses.

    R0 is adapter-free. JavaScript R2 is admitted by that registry only for
    B046's ingested Stryker report path, and Rust R2 only for B245's ingested
    cargo-mutants report, so the skill must preserve those qualifiers rather
    than imply a native mutation engine.
    """
    required = {"R0"}
    for language, entry in _built_in_registry().entries.items():
        display = _LANGUAGE_DISPLAY_NAMES[language]
        for level in entry.rigor:
            label = f"{display} {level}"
            if (language, level) in _INGESTED_ONLY_SKILL_CAPABILITIES:
                label += _INGESTED_ONLY_SKILL_CAPABILITIES[(language, level)]
            required.add(label)
    return required


def _assert_cli_skill_capability_items(items: set[str]) -> None:
    expected = _required_cli_skill_capabilities()
    assert items == expected, (
        "assay-cli SKILL.md capability list differs from the CLI registry; "
        f"missing={sorted(expected - items)}, unexpected={sorted(items - expected)}"
    )


def _cli_skill_capability_items(text: str) -> set[str]:
    section = text.split("## What this build evaluates", 1)[1]
    match = re.search(r"\n\n(?P<items>.*?)\.", section, re.DOTALL)
    assert match, "assay-cli SKILL.md has no capability sentence"
    return set(re.sub(r"\s+", " ", match.group("items")).split(", "))


def _assert_recent_verdict_migrations_are_documented(
    consumer_text: str, current_version: int
) -> None:
    expected = {
        (old_version, old_version + 1)
        for old_version in range(current_version - 2, current_version)
    }
    documented = {
        (int(before), int(after))
        for before, after in re.findall(
            r"^## (?:Historical )?Migration notes \(v(\d+)\s*(?:to|→|->)\s*v(\d+)\)$",
            consumer_text,
            re.MULTILINE,
        )
    }
    missing = sorted(expected - documented)
    assert not missing, (
        "CONSUMERS.md is missing migration notes for recent verdict schema "
        f"cut(s): {missing}"
    )


def _current_changes_text(changes: str) -> str:
    """The text a current-release check may read: [Unreleased] plus the newest release.

    cmru folds [Unreleased] into the new release section before the release gate
    runs, so a check that reads [Unreleased] alone fails in the release tree. Reading
    these two sections only still refuses an entry that survives solely in an OLDER
    release, so a stale entry cannot mask a missing one.
    """
    headings = list(re.finditer(
        r"^## \[([^\]]+)\](?: - \d{4}-\d{2}-\d{2})?$",
        changes,
        re.MULTILINE,
    ))
    sections = [
        (
            heading.group(1),
            changes[
                heading.end():
                headings[index + 1].start() if index + 1 < len(headings) else len(changes)
            ],
        )
        for index, heading in enumerate(headings)
    ]
    unreleased = next((body for name, body in sections if name == "Unreleased"), "")
    latest_release = next((body for name, body in sections if name != "Unreleased"), "")
    return unreleased + latest_release


def _assert_current_verdict_schema_is_documented(changes: str, version: int) -> None:
    note = f"verdict schema v{version}"
    current_sections = _current_changes_text(changes)
    if note in current_sections:
        return
    # A release that does not change the verdict schema carries no schema note of its own: the
    # note then lives in the (older) section that introduced the schema. What must never pass is
    # a current section that talks about a DIFFERENT schema version (a stale entry masking a
    # real schema change), or no section at all that records the current schema.
    mentioned = {int(n) for n in re.findall(r"verdict schema v(\d+)", current_sections)}
    assert mentioned <= {version}, (
        f"[Unreleased]/latest section mention verdict schema {sorted(mentioned)} but the current schema is v{version}"
    )
    assert note in changes, f"{note} is not recorded in any CHANGES section"


def test_consumers_covers_the_latest_two_verdict_schema_cuts():
    changes = (REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8")
    consumer_text = CONSUMERS.read_text(encoding="utf-8")
    # CMRU may fold [Unreleased] into the newest release section before the
    # gate runs. Current notes may be in either location, so do not rely on an
    # entry staying under [Unreleased]. If the generated changelog already
    # contains this schema note, require it in the current section so an older
    # release cannot mask a stale generated entry.
    if f"verdict schema v{VERDICT_SCHEMA_VERSION}" in changes:
        _assert_current_verdict_schema_is_documented(
            changes, VERDICT_SCHEMA_VERSION
        )
    _assert_recent_verdict_migrations_are_documented(
        consumer_text, VERDICT_SCHEMA_VERSION
    )


def test_b577_migration_note_names_the_one_time_resume_miss():
    changes = (REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8")
    consumer_text = CONSUMERS.read_text(encoding="utf-8")
    # This one-time migration behavior remains part of public history after
    # later releases; its documentation must not depend on the note staying
    # under [Unreleased] or in the newest section.
    for text in (consumer_text, changes):
        assert "run-local assay-injected `PYTHONPATH`" in text
        assert "re-execute once" in text
        assert "including when `PYTHONPATH` was absent before injection" in text


def test_unreleased_history_structure_passes_cmru_checker():
    cmru_source = REPO_ROOT.parent / "cmru" / "src"
    sys.path.insert(0, str(cmru_source))
    from cmru.changelog import _validate_history_structure

    path = REPO_ROOT / "CHANGES.md"
    markers, span = _validate_history_structure(
        SimpleNamespace(name="assay"), path, path.read_text(encoding="utf-8")
    )
    assert len(markers) == 1
    # CMRU permits the canonical history marker with no current section.
    # Docs that need to add a note create [Unreleased] in their disposable copy.


def test_readme_documents_current_native_r2_parallel_worker_contract():
    text = re.sub(r"\s+", " ", README.read_text(encoding="utf-8"))

    assert "judge.mutation.jobs_max" in text
    assert "assay run --jobs N" in text
    assert "overlap-conservative" in text
    assert "each candidate event records `worker_index`" in text
    assert "Existing v2 lane files still load" not in text


def test_rust_baseline_docs_match_the_available_assay_surface():
    readme = README.read_text(encoding="utf-8")
    design = (REPO_ROOT / "docs/DESIGN-GUIDE.md").read_text(encoding="utf-8")
    consumers = CONSUMERS.read_text(encoding="utf-8")
    methodology = (REPO_ROOT / "docs/RUST-METHODOLOGY.md").read_text(encoding="utf-8")
    # One-time entries stay in the release that shipped them, so they are read from
    # the whole history: a "current sections" read fails the second release after them.
    changes = (REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8")

    assert "Rust is supported at **R1 natively; R2 only by ingestion**" in readme
    assert "hostobs keeps" in readme.casefold() and "90% line / 85% region" in readme
    assert "Rust lanes" in readme and "CONSUMERS.md#rust-lanes-r1" in readme
    assert "tester-unified-rust" in design and "changed-line mode" in design
    assert "BRF:0" in design and "consumed by" in design
    assert "Rust R2 is not adopted yet" in consumers
    assert "not a per-release waiver" in consumers
    assert "## Rust lanes (R1)" in consumers
    assert "`rust-r2-qualification`" in readme
    assert "passed 12/12 cases" in readme
    assert "real-toolchain qualification is open" not in readme
    assert "hand-run consumer lane" in readme
    assert "run-gate lint" in consumers and "run-gate selftest" in consumers
    assert "Status: R-2 registers the Assay adapter at R1." in methodology
    assert "R3 remains unregistered; Rust R2 only by\ncargo-mutants ingestion (B245)" in methodology
    assert "R-1 `tester-unified-rust` image" in changes
    assert "Rust R2 is a known issue, not a per-release waiver." in changes


def test_current_changes_text_reads_an_entry_folded_into_the_newest_release():
    # cmru's release step folds [Unreleased] into the new section before the gate
    # runs; a current entry then lives in the released section below.
    entry = "R-1 `tester-unified-rust` image and Rust R2 is a known issue, not a per-release waiver."
    changes = (
        "## [Unreleased]\n\n"
        "<!-- cmru: release history -->\n\n"
        "## [12.3.0] - 2026-11-25\n"
        f"{entry}\n\n"
        "## [12.2.0] - 2026-11-12\nOlder release.\n"
    )
    assert entry in _current_changes_text(changes)


def test_current_changes_text_does_not_read_an_entry_only_an_older_release_holds():
    # A stale entry in an older release must not mask a missing current one.
    entry = "R-1 `tester-unified-rust` image and Rust R2 is a known issue, not a per-release waiver."
    changes = (
        "## [Unreleased]\n\n"
        "<!-- cmru: release history -->\n\n"
        "## [12.3.0] - 2026-11-25\n\n"
        "## [12.2.0] - 2026-11-12\n"
        f"{entry}\n"
    )
    assert entry not in _current_changes_text(changes)


def test_hostobs_changelog_passes_cmru_history_validation():
    repo_root = REPO_ROOT.parent
    cmru_source = repo_root / "cmru" / "src"
    sys.path.insert(0, str(cmru_source))
    from cmru.changelog import _validate_history_structure

    path = repo_root / "hostobs" / "CHANGES.md"
    markdown = path.read_text(encoding="utf-8")
    markers, span = _validate_history_structure(
        SimpleNamespace(name="hostobs"), path, markdown
    )

    assert len(markers) == 0
    assert span is not None
    for entry in (
        "minimal hostobs Cargo workspace skeleton",
        "offline Cargo settings",
        "zero-retry nextest configuration",
        "cargo-deny policy",
        "source lint tooling",
        "coverage-floor checks",
        "`lint` and `selftest` Run-Gate lanes",
    ):
        assert entry in markdown


def test_rust_r0_spike_names_the_producer_specific_normalizer():
    spikes = (REPO_ROOT / "docs/RUST-R0-SPIKES.md").read_text(encoding="utf-8")

    assert (
        "producer-specific helper `assay/src/assay/coverage_parsers/rust_lcov.py`"
        in spikes
    )
    assert "generic LCOV parser keeps its branch evidence rules" in spikes


def test_b242_close_record_is_bound_and_self_contained():
    backlog = (REPO_ROOT / "nyxloom-trove/4-backlog.md").read_text(encoding="utf-8")
    b242 = backlog.split("## B242", 1)[1].split("## B243", 1)[0]

    assert "a6d65a8d0c6162be11c46ec01a81954212f7ab46" in b242
    assert (
        "sha256:6b97a2ac7e201652e5729ac87dfdf01e8ed47aecd463638032a3404684b5f027"
        in b242
    )
    assert (
        "rust@sha256:e97df055c54a05160e7c67ba3b2963de6ddb95903911baf8922dbcd1b394f698"
        in b242
    )
    assert "595 tests with 104 skipped" in b242
    assert "3,210 tests with 1 skipped" in b242
    assert "reports/rust-r1-REPORT.md" not in b242
    assert not re.search(r"/home/[^\s`]+", b242)


def test_current_verdict_schema_check_rejects_a_stale_note_in_the_latest_section():
    changes = (
        "## [Unreleased]\n\n"
        "## [9.0.0] - 2026-10-10\nverdict schema v16\n\n"
        "## [8.0.0] - 2026-10-07\nverdict schema v15\n"
    )
    with pytest.raises(AssertionError, match="mention verdict schema"):
        _assert_current_verdict_schema_is_documented(changes, 15)


def test_current_verdict_schema_check_accepts_a_release_that_does_not_change_the_schema():
    # A later release without a schema change carries no schema note: the note lives in the section
    # that introduced the schema (this failed every release after the cut before).
    changes = (
        "## [Unreleased]\n\n"
        "## [9.1.0] - 2026-10-20\nNo schema change here.\n\n"
        "## [9.0.0] - 2026-10-10\nverdict schema v15\n"
    )
    _assert_current_verdict_schema_is_documented(changes, 15)


def test_current_verdict_schema_check_requires_the_current_schema_to_be_recorded_somewhere():
    changes = "## [Unreleased]\n\n## [9.0.0] - 2026-10-10\nNo schema note at all.\n"
    with pytest.raises(AssertionError, match="not recorded in any CHANGES section"):
        _assert_current_verdict_schema_is_documented(changes, 15)


def test_consumers_migration_check_detects_a_missing_recent_cut():
    consumer_text = CONSUMERS.read_text(encoding="utf-8")
    missing_cut = (
        f"## Migration notes (v{VERDICT_SCHEMA_VERSION - 2} to "
        f"v{VERDICT_SCHEMA_VERSION - 1})\n"
    )
    broken = consumer_text.replace(missing_cut, "", 1)
    with pytest.raises(
        AssertionError,
        match=rf"\({VERDICT_SCHEMA_VERSION - 2}, {VERDICT_SCHEMA_VERSION - 1}\)",
    ):
        _assert_recent_verdict_migrations_are_documented(
            broken, VERDICT_SCHEMA_VERSION
        )


_B114_VARIANT_PARITY_TEXT = (
    "The coverage and no-coverage baselines must collect the same ordered node IDs.",
    "That collection equality crosses command variants; hook and runtime proofs are command-local.",
    "A cold candidate matches the no-coverage R2 baseline, and a declared fallback matches the coverage baseline.",
    "The two baseline hook fingerprints intentionally differ because pytest-cov is loaded only by the declared command.",
    "Each baseline must finish its complete suite with both the pytest session and process exit status equal to zero; a hook cannot mask a baseline failure.",
)


def _assert_b114_variant_parity_documents(documents: dict[str, str]) -> None:
    stale_claims = (
        "their reviewed hook fingerprints must match.",
        "the candidate's runtime hook and collection fingerprints must match the proof.",
        "candidate hook/runtime fingerprints still have to match the coverage baseline.",
        "both baseline hook fingerprints must match.",
    )
    for name, text in documents.items():
        normalized = re.sub(r"\s+", " ", text).casefold()
        for statement in _B114_VARIANT_PARITY_TEXT:
            assert statement.casefold() in normalized, (
                f"{name} is missing B114 baseline parity rule: {statement}"
            )
        for stale_claim in stale_claims:
            assert stale_claim.casefold() not in normalized, (
                f"{name} retains a false cross-variant hook claim: {stale_claim}"
            )


def test_b114_adopter_documents_describe_command_local_hook_proofs():
    documents = {
        "README.md": README.read_text(encoding="utf-8"),
        "CONSUMERS.md": CONSUMERS.read_text(encoding="utf-8"),
        "DESIGN-GUIDE.md": DESIGN_GUIDE.read_text(encoding="utf-8"),
    }
    _assert_b114_variant_parity_documents(documents)


def test_b114_document_parity_check_rejects_the_old_cross_variant_claim():
    documents = {"README.md": " ".join(_B114_VARIANT_PARITY_TEXT)}
    documents["README.md"] = documents["README.md"].replace(
        _B114_VARIANT_PARITY_TEXT[1],
        "Both baseline hook fingerprints must match.",
    )
    with pytest.raises(AssertionError, match="missing B114 baseline parity rule"):
        _assert_b114_variant_parity_documents(documents)


def test_sql_operator_effects_are_explained_in_all_three_user_documents():
    required_phrases = (
        "sql:widen-check-in",
        "not in",
        "singleton",
        "with check",
        "bounded integer",
        "char(n)",
    )
    for path in DOCS:
        text = path.read_text(encoding="utf-8").casefold()
        missing = [phrase for phrase in required_phrases if phrase not in text]
        assert not missing, (
            f"{path.relative_to(REPO_ROOT)} omits SQL operator effects: {missing}"
        )
        assert "needs an ad-hoc-construct mode" not in text, (
            f"{path.relative_to(REPO_ROOT)} still describes the old B132 harness gap"
        )


def test_rust_plan_and_spike_docs_match_the_methodology_contract():
    methodology = re.sub(
        r"\s+", " ", RUST_METHODOLOGY.read_text(encoding="utf-8")
    ).casefold()
    design = re.sub(r"\s+", " ", RUST_DESIGN.read_text(encoding="utf-8")).casefold()
    spikes = re.sub(r"\s+", " ", RUST_SPIKES.read_text(encoding="utf-8")).casefold()

    assert (
        "the t1 gate is sequence [`lint`, `assay-r1`]. at t2, `gate` is sequence "
        "[`lint`, `assay-r3`, `conformance`], without `assay-r1`; assay's release-time "
        "whole-project r1 floor is enforced by `assay-r3` (d1). `assay-r1` remains a t1 lane only."
    ) in methodology
    assert (
        "assay declares one `mechanism` per lane. t2 `assay-r3` uses the test-break "
        "(import-break) canary; the uncovered-line probe is a separate t3 lane (d2)."
    ) in methodology
    assert (
        "t1 is the sequence [`lint`, `assay-r1`]. t2 `gate` is the sequence "
        "[`lint`, `assay-r3`, `conformance`], without `assay-r1`; the release-time "
        "whole-project r1 floor is enforced by `assay-r3`, and `assay-r1` remains t1 only."
    ) in design
    assert (
        "t2 `assay-r3` uses the test-break (import-break) canary; the uncovered-line "
        "probe is a separate t3 lane."
    ) in design
    assert "`gate-full` is that t2 sequence and excludes `assay-r1`." in design
    assert (
        "t1 [`lint`, `assay-r1`], t2 [`lint`, `assay-r3`, `conformance`] without `assay-r1`"
        in spikes
    )
    assert "a separate t3 lane for the uncovered-line probe" in spikes
    assert (
        "t2 `assay-r3` uses one test-break/import-break receipt-writing canary mechanism"
        in spikes
    )

    assert (
        "the image must bake a manifest of every fetched `.crate` archive and run its "
        "precheck before every cargo lane command."
    ) in design
    assert (
        "the baked precheck must refuse an altered archive with both hashes and name "
        "a missing archive"
    ) in design
    assert "invoke the precheck before every cargo lane command:" in spikes
    assert "every rust cargo lane must run the manifest precheck before cargo" in spikes

    branch_decision = (
        "if the artifact has no `brda:` records and contains only zero-valued "
        "`brf:`/`brh:` markers, report branch capability as unavailable "
        "(`branches = none`), not as measured empty branch coverage."
    )
    assert branch_decision in design
    assert branch_decision in spikes

    assert (
        "run-gate currently has no network key. r-1 adds the lane key `network = \"none\"`"
        in design
    )
    assert (
        "environment selection is explicit, but current run-gate cannot enforce offline "
        "container networking."
    ) in spikes
    assert "r-1 adds this **lane-level** setting to every rust cargo lane:" in spikes
    assert (
        '[lanes.assay-r1] environment = "tester-unified-rust" network = "none"'
        in spikes
    )
    assert "for ephemeral lanes, run-gate must translate it to `--network=none`" in spikes


def test_assay_cli_skill_capabilities_match_the_current_registry():
    skill = ASSAY_CLI_SKILL.read_text(encoding="utf-8")
    items = _cli_skill_capability_items(skill)
    _assert_cli_skill_capability_items(items)
    assert "CONSUMERS" in skill
    readme = README.read_text(encoding="utf-8")
    assert (
        "JavaScript/TypeScript is supported at **R1, R2 by ingestion, and R3**"
        in readme
    )
    assert (
        '`judge.language = "javascript"` resolves at **R1, R2 by ingestion, and R3**.'
        in readme
    )
    design = DESIGN_GUIDE.read_text(encoding="utf-8")
    assert "`javascript` | R1, R2 by ingestion (B046), R3 canary (B087)" in design
    assert "`go` | R1 only (A-394)" in design


def test_assay_cli_skill_capability_check_detects_a_missing_ingested_pair():
    skill = ASSAY_CLI_SKILL.read_text(encoding="utf-8")
    items = _cli_skill_capability_items(skill)
    items.discard("JavaScript R2 (ingested Stryker report; B046)")
    with pytest.raises(AssertionError, match="missing=.*JavaScript R2"):
        _assert_cli_skill_capability_items(items)


def test_operator_language_is_absent_without_a_nonempty_prefix():
    assert operator_language("compare-swap") is None
    assert operator_language(":compare-swap") is None

# --- (1) TOML example extraction --------------------------------------------

#: A skip marker is the line immediately preceding a ```toml fence -- no
#: blank line between the two, so an author cannot "accidentally" leave a
#: marker orphaned above unrelated prose while the fence below it silently
#: goes unchecked.
_FENCE_RE = re.compile(
    r'(?:<!--\s*assay-doc-example:skip\s+reason="(?P<reason>[^"]*)"\s*-->\n)?'
    r"```toml\n(?P<body>.*?)\n```",
    re.DOTALL,
)


class TomlExample(NamedTuple):
    doc: Path
    line: int
    body: str
    skip_reason: str | None


def _extract_toml_examples(text: str, *, doc: Path = Path("<memory>")) -> list[TomlExample]:
    """Pure extraction over *text* -- kept separate from file I/O so the
    marker/no-marker logic itself is directly testable against synthetic
    fixtures, independent of what the real documents happen to contain today.
    """
    examples: list[TomlExample] = []
    for match in _FENCE_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        examples.append(
            TomlExample(
                doc=doc, line=line, body=match.group("body"), skip_reason=match.group("reason")
            )
        )
    return examples


def _extract_from_file(doc: Path) -> list[TomlExample]:
    text = doc.read_text(encoding="utf-8")
    return [ex._replace(doc=doc) for ex in _extract_toml_examples(text, doc=doc)]


def _all_examples() -> list[TomlExample]:
    examples: list[TomlExample] = []
    for doc in DOCS:
        examples.extend(_extract_from_file(doc))
    return examples


_ALL_EXAMPLES = _all_examples()
_LIVE_EXAMPLES = [ex for ex in _ALL_EXAMPLES if ex.skip_reason is None]
_SKIPPED_EXAMPLES = [ex for ex in _ALL_EXAMPLES if ex.skip_reason is not None]


def _materialize_lane_dependencies(project_root: Path, document: dict) -> None:
    """Pre-create exactly what :func:`assay.config.load_lane_file` checks for
    on disk at load time: a declared ``source_roots`` directory or file, and a
    declared ``canary.target`` file. ``judge.targets`` (B005) is deliberately
    left absent -- the loader itself never checks it, precisely so a
    whole-target lane stays judgeable from any commit (``_load_targets``'s
    own docstring)."""
    lanes = document.get("lanes", {})
    if not isinstance(lanes, dict):
        return
    for lane_table in lanes.values():
        if not isinstance(lane_table, dict):
            continue
        judge = lane_table.get("judge")
        if not isinstance(judge, dict):
            continue
        for root in judge.get("source_roots", ()):
            root_path = project_root / root
            if root_path.suffix:
                root_path.parent.mkdir(parents=True, exist_ok=True)
                if not root_path.exists():
                    root_path.write_text("# assay-doc-example source root\n", encoding="utf-8")
            else:
                root_path.mkdir(parents=True, exist_ok=True)
        canary = judge.get("canary")
        if isinstance(canary, dict) and "target" in canary:
            target_path = project_root / canary["target"]
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if not target_path.exists():
                target_path.write_text("# assay-doc-example canary target\n", encoding="utf-8")


def _check_example(example: TomlExample, tmp_path: Path) -> None:
    """The one checking routine both the parametrized real-document test and
    its must-fail control below call, so the control proves the ACTUAL
    checking logic can go red rather than a re-description of it."""
    document = tomllib.loads(example.body)
    assert document.get("schema_version") == LANE_SCHEMA_VERSION, (
        f"{example.doc.name}:{example.line} does not declare the current "
        f"LANE_SCHEMA_VERSION ({LANE_SCHEMA_VERSION}); got "
        f"{document.get('schema_version')!r}"
    )
    _materialize_lane_dependencies(tmp_path, document)
    lane_file_path = tmp_path / "assay.toml"
    lane_file_path.write_text(example.body, encoding="utf-8")
    load_lane_file(lane_file_path)  # raises LaneConfigError on any defect


@pytest.mark.parametrize(
    "example",
    _LIVE_EXAMPLES,
    ids=[f"{ex.doc.name}:{ex.line}" for ex in _LIVE_EXAMPLES],
)
def test_every_live_toml_example_parses_with_the_shipped_loader(
    example: TomlExample, tmp_path: Path
):
    _check_example(example, tmp_path)


def test_at_least_one_live_toml_example_exists_in_each_of_the_three_documents():
    """The must-succeed control for the extraction+parametrization above: if
    any one of the three documents had zero live examples, the parametrized
    test above would simply never run for it and silently report nothing
    wrong -- exactly the vacuous-check failure A-270(1) exists to prevent."""
    for doc in DOCS:
        live_for_doc = [ex for ex in _LIVE_EXAMPLES if ex.doc == doc]
        assert live_for_doc, f"{doc.name} has no live (non-skipped) TOML example"


def test_a_stale_schema_version_is_refused_by_the_same_check_that_passes_the_real_examples(
    tmp_path: Path,
):
    """Must-fail control, proving check (1) can go red: an otherwise
    well-formed lane declaring the OLD schema_version is refused by the exact
    routine the real, live examples above pass. Paired against a REAL live
    example (must-succeed, already proven above) that differs from this one
    ONLY in the schema_version line."""
    real = _LIVE_EXAMPLES[0].body
    stale = real.replace(
        f"schema_version = {LANE_SCHEMA_VERSION}", "schema_version = 1", 1
    )
    assert stale != real, "fixture setup bug: the replacement did not change anything"
    stale_example = TomlExample(doc=Path("<synthetic>"), line=0, body=stale, skip_reason=None)
    with pytest.raises(AssertionError, match="LANE_SCHEMA_VERSION"):
        _check_example(stale_example, tmp_path)


def test_a_malformed_lane_is_refused_by_the_loader_itself(tmp_path: Path):
    """A second, independent must-fail control: a document that declares the
    CURRENT schema_version but is otherwise malformed (missing a required
    top-level field) must still be refused -- proving the check does not
    stop at the version comparison and actually calls the real loader."""
    malformed = (
        f"schema_version = {LANE_SCHEMA_VERSION}\n\n"
        '[lanes.broken]\nscope = "S1"\nrigor = ["R0"]\nenforcement = "gate"\n'
        # argv/env/env_passthrough/budget/allow_argv_append deliberately omitted
    )
    example = TomlExample(doc=Path("<synthetic>"), line=0, body=malformed, skip_reason=None)
    with pytest.raises(LaneConfigError):
        _check_example(example, tmp_path)


def _rust_r2_template() -> TomlExample:
    """The CONSUMERS "Rust R2 lanes (cargo-mutants)" copy-paste lane (B245 U6),
    found by its lane name so a rename or a skip marker cannot silently drop it
    from the live set."""
    found = [
        ex
        for ex in _LIVE_EXAMPLES
        if ex.doc == CONSUMERS and "[lanes.assay-r2]" in ex.body
    ]
    assert len(found) == 1, "CONSUMERS.md must carry exactly one live assay-r2 template"
    return found[0]


def test_the_rust_r2_consumer_template_loads_and_carries_the_documented_flags(
    tmp_path: Path,
):
    example = _rust_r2_template()
    _check_example(example, tmp_path)  # the shipped loader accepts it
    lane = load_lane_file(tmp_path / "assay.toml").lane("assay-r2")

    assert lane.judge.mutation.format == "cargo-mutants-outcomes"
    assert lane.result_report.format == "cargo-mutants-outcomes"
    assert lane.judge.mode == "changed_lines"
    assert lane.judge.language == "rust"
    argv = list(lane.argv)
    assert argv[:2] == ["cargo", "mutants"]
    # D8's multiplier 10 and B560's 25 s floor, and no fixed --timeout (measured nowhere)
    assert argv[argv.index("--timeout-multiplier") + 1] == "10"
    assert argv[argv.index("--minimum-test-timeout") + 1] == "25"
    assert "--timeout" not in argv
    assert argv[argv.index("--test-tool") + 1] == "nextest"
    assert "--test-workspace=true" in argv
    assert "--cargo-arg=--locked" in argv and "--cargo-arg=--offline" in argv
    assert argv[argv.index("--in-diff") + 1] == "{assay.changed_diff}"
    assert argv.count("{assay.changed_diff}") == 1
    # the three spellings of <out> name one directory
    output = argv[argv.index("--output") + 1]
    assert output == lane.result_report.path == lane.judge.mutation.artifact
    # the prose documents the same facts the template relies on
    full_text = CONSUMERS.read_text(encoding="utf-8")
    heading = "## Rust R2 lanes (cargo-mutants)"
    assert heading in full_text
    # only the new section's own text counts (`.gitignore` appears elsewhere)
    text = full_text.split(heading, 1)[1].split("\n## ", 1)[0]
    for required in (
        "`--test-tool nextest` is REQUIRED",
        "`.gitignore`",
        "crashed > timeout > survivors",
        "`mutants.out` as the artifact name",
        "`judgment.r2.changed_diff`",
        "`judgment.r2.report_absent`",
        "`NO_MUTANTS`",
        "`MUTANTS_SURVIVED`",
        "`LANE_TIMEOUT`",
        "`EXEC_FAILED`",
        "`UNREADABLE_ARTIFACT`",
        "`mutants.json`",
    ):
        assert required in text, f"CONSUMERS.md Rust R2 section omits {required!r}"


@pytest.mark.parametrize(
    ("replacements", "message"),
    [
        ((('"--in-diff", "{assay.changed_diff}"', '"--in-diff={assay.changed_diff}"'),), "placeholder"),
        ((('  "--in-diff", "{assay.changed_diff}",\n', ""),), "must carry"),
        ((('"--output", "assay-mutants-out"', '"--output", "elsewhere"'),), "'--output'"),
        # the three spellings disagree: only `artifact` moves
        (
            (('artifact = "assay-mutants-out"', 'artifact = "assay-mutants-out/sub"'),),
            "result_report.path",
        ),
        # `artifact` and `result_report.path` agree on a `mutants.out` name:
        # trips the `mutants.out` rule, not the spelling-agreement rule
        (
            (
                ('artifact = "assay-mutants-out"', 'artifact = "assay-mutants-out/mutants.out"'),
                ('path = "assay-mutants-out"', 'path = "assay-mutants-out/mutants.out"'),
            ),
            "names the directory cargo-mutants itself creates",
        ),
        ((('source_roots = ["crates/core/src", "crates/io/src"]', 'source_roots = ["."]'),), "source_roots"),
    ],
)
def test_a_broken_rust_r2_template_is_refused_by_the_same_check(
    tmp_path: Path, replacements: tuple, message: str
):
    """Must-fail controls for the check above: each mutation of the real
    template breaks one documented rule and is refused by the shipped loader
    with THAT rule's message."""
    template = _rust_r2_template()
    broken_body = template.body
    for old, new in replacements:
        assert old in broken_body, f"fixture setup bug: {old!r} not in the template"
        broken_body = broken_body.replace(old, new, 1)
    assert broken_body != template.body, "fixture setup bug: nothing was replaced"
    broken = template._replace(body=broken_body)
    with pytest.raises(LaneConfigError, match=re.escape(message)):
        _check_example(broken, tmp_path)


def test_a_marked_fragment_is_excluded_from_the_live_set():
    """The skip marker itself is a documented opt-out, not a silent one:
    prove the extractor actually recognizes it (must-succeed) and that an
    otherwise-identical fence with NO marker is NOT excluded (the paired
    must-fail control -- absent the marker, the same fragment would have
    entered the live set and failed to parse)."""
    marked = (
        '<!-- assay-doc-example:skip reason="illustrative fragment only" -->\n'
        "```toml\nnot a real lane\n```\n"
    )
    unmarked = "```toml\nnot a real lane\n```\n"
    marked_examples = _extract_toml_examples(marked)
    unmarked_examples = _extract_toml_examples(unmarked)
    assert len(marked_examples) == 1
    assert marked_examples[0].skip_reason == "illustrative fragment only"
    assert len(unmarked_examples) == 1
    assert unmarked_examples[0].skip_reason is None


def test_every_skip_marker_in_the_real_documents_carries_a_non_empty_reason():
    assert _SKIPPED_EXAMPLES, "expected at least one deliberately-skipped fragment"
    for ex in _SKIPPED_EXAMPLES:
        assert ex.skip_reason.strip(), f"{ex.doc.name}:{ex.line} has an empty skip reason"


# --- `_materialize_lane_dependencies` -- exercised directly, not only        --
# --- incidentally through the real documents' own shapes ---------------------


def test_materialize_lane_dependencies_ignores_a_non_dict_lanes_table(tmp_path: Path):
    _materialize_lane_dependencies(tmp_path, {"lanes": "not-a-table"})
    assert list(tmp_path.iterdir()) == []


def test_materialize_lane_dependencies_ignores_a_non_dict_lane_entry(tmp_path: Path):
    _materialize_lane_dependencies(tmp_path, {"lanes": {"x": "not-a-table"}})
    assert list(tmp_path.iterdir()) == []


def test_materialize_lane_dependencies_ignores_a_lane_with_no_judge_table(tmp_path: Path):
    """Paired must-succeed control below (creates a source root) proves this
    is genuinely about the ABSENT judge table, not a fixture that happens to
    create nothing for some other reason."""
    _materialize_lane_dependencies(tmp_path, {"lanes": {"x": {"scope": "S1"}}})
    assert list(tmp_path.iterdir()) == []


def test_materialize_lane_dependencies_ignores_a_judge_with_no_source_roots_or_canary(
    tmp_path: Path,
):
    _materialize_lane_dependencies(tmp_path, {"lanes": {"x": {"judge": {}}}})
    assert list(tmp_path.iterdir()) == []


def test_materialize_lane_dependencies_creates_declared_source_roots(tmp_path: Path):
    _materialize_lane_dependencies(
        tmp_path, {"lanes": {"x": {"judge": {"source_roots": ["a/b"]}}}}
    )
    assert (tmp_path / "a" / "b").is_dir()


def test_materialize_lane_dependencies_creates_a_file_source_root(tmp_path: Path):
    _materialize_lane_dependencies(
        tmp_path, {"lanes": {"x": {"judge": {"source_roots": ["src/owned.py"]}}}}
    )
    assert (tmp_path / "src" / "owned.py").is_file()


def test_materialize_lane_dependencies_creates_a_declared_canary_target_only_if_missing(
    tmp_path: Path,
):
    doc = {"lanes": {"x": {"judge": {"canary": {"target": "c/d.py"}}}}}
    _materialize_lane_dependencies(tmp_path, doc)
    created = tmp_path / "c" / "d.py"
    assert created.is_file()
    # Second call over a target that already exists must not clobber real
    # content -- the paired must-succeed control for the branch above.
    created.write_text("real content\n", encoding="utf-8")
    _materialize_lane_dependencies(tmp_path, doc)
    assert created.read_text(encoding="utf-8") == "real content\n"


# --- (2) closed public vocabulary coverage ----------------------------------


def _docs_text() -> str:
    return "\n".join(doc.read_text(encoding="utf-8") for doc in DOCS)


def _missing_from(values: frozenset[str] | tuple[str, ...], haystack: str) -> set[str]:
    return {value for value in values if value not in haystack}


def test_every_snapshot_selection_value_is_documented():
    assert SNAPSHOT_SELECTIONS, "SNAPSHOT_SELECTIONS must not be empty"
    missing = _missing_from(SNAPSHOT_SELECTIONS, _docs_text())
    assert not missing, f"undocumented isolation.snapshot_selection value(s): {missing}"


def test_every_judge_mode_value_is_documented():
    assert JUDGE_MODES, "JUDGE_MODES must not be empty"
    missing = _missing_from(JUDGE_MODES, _docs_text())
    assert not missing, f"undocumented judge.mode value(s): {missing}"


def test_every_judge_base_source_value_is_documented():
    """(B019/A-328) `judge.base_source` is a closed vocabulary a consumer
    TYPES, so it joins `judge.mode` and `isolation.snapshot_selection` under
    the same rule: a value nobody can find in the docs is a value nobody can
    adopt.

    The FIELD NAME is asserted alongside the values (round-1 review, m4).
    `declared` is an ordinary English word appearing 118 times in these docs
    at the base commit, so a values-only check is carried by prose that has
    nothing to do with this field; `base_source` appeared zero times.
    """
    assert JUDGE_BASE_SOURCES, "JUDGE_BASE_SOURCES must not be empty"
    missing = _missing_from(JUDGE_BASE_SOURCES, _docs_text())
    assert not missing, f"undocumented judge.base_source value(s): {missing}"
    assert "base_source" in _docs_text(), "the judge.base_source FIELD is undocumented"


def test_every_judge_artifact_kind_is_documented():
    """(B018/A-327) `judge_provenance.artifact` is not typed into a lane file,
    but it IS read out of every verdict, and a consumer comparing a digest has
    to know which of the two release files each kind names.

    Asserting the values alone is VACUOUS here and the round-1 review (m4)
    measured why: at the base commit, before one line of B018 documentation
    existed, `wheel` already appeared 35 times in these docs and `zipapp` 6 —
    both are ordinary words in a packaging document. The test would have
    passed on a tree with no `judge_provenance` documentation at all, i.e. it
    could never fail for the reason it exists. The field name carries the
    check: `judge_provenance` appeared zero times at base.
    """
    assert JUDGE_ARTIFACT_KINDS, "JUDGE_ARTIFACT_KINDS must not be empty"
    docs = _docs_text()
    missing = _missing_from(JUDGE_ARTIFACT_KINDS, docs)
    assert not missing, f"undocumented judge_provenance.artifact value(s): {missing}"
    assert "judge_provenance" in docs, "the judge_provenance FIELD is undocumented"
    # Each kind must appear as a quoted/backticked value of THIS field, not as
    # the bare English word -- which is what made the values-only check vacuous.
    for kind in JUDGE_ARTIFACT_KINDS:
        assert f'"{kind}"' in docs or f"`{kind}`" in docs, (
            f"judge_provenance.artifact value {kind!r} is never documented as a "
            f"literal value -- only as a bare word, which any packaging prose "
            f"satisfies by accident"
        )


def test_every_rigor_level_is_documented():
    assert RIGOR_LEVELS, "RIGOR_LEVELS must not be empty"
    missing = _missing_from(RIGOR_LEVELS, _docs_text())
    assert not missing, f"undocumented rigor level(s): {missing}"


def test_every_coverage_format_is_documented():
    formats = tuple(FORMAT_REGISTRY)
    assert formats, "FORMAT_REGISTRY must not be empty"
    missing = _missing_from(formats, _docs_text())
    assert not missing, f"undocumented coverage format(s): {missing}"


def test_every_coverage_producer_is_documented():
    """(B045) The sixth derived vocabulary.

    A producer name is a value a consumer must TYPE into `assay.toml`, so
    AGENTS.md's mandate 2 applies to it in full: every value of every closed
    public vocabulary a consumer must type appears in at least one of the
    three documents, so a capability cannot ship undocumented.

    This deliberately covers the REFUSED names too (`vitest-v8`, `jest-v8`,
    `c8`). They are the values a consumer is most likely to reach for, and a
    refusal that names a producer the documentation never mentions is a
    refusal a reader cannot act on.
    """
    producers = tuple(
        name
        for vocabulary in COVERAGE_PRODUCERS_BY_FORMAT.values()
        for name in vocabulary
    )
    assert producers, "COVERAGE_PRODUCERS_BY_FORMAT must not be empty"
    missing = _missing_from(producers, _docs_text())
    assert not missing, f"undocumented coverage producer(s): {missing}"


def test_every_format_requiring_a_producer_is_documented_as_requiring_one():
    """A vocabulary value being *mentioned* is not the same as its
    REQUIREDNESS being documented — the fact a consumer actually trips over.
    Checked as a co-occurrence rather than an exact sentence so the prose can
    be rewritten without this going red for the wrong reason.
    """
    text = _docs_text()
    for fmt in COVERAGE_PRODUCER_REQUIRED_FORMATS:
        assert fmt in text, f"format {fmt} requiring a producer is undocumented"
        assert "required" in text.lower(), (
            f"nothing in the three documents says {fmt}'s producer is required"
        )


def test_every_reason_code_is_documented():
    """(A-277) The fifth derived vocabulary, added in wave 2 because the
    first four did not include it and `ALL_MUTANTS_EQUIVALENT` was therefore
    absent from every user-facing document from v5 until wave 2 found it --
    while the DESIGN-GUIDE's own table declared itself CLOSED and told
    implementers to stop and ask for anything not listed."""
    codes = tuple(code.value for code in ReasonCode)
    assert codes, "ReasonCode must not be empty"
    missing = _missing_from(codes, _docs_text())
    assert not missing, f"undocumented reason_code(s): {missing}"


def test_resource_observation_applicability_values_are_documented():
    """B148's machine-readable applicability values are public vocabulary."""
    text = _docs_text()
    for value in (
        "none",
        "conditional_native_r2_candidates",
        "selected_candidates",
    ):
        assert f'"{value}"' in text, f"undocumented resource applicability: {value}"


def test_every_evidence_source_is_documented():
    """(B004/A-430) A pre-existing gap the carve itself named: check (2)
    covered four vocabularies (later five, with reason codes) but never
    `judge.evidence[].source` -- a closed public vocabulary a consumer TYPES,
    exactly the shape mandate 2 exists for, that happened to have only one
    member (`"attested"`) until this release. B004 makes the gap concrete by
    adding a second value (`"adjudicated"`), so it is closed here rather than
    left for a future addition to trip over again.

    Each value is asserted as a QUOTED/backticked literal, not merely a bare
    word -- `attested` and `adjudicated` are specific enough that an
    accidental-prose false pass is unlikely, but the stronger check costs
    nothing and matches this module's own established bar
    (`judge_provenance.artifact`'s check, above).
    """
    assert EVIDENCE_SOURCES, "EVIDENCE_SOURCES must not be empty"
    docs = _docs_text()
    missing = _missing_from(EVIDENCE_SOURCES, docs)
    assert not missing, f"undocumented judge.evidence[].source value(s): {missing}"
    assert "judge.evidence" in docs, "the judge.evidence FIELD is undocumented"
    for source in EVIDENCE_SOURCES:
        assert f'"{source}"' in docs or f"`{source}`" in docs, (
            f"judge.evidence[].source value {source!r} is never documented as "
            f"a literal value"
        )


#: (P34/A-287) The sixth derived vocabulary. `judge.mutation.operators` is a
#: closed public vocabulary a consumer types, and `MUTATION_OPERATORS` (all
#: 14 names across python/go/sql) is NOT the right required set: the
#: controller's ruling is that adding it wholesale would demand documenting
#: three `go:*` operators for which no adapter is registered and no
#: producer exists in THIS build -- documenting an operator a consumer
#: cannot actually run is worse than the gap it closes. So the required set
#: is scoped to the operators of every language this build registers **at
#: R2**, derived through `vocabulary.MUTATION_OPERATORS_BY_LANGUAGE` rather
#: than hand-copied (today: python and sql).
#:
#: **The `at R2` qualifier was added in Wave C (A-394), and it is a
#: correction rather than a refinement.** This comment used to promise that
#: "the day a later package registers a Go adapter, this set expands BY
#: ITSELF" -- and the derivation was `frozenset(_built_in_registry().entries)`,
#: every registered language regardless of level. That promise assumed a Go
#: registration would arrive WITH a mutation path. It did not: A-394
#: registers `go` at `{"R1"}` only, `GoAdapter.generate_mutation_sites` is
#: unconditionally `UNSUPPORTED`, and R2/R3 stay unregistered. So the
#: automatic expansion fired and demanded documentation for three `go:*`
#: operators that no lane in this build can reach -- which is precisely the
#: outcome the controller's own ruling above rejects ("documenting an
#: operator a consumer cannot actually run is worse than the gap it
#: closes"). The set expanded by itself, in the wrong direction, for a
#: reason the original derivation could not express.
#:
#: R2 is the right axis because it is the level at which a mutation operator
#: is reachable AT ALL: `judge.mutation.operators` belongs to an R2 lane, so
#: a language registered only at R1 has no path along which any of its
#: operators could be typed by a consumer. Note this changes NO set today --
#: R2-registered is `{python, sql, javascript}`, javascript has no operator
#: entry, so required stays python's 4 + sql's 7 and excluded stays go's 3.
#: That it is a no-op on today's values is the point: it restores the
#: behaviour the ruling intended, and it will now also be correct for the
#: later package that gives Go a real R2.
_R2_REGISTERED_LANGUAGES: frozenset[str] = frozenset(
    name
    for name, entry in _built_in_registry().entries.items()
    if "R2" in entry.rigor
)

REQUIRED_MUTATION_OPERATORS: frozenset[str] = frozenset(
    operator
    for language in _R2_REGISTERED_LANGUAGES
    for operator in MUTATION_OPERATORS_BY_LANGUAGE.get(language, ())
)


def test_every_registered_language_mutation_operator_is_documented():
    """(A-287) The must-succeed proof for check (2)'s sixth vocabulary: every
    operator of every REGISTERED language -- not the whole closed catalogue
    -- appears in at least one of the three documents. Non-empty per A-278:
    a check with nothing to check is not a passing check."""
    assert REQUIRED_MUTATION_OPERATORS, "required mutation-operator set must not be empty"
    missing = _missing_from(REQUIRED_MUTATION_OPERATORS, _docs_text())
    assert not missing, f"undocumented mutation operator(s): {missing}"


def test_the_undocumented_mutation_operators_are_exactly_the_unregistered_languages():
    """(A-287) The companion test the ruling itself requires: the operators
    this check deliberately does NOT demand documentation for
    (`MUTATION_OPERATORS` minus the required set) must be EXACTLY the
    operators of the languages this build does not register **at R2**
    (today: go's three) -- never a looser "some operators are excluded"
    claim, and never vacuously empty (which would mean this build's registry
    already covers the whole closed catalogue and the scoping bought
    nothing).

    Wave C (A-394) is why this reads "at R2" rather than "at all": `go` is
    now registered at R1, so the unqualified reading would have made
    `unregistered_languages` EMPTY and tripped the vacuity guard below --
    correctly, because the required set had by then silently grown to demand
    documentation for three unreachable `go:*` operators. See the comment on
    `_R2_REGISTERED_LANGUAGES`. The vacuity guard did its job: it is the
    reason that expansion was caught rather than shipped."""
    unregistered_languages = (
        frozenset(MUTATION_OPERATORS_BY_LANGUAGE) - _R2_REGISTERED_LANGUAGES
    )
    assert unregistered_languages, (
        "expected at least one language with mutation operators that this "
        "build does not register at R2 (today: go) -- a build registering "
        "every such language at R2 would make this assertion vacuous"
    )
    excluded = frozenset(MUTATION_OPERATORS) - REQUIRED_MUTATION_OPERATORS
    expected_excluded = frozenset(
        operator
        for language in unregistered_languages
        for operator in MUTATION_OPERATORS_BY_LANGUAGE[language]
    )
    assert excluded == expected_excluded
    assert excluded, "excluded mutation-operator set must not be empty"


def test_a_fabricated_vocabulary_value_is_reported_missing_the_broken_control():
    """Must-fail control for check (2): the exact membership-checking
    routine every vocabulary test above calls must actually detect an
    absent value, proving the check is not vacuously true for any input.
    Paired against the six real, non-empty derived sets above, which all
    pass the identical routine."""
    fabricated = frozenset({"this-value-does-not-appear-in-any-shipped-doc-9f3c2"})
    missing = _missing_from(fabricated, _docs_text())
    assert missing == fabricated


def test_derived_vocabularies_are_not_accidentally_identical_placeholders():
    """Guards against a degenerate derivation (e.g. every vocabulary
    resolving to the same single-element set) that would let the checks
    above pass without actually exercising six independent module facts."""
    reason_codes = {code.value for code in ReasonCode}
    assert SNAPSHOT_SELECTIONS != JUDGE_MODES
    assert set(RIGOR_LEVELS) != SNAPSHOT_SELECTIONS
    assert set(FORMAT_REGISTRY) != JUDGE_MODES
    assert reason_codes != set(FORMAT_REGISTRY)
    assert reason_codes != set(RIGOR_LEVELS)
    assert REQUIRED_MUTATION_OPERATORS != SNAPSHOT_SELECTIONS
    assert REQUIRED_MUTATION_OPERATORS != JUDGE_MODES
    assert REQUIRED_MUTATION_OPERATORS != set(RIGOR_LEVELS)
    assert REQUIRED_MUTATION_OPERATORS != set(FORMAT_REGISTRY)
    assert REQUIRED_MUTATION_OPERATORS != reason_codes
    assert JUDGE_BASE_SOURCES != JUDGE_MODES
    assert JUDGE_BASE_SOURCES != SNAPSHOT_SELECTIONS
    assert set(JUDGE_ARTIFACT_KINDS) != JUDGE_BASE_SOURCES
    assert set(JUDGE_ARTIFACT_KINDS) != JUDGE_MODES
    assert EVIDENCE_SOURCES != JUDGE_MODES
    assert EVIDENCE_SOURCES != SNAPSHOT_SELECTIONS
    assert EVIDENCE_SOURCES != set(RIGOR_LEVELS)
    assert EVIDENCE_SOURCES != JUDGE_BASE_SOURCES
    assert EVIDENCE_SOURCES != set(JUDGE_ARTIFACT_KINDS)


# --- (3) DESIGN-GUIDE anchor resolution --------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
_LINK_RE = re.compile(r"\]\(docs/DESIGN-GUIDE\.md#([A-Za-z0-9_-]+)\)")
_CROSS_DOC_LINK_RE = re.compile(
    r"\]\((?P<target>(?:docs/)?(?:README|CONSUMERS|DESIGN-GUIDE)\.md)"
    r"#(?P<anchor>[^)\s]+)\)"
)
_HTML_ID_RE = re.compile(r"<a\s+id=[\"']([^\"']+)[\"']\s*>\s*</a>", re.IGNORECASE)


def _github_slug(heading_text: str) -> str:
    """GitHub's own heading-anchor algorithm, reverse-engineered against this
    file's own PRE-EXISTING links (verified below against real anchors this
    module did not invent): lowercase; drop every character that is not a
    letter, digit, space, hyphen or underscore; then replace each remaining
    space with a hyphen (one for one -- runs of spaces become runs of
    hyphens, never collapsed to one)."""
    lowered = heading_text.lower()
    kept = "".join(ch for ch in lowered if ch.isalnum() or ch in " -_")
    return kept.replace(" ", "-")


def _design_guide_anchors() -> set[str]:
    text = DESIGN_GUIDE.read_text(encoding="utf-8")
    return {_github_slug(match.group(2)) for match in _HEADING_RE.finditer(text)}


def _readme_design_guide_links() -> list[str]:
    text = README.read_text(encoding="utf-8")
    return _LINK_RE.findall(text)


def _document_anchors(doc: Path) -> set[str]:
    text = doc.read_text(encoding="utf-8")
    return {_github_slug(match.group(2)) for match in _HEADING_RE.finditer(text)} | set(
        _HTML_ID_RE.findall(text)
    )


def _cross_document_links() -> list[tuple[Path, Path, str]]:
    links: list[tuple[Path, Path, str]] = []
    for source in DOCS:
        text = source.read_text(encoding="utf-8")
        for match in _CROSS_DOC_LINK_RE.finditer(text):
            target = (source.parent / match.group("target")).resolve()
            links.append((source.resolve(), target, match.group("anchor")))
    return links


def _dangling_cross_document_links(
    links: list[tuple[Path, Path, str]], anchors_by_doc: dict[Path, set[str]]
) -> list[str]:
    dangling: list[str] = []
    for source, target, anchor in links:
        if target not in anchors_by_doc or anchor not in anchors_by_doc[target]:
            dangling.append(f"{source.name} -> {target.name}#{anchor}")
    return dangling


def test_slugify_reproduces_known_preexisting_anchors():
    """Differential proof the slugify function is right, not merely
    self-consistent: these three anchors existed in README.md's links to
    DESIGN-GUIDE.md before this wave touched either file, so they are an
    independent check on the algorithm rather than a value this module
    could have derived from its own bug."""
    assert _github_slug("0. The one invariant") == "0-the-one-invariant"
    assert _github_slug("3. The three tiers of evidence") == "3-the-three-tiers-of-evidence"
    assert (
        _github_slug("4. The boundary with ciu, and why they are not one tool")
        == "4-the-boundary-with-ciu-and-why-they-are-not-one-tool"
    )
    # CMRU / tester-unified integration (docs/CONSUMERS.md) -- the double
    # hyphen is not a typo: removing "/" from " / " leaves two spaces, and
    # GitHub replaces spaces one-for-one rather than collapsing runs.
    assert _github_slug("CMRU / tester-unified integration") == "cmru--tester-unified-integration"


def test_every_readme_design_guide_link_resolves():
    links = _readme_design_guide_links()
    assert links, "expected at least one docs/DESIGN-GUIDE.md#... link in README.md"
    anchors = _design_guide_anchors()
    assert anchors, "DESIGN-GUIDE.md must have at least one heading"
    dangling = [link for link in links if link not in anchors]
    assert not dangling, f"dangling README -> DESIGN-GUIDE anchor(s): {dangling}"


def test_every_cross_document_anchor_resolves():
    links = _cross_document_links()
    assert links, "expected cross-document anchors among the public docs"
    anchors_by_doc = {doc.resolve(): _document_anchors(doc) for doc in DOCS}
    dangling = _dangling_cross_document_links(links, anchors_by_doc)
    assert not dangling, f"dangling cross-document anchor(s): {dangling}"


def test_a_dangling_cross_document_anchor_is_detected_by_the_same_sweep():
    """Must-fail control for the all-doc anchor sweep above."""
    anchors_by_doc = {doc.resolve(): _document_anchors(doc) for doc in DOCS}
    fabricated_anchor = "this-wave-anchor-does-not-exist-26f4d"
    assert fabricated_anchor not in anchors_by_doc[DESIGN_GUIDE.resolve()]
    dangling = _dangling_cross_document_links(
        [(README.resolve(), DESIGN_GUIDE.resolve(), fabricated_anchor)],
        anchors_by_doc,
    )
    assert dangling == [f"README.md -> DESIGN-GUIDE.md#{fabricated_anchor}"]


def test_a_dangling_anchor_is_detected_the_broken_control():
    """Must-fail control for check (3): a link naming an anchor DESIGN-GUIDE
    does not carry must be reported dangling by the same membership check
    the real links above pass."""
    anchors = _design_guide_anchors()
    fabricated_anchor = "this-heading-does-not-exist-in-design-guide-7a1e9"
    assert fabricated_anchor not in anchors
    dangling = [link for link in [fabricated_anchor] if link not in anchors]
    assert dangling == [fabricated_anchor]


def test_wave1_new_anchors_are_present_and_resolve():
    """Names the specific wave-1 anchors README links to, so a future rename
    of any one of these headings fails here with a clear cause instead of
    only inside the generic sweep above."""
    anchors = _design_guide_anchors()
    for expected in (
        "two-r1-modes-one-claim-per-lane-a-260",
        "branch-coverage-is-judged-whenever-the-artifact-reports-it-a-258",
        "require_branch-governs-absence-never-presence-a-259",
        "snapshot-selection-an-affirmative-materialisation-boundary-not-a-sandbox-b006a",
        "full-source-self-qualification-b105",
    ):
        assert expected in anchors, f"missing DESIGN-GUIDE anchor: {expected}"
        assert expected in _readme_design_guide_links(), (
            f"README does not link to {expected}"
        )


def test_host_load_verdict_contract_is_linked_from_reader_docs():
    anchor = "host-load-and-verdicts"
    assert anchor in _design_guide_anchors()
    assert "Credit or blocking effect" in DESIGN_GUIDE.read_text(encoding="utf-8")
    for document in (README, CONSUMERS):
        text = document.read_text(encoding="utf-8")
        assert f"DESIGN-GUIDE.md#{anchor}" in text, (
            f"{document.name} does not point to the shared host-load contract"
        )


def test_provisional_self_qualification_is_documented_across_the_public_docs():
    for document in DOCS:
        text = document.read_text(encoding="utf-8")
        assert "self-qualification-provisional" in text, (
            f"{document.name} does not name the provisional qualification lane"
        )
    gate = (REPO_ROOT / "tools" / "self-qualification-gate.sh").read_text(encoding="utf-8")
    assert re.search(r"^WINDOW", gate, re.MULTILINE) is None
    normalized = {
        document: " ".join(document.read_text(encoding="utf-8").split())
        for document in DOCS
    }
    assert all("12.3.0" not in text for text in normalized.values())

    for required in (
        "R0, R1 over all of `src/assay`",
        "the R3 canary",
        ".assay/mutation-postponed-assay.json",
        '"result": "provisional"',
        "CMRU's isolated `run-tests` step",
    ):
        assert required in normalized[CONSUMERS], (
            f"CONSUMERS.md omits provisional lane fact {required!r}"
        )
    expected_anchor = "provisional-release-qualification-b169-b170"
    assert expected_anchor in _design_guide_anchors()
    assert expected_anchor in _document_anchors(CONSUMERS)
    assert expected_anchor in _readme_design_guide_links()


def test_native_r2_resume_and_progress_contract_is_documented_across_public_docs():
    build_note = (
        "A new Assay build re-executes resumed campaign state because the Assay "
        "version is part of the judge identity."
    )
    for document in DOCS:
        text = document.read_text(encoding="utf-8")
        assert build_note in " ".join(text.split()), (
            f"{document.name} omits the new-build resume behavior"
        )
        assert "--resume --rejudge-outcome crashed" in text, (
            f"{document.name} omits the crashed-candidate recovery command"
        )
        assert "--rejudge crashed" not in " ".join(text.split()), (
            f"{document.name} uses candidate IDs where an outcome bucket is required"
        )
        assert "resource_limit_changes" in text, (
            f"{document.name} omits the candidate progress field"
        )


def test_p4_liveness_issues_and_plan_only_progress_disclosure_are_pinned():
    # Whole history, not the current sections: the P4 entry stays in its release.
    changes = " ".join((REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8").split())
    consumers = " ".join(CONSUMERS.read_text(encoding="utf-8").split())
    design = " ".join(DESIGN_GUIDE.read_text(encoding="utf-8").split())
    readme = " ".join(README.read_text(encoding="utf-8").split())
    assay_toml = " ".join((REPO_ROOT / "assay.toml").read_text(encoding="utf-8").split())
    config = " ".join(
        (REPO_ROOT / "src" / "assay" / "config.py")
        .read_text(encoding="utf-8")
        .split()
    )
    backlog = " ".join(
        (REPO_ROOT / "nyxloom-trove" / "4-backlog.md")
        .read_text(encoding="utf-8")
        .split()
    )

    assert "max(3 x baseline wall, baseline wall + 60s)" in changes
    assert "parallel suite can consume more baseline tree CPU than wall time" in changes
    assert "never counts as `killed`" in changes
    assert "max(10 x that test's baseline seconds, 60s)" in changes
    assert "randomized test order can stop a healthy candidate as `hung`" in changes
    assert "four times the CPU-without-progress bound" in changes
    assert "unclassified as `BUDGET_EXCEEDED`/`LANE_TIMEOUT`" in changes
    assert "same stop repeats on every resume" in changes
    assert "The `plan` record reports plan-time eligibility only" in changes
    assert "Whether a candidate's budget is advisory is decided at runtime after its CPU reads" in changes
    assert "150-minute assay-command budget" in changes
    assert "3-hour inner command cap" in changes
    assert "effective total is therefore at most 3 hours from container entry" in changes
    assert "effective whole-container bound is 3h" in assay_toml

    for text, paragraph in (
        (
            readme,
            "Where the progress watch is not armed (see the P4 migration note), "
            "a configured candidate budget that expires before a complete clean "
            "idle window remains an incomplete `budget_exceeded` result",
        ),
        (
            readme,
            "Where the progress watch is not armed (see the P4 migration note), "
            "continued CPU work reaches the configured budget",
        ),
        (
            consumers,
            "Where the progress watch is not armed (see the P4 migration note), "
            "if CPU keeps growing, the candidate remains incomplete until its "
            "configured budget",
        ),
    ):
        assert paragraph in text

    assert (
        "progress_bound` on the `plan` progress event only; it is not included "
        "in the verdict"
    ) in consumers
    assert "`candidate-cpu-unreadable` is not a `progress_bound.reason`" in consumers
    assert "`budget-expired-watch-unarmed`" in consumers
    assert "The first `session_finish` closes the per-test window" in consumers
    assert "session or module fixture cost moving to another nodeid under randomized order" in consumers
    assert (
        "the time to a `hung` stop is about that bound divided by the candidate's "
        "average process-tree CPU share"
    ) in consumers
    assert "unclassified fatal `BUDGET_EXCEEDED`/`LANE_TIMEOUT`" in consumers
    assert "writes no candidate result or mutation bucket" in consumers
    assert "The stop is remembered in `.wall-stops.v1`" in consumers
    assert (
        "dispatches every remembered candidate after the other pending ones"
    ) in consumers
    assert "Only `clear` intervals advance `liveness_clock`" in changes
    assert "Before the first comparable interval the stop uses plain wall time" in changes
    assert "later unreadable intervals remain `unknown` and pause the eligible clock" in changes
    assert "The wall fallback can stop a candidate starved by host load when pressure data is never comparable" in changes
    assert "does not identify whether the candidate stalled or the host starved it" in changes
    stream_break = (
        "An event stream breaks after at least one record has been read if the "
        "file is replaced (device/inode change), truncated, vanishes, or cannot "
        "be read; its first appearance is not a break."
    )
    disarmed_bounds = (
        "the CPU-without-progress `hung` bound, the per-test bound, and the "
        "no-progress wall stop are disarmed for the rest of that candidate run"
    )
    binding_budget = (
        "The candidate budget then binds through the same path used when "
        "candidate CPU is unreadable"
    )
    same_inode_limit = (
        "same-inode rewrite that is not shorter than the reader's offset "
        "between polls looks like an append, so candidate code can forge progress"
    )
    for text in (changes, consumers, design, config, backlog):
        assert stream_break in text
        assert disarmed_bounds in text
        assert binding_budget in text
    for text in (changes, consumers, design, config):
        assert same_inode_limit in text
        assert "With `budget_per_candidate = \"none\"`, only the lane deadline remains" in text
        assert "The idle rule keeps its origin/main current-file counting" in text
    assert "After a stream break, `tests_completed` covers only the current event file" in consumers
    assert "Before the first comparable pressure interval (`clear` or `stalled` from the resource comparator), it uses plain wall time" in consumers
    assert "only `clear` intervals advance it" in consumers
    assert "without restoring the wall fallback" in consumers
    assert "Continuous pressure can delay or prevent the stop" in consumers
    assert "candidate starved by host load can still be stopped after four times the bound" in consumers
    assert "cannot distinguish host starvation from a candidate stall" in consumers
    assert "separate no-progress wall backstop is a fatal `BUDGET_EXCEEDED`/`LANE_TIMEOUT`" in design
    assert "only `clear` intervals advance" in design
    assert "does not become `budget_exceeded`" in design
    assert "candidate starved by host load can still be stopped after four times the bound" in design
    assert "cannot distinguish host starvation from a candidate stall" in design
    assert "ends the sweep as an unclassified lane timeout" in design
    assert "The fallback can stop a candidate starved by host load when pressure data is never comparable" in config
    assert "This ends the sweep as an unclassified attempt" in config
    assert "candidate starved by host load after four times the bound" in backlog


def test_p4_liveness_hook_docs_follow_the_pinned_hook_list():
    consumers = " ".join(CONSUMERS.read_text(encoding="utf-8").split())
    design = " ".join(DESIGN_GUIDE.read_text(encoding="utf-8").split())
    plugin_namespace: dict[str, object] = {}
    exec(
        compile(
            mutation_witness._PLUGIN_SOURCE,
            "assay_mutation_witness_plugin.py",
            "exec",
        ),
        plugin_namespace,
    )
    hooks = plugin_namespace["_LIVENESS_PLUGIN_HOOKS"]

    assert len(hooks) == 6
    for text in (consumers, design):
        assert "six pinned hooks" in text
        for hook in hooks:
            assert f"`{hook}`" in text
    assert "`pytest_runtest_logfinish`" in consumers
    assert "`pytest_runtest_logfinish`" in design
