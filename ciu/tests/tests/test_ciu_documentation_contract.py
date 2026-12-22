"""Documentation-contract test (P04, O3): the three user-facing documents
(README.md, docs/DESIGN-GUIDE.md, docs/CONSUMERS.md) stay in sync with the
shipped loader and the closed public vocabulary.

- Every TOML example in all three parses with the SHIPPED loader
  (config_model.parse_toml_string — tomllib), so a stale/undocumented config
  example cannot slip through.
- Every closed public value a consumer must type appears in at least one of
  the three, so a capability cannot ship undocumented.
- Every cross-document markdown anchor resolves, so a reference cannot dangle.
"""
from __future__ import annotations

import re
import runpy
import sys
import tomllib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import config_model, worktree, workspace_env  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]

DOCS = [
    REPO_ROOT / "README.md",
    REPO_ROOT / "docs" / "DESIGN-GUIDE.md",
    REPO_ROOT / "docs" / "CONSUMERS.md",
]

TOML_FENCE_RE = re.compile(r"```toml\n(.*?)```", re.DOTALL)
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Every closed public value a consumer must type (D-009 / S16.4 / S16.5 /
# S16.7).
CLOSED_PUBLIC_VALUES = {
    # capability identifiers
    "worktree.identity.v1",
    "worktree.branches.v1",
    "worktree.inspect.v1",
    "worktree.lifecycle-json.v1",
    "worktree.up.v1",
    "worktree.exec-local.v1",
    "worktree.exec-target.v1",
    # structured-document operations
    "inspect",
    "list",
    "remove",
    "create",
    "ensure",
    "adopt",
    # exec-target config vocabulary (S16.7)
    "exec_targets",
    "up",
    "shared_image_tags",
    "--allow-shared-tag",
    "DRY_RUN_SAFE",
    # CIU-248: the offline declaration a root commits, and the explicit
    # host-lane flag a consumer types.
    "offline = true",
    "--online",
    "requires_worktree_mount",
    "stack",
    "service",
    "workdir",
    # CIU-226: the defaults-side hook lockdown a consumer types in
    # `[<root>.required_hooks]`.
    "required_hooks",
    # provenance closed vocabularies (S17.3/S17.5, CIU-39)
    "vendor-pinned",
    "vendor_images",
    "match",
    "mismatch",
    "unlabelled",
    # branch-hygiene categories + document statuses (S16.8, CIU-25)
    "prunable",
    "merged-dirty",
    "mainline",
    "unmerged",
    "current",
    "branches-prune",
    "survey",
    "partial",
    # cross-profile producer declaration (S13.6, CIU-42)
    "produced_by",
    # lifecycle states
    "allocating",
    "ready",
    "recovery-required",
    # terminal removal status
    "removed",
    # named operational modes (CIU-249)
    "modes",
    "default_mode",
    "compose_templates",
    "repeat",
    "refuse",
    "--mode",
    # recovery statuses
    "checkout-incomplete",
    "env-generation-failed",
    "runtime-collision",
    "runtime-verification-failed",
}


def _slugify(heading: str) -> str:
    """GitHub-style anchor slug for one markdown heading line."""
    text = re.sub(r"^#+\s*", "", heading.strip()).lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return text.replace(" ", "-")


def _headings(path: Path) -> set[str]:
    return {
        _slugify(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.lstrip().startswith("#")
    }


def _toml_blocks(path: Path) -> list[str]:
    return TOML_FENCE_RE.findall(path.read_text(encoding="utf-8"))


def _flat(text: str) -> str:
    """The text with every run of whitespace collapsed to one space.

    The documents are hard-wrapped (a comment or a SPEC paragraph breaks a
    sentence over several lines), so a statement has to be compared as prose,
    not as a line: a wrap must not be able to hide a sentence.
    """
    return " ".join(text.split())


def _duration_seconds(value: str) -> int:
    """Convert an integer duration to seconds without truncating its unit."""
    suffix = value[-1]
    amount = int(value[:-1])
    return {"s": amount, "m": amount * 60, "h": amount * 3600}[suffix]


def _duration_minutes(value: str) -> int:
    """Convert only whole-minute durations; reject seconds that would be lost."""
    seconds = _duration_seconds(value)
    if seconds % 60:
        raise ValueError("duration has a sub-minute remainder")
    return seconds // 60


def test_every_toml_example_parses_with_the_shipped_loader():
    for doc in DOCS:
        for block in _toml_blocks(doc):
            parsed = config_model.parse_toml_string(block, str(doc))
            ciu_table = parsed.get("ciu", {})
            instance = ciu_table.get("instance", {}) if isinstance(ciu_table, dict) else {}
            if not isinstance(instance, dict):
                continue
            for table_name in ("generated", "machine"):
                table = instance.get(table_name)
                if table is not None:
                    assert isinstance(table, dict)
                    assert table.get("schema_version") == (
                        workspace_env.GENERATED_FACTS_SCHEMA_VERSION
                    )


def test_governance_resource_examples_parse_and_document_explicit_policy():
    consumers = REPO_ROOT / "docs" / "CONSUMERS.md"
    config = REPO_ROOT / "docs" / "CONFIG.md"
    governance_examples = [
        block
        for doc in (consumers, config)
        for block in _toml_blocks(doc)
        if "[app.governance]" in block
    ]
    assert len(governance_examples) >= 2
    for block in governance_examples:
        parsed = config_model.parse_toml_string(block, "governance documentation")
        governance = parsed["app"]["governance"]
        assert "mem_limit" in governance
        assert "read_iops" in governance
        assert "write_iops" in governance

    for doc in (REPO_ROOT / "README.md", consumers, config):
        content = doc.read_text(encoding="utf-8")
        assert "mem_limit" in content
        assert "mem_reservation" in content
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "does not add per-container RAM, swap, reservation, CPU, IOPS," in readme
    assert "or bandwidth caps by default" in readme
    design = (REPO_ROOT / "docs" / "DESIGN-GUIDE.md").read_text(encoding="utf-8")
    assert "must not silently impose" in design
    assert "read IOPS is unset by default" in design
    consumer_text = consumers.read_text(encoding="utf-8")
    assert "Memory and CPU controls are unset by default" in consumer_text
    assert "read_iops = 0" in consumer_text
    assert 'mem_limit = "1g"' in consumer_text
    assert 'mem_swap_limit = "17g"' in consumer_text
    assert 'write_iops = 400' in consumer_text
    assert "If the measured read IOPS formula produces zero" in consumer_text


WAVE_KEY_DOCS = [
    d
    for d in sorted((Path(__file__).resolve().parents[2] / "docs").glob("*.md"))
    if any(
        "produced_by" in b or "vendor_images" in b
        for b in TOML_FENCE_RE.findall(d.read_text(encoding="utf-8"))
    )
]


@pytest.mark.parametrize("doc", WAVE_KEY_DOCS)
def test_wave_config_examples_parse_wherever_they_appear(doc):
    if not _toml_blocks(doc):
        pytest.skip("no wave-key toml fences in this document")
    """A-270 corollary added by the CIU-42/39 review: a config example that a
    consumer must TYPE parses with the shipped loader WHEREVER it appears —
    including SPEC/CONFIG, whose other toml fences may legitimately be
    template placeholders."""
    for block in _toml_blocks(doc):
        if "produced_by" in block or "vendor_images" in block:
            config_model.parse_toml_string(block, str(doc))


def test_every_closed_public_value_appears_in_the_documents():
    corpus = "\n".join(doc.read_text(encoding="utf-8") for doc in DOCS)
    missing = sorted(v for v in CLOSED_PUBLIC_VALUES if v not in corpus)
    assert missing == []


def test_the_documented_required_hooks_example_passes_the_shipped_validator():
    """A-270 corollary (CIU-226): the paste-able ``required_hooks`` example must
    not only parse — it must pass the SHIPPED shape validator, so the documents
    cannot describe a declaration ciu refuses."""
    consumers = REPO_ROOT / "docs" / "CONSUMERS.md"
    examples = [b for b in _toml_blocks(consumers) if "required_hooks" in b]
    assert examples, "CONSUMERS.md must carry a paste-able required_hooks example"
    for block in examples:
        parsed = config_model.parse_toml_string(block, "CONSUMERS.md CIU-226")
        roots = [value for key, value in parsed.items() if key != "state"]
        assert roots, "the example must declare a stack root table"
        for root_table in roots:
            config_model.validate_required_hooks(root_table)


def test_the_documented_mode_example_is_a_valid_declaration():
    """A-270 corollary (CIU-249): the paste-able mode example must not only
    parse — it must pass the SHIPPED mode validator, so the documents cannot
    describe a declaration ciu refuses."""
    consumers = REPO_ROOT / "docs" / "CONSUMERS.md"
    examples = [b for b in _toml_blocks(consumers) if "deploy.modes" in b]
    assert examples, "CONSUMERS.md must carry a paste-able [deploy.modes] example"
    for block in examples:
        parsed = config_model.parse_toml_string(block, "CONSUMERS.md CIU-249")
        config_model.validate_declared_features(parsed, {})
        assert config_model.resolve_mode(parsed) is not None


def test_ciu_183_leftover_adoption_is_documented_in_all_three_user_documents():
    """A-270 corollary (CIU-183): `rm` now REFUSES a leftover it used to delete.

    That is a user-facing behaviour change, so each document carries the
    statement it owns, pinned as prose: the documents are hard-wrapped, so a
    wrap must not be able to hide a sentence.
    """
    readme, design, consumers = (
        doc.read_text(encoding="utf-8") for doc in DOCS
    )
    assert (
        "A deregistered leftover is adopted only after an identity-scoped `ciu "
        "clean` proves its dead instance's Docker resources are removable"
        in _flat(readme)
    )
    assert (
        'is the one shape where "the first `rm` already cleaned it" used to '
        "stand in for proof"
        in _flat(design)
    )
    assert (
        "would clean by identity first: ciu clean --root-folder /work/repo "
        "--identity abc123 --expected-checkout "
        "/work/repo/.worktrees/pkg-under-test"
        in _flat(consumers)
    )


def test_new_v7_workflows_are_explained_in_all_three_user_documents():
    readme, design, consumers = (
        doc.read_text(encoding="utf-8") for doc in DOCS
    )
    assert "[ciu.worktree].up" in readme and "--up" in readme
    assert "docs/DESIGN-GUIDE.md#why-worktree-startup-is-one-declared-combined-deploy" in readme
    assert "DRY_RUN_SAFE = True" in readme
    assert "ciu resolve" in readme and "ciu exec" in readme
    assert "ciu down --dir <stack>" in readme
    assert "stop-one-stack-without-stopping-its-neighbors" in readme

    assert "DRY_RUN_SAFE = True" in design
    assert "resolved.identities" in design
    assert "ciu clean --identity <old-id>" in design
    assert "resumes only if HEAD still matches" in design
    assert "ciu down --dir" in design
    assert "com.docker.compose.project" in design

    assert "[ciu.worktree]" in consumers and 'up = ["core", "db", "test"]' in consumers
    assert "DRY_RUN_SAFE = True" in consumers
    assert "ciu resolve --stack" in consumers
    assert "ciu exec --profile test tools/test-runner:test-runner" in consumers
    assert "ciu down --dir tools/admin-debug" in consumers
    assert "ciu clean --identity OLD_ID" in consumers
    assert "shared_image_tags = true" in consumers
    assert "--allow-shared-tag" in readme and "--allow-shared-tag" in consumers
    assert "project-built image" in readme
    assert "CIU-117" in design and "CIU-104" in design


def test_global_only_roots_and_worktree_clean_preflight_are_documented():
    readme, design, consumers = (
        doc.read_text(encoding="utf-8") for doc in DOCS
    )
    for content in (readme, design, consumers):
        assert "ciu.global.defaults.toml.j2" in content
        assert "ciu.defaults.toml.j2" in content
        assert "global-only root: nothing to clean" in content
        assert "ciu clean --dry-run" in content

    assert (
        "docs/DESIGN-GUIDE.md#global-only-roots-and-stack-cleanup" in readme
    )
    assert "DESIGN-GUIDE.md#global-only-roots-and-stack-cleanup" in consumers


def test_worktree_image_optout_example_matches_the_shipped_loader():
    consumers = (REPO_ROOT / "docs" / "CONSUMERS.md").read_text(encoding="utf-8")
    blocks = [
        block for block in _toml_blocks(REPO_ROOT / "docs" / "CONSUMERS.md")
        if "[ciu.worktree]" in block and "shared_image_tags" in block
    ]
    assert len(blocks) == 1
    parsed = config_model.parse_toml_string(blocks[0], "worktree image opt-out example")
    worktree._validate_worktree_table(parsed["ciu"]["worktree"])
    assert parsed["ciu"]["worktree"]["shared_image_tags"] is True
    assert "why-worktree-images-and-explicit-container-names-have-separate-guards-ciu-117-and-ciu-104" in consumers


def test_worktree_startup_consumer_example_uses_the_shipped_profile_loader():
    consumers = (REPO_ROOT / "docs" / "CONSUMERS.md").read_text(encoding="utf-8")
    blocks = [
        block for block in _toml_blocks(REPO_ROOT / "docs" / "CONSUMERS.md")
        if "[ciu.worktree]" in block and 'up = ["core", "db", "test"]' in block
    ]
    assert len(blocks) == 1
    parsed = config_model.parse_toml_string(blocks[0], "worktree startup consumer example")
    assert worktree.resolve_worktree_up_profiles(parsed) == ("core", "db", "test")
    assert "tools/test-runner" in blocks[0]
    assert "why-worktree-startup-is-one-declared-combined-deploy" in consumers

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/DESIGN-GUIDE.md#why-worktree-startup-is-one-declared-combined-deploy" in readme


def test_every_cross_document_anchor_resolves():
    heading_cache: dict[Path, set[str]] = {}

    def headings_of(path: Path) -> set[str]:
        if path not in heading_cache:
            heading_cache[path] = _headings(path) if path.suffix == ".md" else set()
        return heading_cache[path]

    failures: list[str] = []
    for doc in DOCS:
        for target in LINK_RE.findall(doc.read_text(encoding="utf-8")):
            if target.startswith("http") or target.startswith("#"):
                continue  # external URL or same-document anchor
            path_part, _, anchor = target.partition("#")
            if not path_part:
                continue  # same-document anchor (not cross-document)
            resolved = (doc.parent / path_part).resolve()
            if not resolved.exists():
                failures.append(
                    f"{doc.relative_to(REPO_ROOT)}: {target!r} -> missing target file"
                )
                continue
            if anchor and anchor not in headings_of(resolved):
                failures.append(
                    f"{doc.relative_to(REPO_ROOT)}: {target!r} -> no anchor #{anchor} "
                    f"in {path_part}"
                )
    assert failures == []


def test_workspace_identity_spec_keeps_export_and_authority_distinct():
    spec = (REPO_ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "`ciu.env` is a legacy export, and never an internal source of facts." in spec
    assert "Root selection and generated identity facts are" in spec
    assert "Derived identity has one source." in spec
    assert "a pre-set environment value always wins" not in spec


def test_release_gate_child_env_uses_repo_sources_and_matches_the_assay_lane(
    monkeypatch, tmp_path,
):
    """`run-ciu-tests.py` (the 100% helper for a local or manual full run; CIU-225 moved
    the RELEASE step onto `run-gate ciu-gate`) must put the repo's own sources first,
    resolved from the script (not the cwd), as assay.toml does — so an image whose
    installed cmru predates installer extensions cannot shadow them."""
    monkeypatch.chdir(tmp_path)
    helper = runpy.run_path(str(REPO_ROOT / "run-ciu-tests.py"))
    env = helper["child_env"]({"PYTHONPATH": "/ambient", "KEEP": "1"})
    parts = env["PYTHONPATH"].split(":")
    repo = REPO_ROOT.parent
    assert parts == [
        str(REPO_ROOT / "src"),
        str(repo / "cmru" / "src"),
        str(repo / "libraries" / "worktree" / "src"),
        "/ambient",
    ]
    # AC-25: the library checkout is on NO path; the image installs the released wheel.
    assert not any("cli-extended" in part for part in parts)
    assert env["KEEP"] == "1"
    assert helper["child_env"]({})["PYTHONPATH"].split(":") == parts[:3]
    lane = tomllib.loads((REPO_ROOT / "assay.toml").read_text(encoding="utf-8"))["lanes"]["ciu"]
    assert [
        str((REPO_ROOT / p).resolve()) for p in lane["env"]["PYTHONPATH"].split(":")
    ] == [str(Path(p).resolve()) for p in parts[:3]]


def test_assay_lane_declares_the_complete_rigor_ladder():
    """The 2026-11-11 pilot supports a three-worker R2 ceiling on the 4-core host."""
    lane = tomllib.loads((REPO_ROOT / "assay.toml").read_text(encoding="utf-8"))["lanes"]["ciu"]
    assert lane["rigor"] == ["R0", "R1", "R2", "R3"]
    assert lane["isolation"]["snapshot_selection"] == "repository-minus-unsafe-symlinks"
    assert lane["judge"]["coverage"]["artifact"] == "coverage.json"
    mutation = lane["judge"]["mutation"]
    assert mutation["jobs_max"] == 3
    assert "jobs" not in mutation
    assert lane["judge"]["mutation"]["liveness"] is True
    helper = runpy.run_path(str(REPO_ROOT / "run-ciu-tests.py"))
    assert lane["argv"][1:] == helper["pytest_args"]("0")
    assert "--maxfail=1" in lane["argv"]
    assert lane["judge"]["canary"]["mechanism"] == "import-break"
    spec = (REPO_ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "--maxfail=1" in spec and "liveness monitoring" in spec
    assert "active liveness" in readme


def test_ciu_r2_lane_declares_a_derived_per_candidate_bound_and_docs_say_what_ends_it():
    """CIU-235 (review r1 H1): the per-candidate bound is DERIVED, never guessed.

    A fixed wall bound is a guess about how long a suite takes; this lane's own
    suite is ~416 s and a mutant no test kills runs all of it, so the old 5m
    bound cut a survivor into `BUDGET_EXCEEDED` and the lane could not report one.
    `"auto"` derives `max(3 x baseline, baseline + 60 s)` from THIS run's measured
    baseline, so it scales with the host.

    The documentation half is the part that could go stale silently, and review
    r1 M1 shows why: four documents described liveness as the whole stall
    detector and asked a reader to believe growing CPU counts as progress
    (assay's `hung` needs FLAT cpu). SPEC and CHANGES carry the full mechanism;
    README, DESIGN-GUIDE, and CONSUMERS each pin the statements that document
    carries and link the lane-window exception to SPEC S18.2.
    """
    lane_text = (REPO_ROOT / "assay.toml").read_text(encoding="utf-8")
    lane = tomllib.loads(lane_text)["lanes"]["ciu"]
    mutation = lane["judge"]["mutation"]
    assert mutation["budget_per_candidate"] == "auto"
    assert mutation["liveness"] is True
    assert lane["budget"] != "unbounded"
    # The lane file itself must name the formula, its source and the reason, so a
    # reader of the lane does not have to trust this test's summary of it.
    flat_lane = _flat(lane_text)
    assert "max(3 x baseline, baseline + 60 s)" in flat_lane
    assert "`baseline_wall_seconds`" in flat_lane
    assert "`auto_budget_per_candidate_seconds`" in flat_lane
    assert "idle stall only" in flat_lane
    assert "WALL CLOCK" in flat_lane
    assert "P4" in flat_lane
    assert "no more than the derived bound remains" in flat_lane
    assert "unclassified for resume" in flat_lane
    assert "BUDGET_EXCEEDED`/`LANE_TIMEOUT" in flat_lane
    spec = _flat((REPO_ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8"))
    assert 'budget_per_candidate = "auto"' in spec
    assert "max(3 x baseline, baseline + 60 s)" in spec
    assert "ends an IDLE stall only" in spec
    assert "complete, pressure-free resource trace" in spec
    assert "reports `budget_exceeded`" in spec
    assert "wall clock" in spec
    assert "design P4" in spec
    assert "no more than the derived bound remains" in spec
    assert "unclassified for resume" in spec
    assert "BUDGET_EXCEEDED`/`LANE_TIMEOUT" in spec
    changes = _flat((REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8"))
    assert "max(3 x baseline, baseline + 60 s)" in changes
    assert "IDLE stall only" in changes
    assert "reported `budget_exceeded`" in changes
    assert "wall clock" in changes
    assert "design P4" in changes
    assert "no more than the derived bound remains" in changes
    assert "unclassified" in changes
    assert "SPEC S18.2" in changes

    # Each user-facing document has its own assertion for the statements it
    # actually carries; the lane-window exception links to the normative detail.
    user_facing_contracts = (
        (
            REPO_ROOT / "README.md",
            (
                "Liveness ends an idle stall only",
                "ends a candidate that keeps working",
                "no more than the derived bound remains in the lane",
                "BUDGET_EXCEEDED`/`LANE_TIMEOUT",
                "unclassified",
                "SPEC S18.2",
            ),
        ),
        (
            REPO_ROOT / "docs" / "DESIGN-GUIDE.md",
            (
                "Liveness ends an idle stall only",
                "complete pressure-free resource trace",
                "candidate bound in `assay.toml`",
                "ends a candidate that keeps working",
                "no more than the derived bound remains in the lane",
                "BUDGET_EXCEEDED`/`LANE_TIMEOUT",
                "unclassified",
                "SPEC S18.2",
            ),
        ),
        (
            REPO_ROOT / "docs" / "CONSUMERS.md",
            (
                "liveness monitor ends an IDLE stall only",
                "ends a candidate that keeps working",
                "reported `budget_exceeded`",
                "no more than the derived bound remains in the lane",
                "BUDGET_EXCEEDED`/`LANE_TIMEOUT",
                "unclassified",
                "SPEC S18.2",
            ),
        ),
    )
    for doc, statements in user_facing_contracts:
        flat_doc = _flat(doc.read_text(encoding="utf-8"))
        missing = [statement for statement in statements if statement not in flat_doc]
        assert not missing, (
            f"{doc.relative_to(REPO_ROOT)} missing CIU-235 statements: {missing}"
        )

    backlog = _flat(
        (REPO_ROOT / "KNOWN_ISSUES_TODO_BACKLOG.md").read_text(encoding="utf-8")
    )
    assert "THIS invocation derived" in backlog
    assert "last-candidate lane window (M2)" in backlog
    assert "resumed campaigns' per-run bound (L2)" in backlog


def test_the_lane_loads_through_assays_own_loader_when_it_is_importable():
    """A bare `tomllib` read proves the TOML parses, not that assay accepts it.

    `budget_per_candidate = "auto"` is one of two closed non-duration spellings
    resolved BEFORE `parse_duration`; only the shipped loader proves the lane is
    admissible (`_refuse_unbounded_without_unit_bounds` and the `"none"` arm
    both live there). Guarded, because ciu's runtime dependency set does not
    contain assay — run-gate installs it for the judged lane.
    """
    load_lane_file = pytest.importorskip("assay.config").load_lane_file
    lanes = load_lane_file(REPO_ROOT / "assay.toml")
    mutation = lanes.lane("ciu").judge.mutation
    assert mutation.budget_per_candidate == "auto"
    assert mutation.liveness == "true"
    assert lanes.lane("ciu").budget != "unbounded"


def test_ciu_gate_canary_bound_covers_a_loaded_host_and_fits_its_enclosing_budgets():
    """CIU-235 review r1: 20m expired during the R3 attempt's control run.

    Run `rgw-ciu-gate-20261125T222402-v1001` ended BUDGET_EXCEEDED/LANE_TIMEOUT
    with the attempt recorded `not_attempted`/`budget_exhausted`, because the
    coverage baseline ALONE took 1108 s on that loaded host (~416 s on an
    unloaded one); its timer expired 20 minutes later during the control run,
    after the attempt had started. One canary attempt is control + transformed
    whole-suite runs, so the per-attempt bound must cover two measured baselines;
    it must also fit assay's lane budget and run-gate's outer budget.
    """
    assay_lanes = tomllib.loads(
        (REPO_ROOT / "assay.toml").read_text(encoding="utf-8")
    )["lanes"]
    canary = assay_lanes["ciu-gate"]["judge"]["canary"]
    measured_baseline_seconds = 1108
    canary_budget_seconds = _duration_seconds(canary["budget_per_attempt"])
    assert canary_budget_seconds >= 2 * measured_baseline_seconds
    # The measured reason must stay beside the key it explains.
    lane_text = _flat((REPO_ROOT / "assay.toml").read_text(encoding="utf-8"))
    assert "rgw-ciu-gate-20261125T222402-v1001" in lane_text
    assert "1108 s" in lane_text
    assert "BUDGET_EXCEEDED" in lane_text
    outer = tomllib.loads(
        (REPO_ROOT / "run-gate.toml").read_text(encoding="utf-8")
    )["lanes"]
    # run-gate's `lanes --check` margin is the source of truth for the outer
    # budget; seconds preserve the baseline and any future remainder.
    run_gate = runpy.run_path(
        str(REPO_ROOT.parent / "run-gate-project" / "run_gate.py")
    )
    margin_seconds = run_gate["LANES_CHECK_BUDGET_MARGIN_SECONDS"]
    assert _duration_seconds(outer["ciu-gate"]["budget"]) >= (
        _duration_seconds(assay_lanes["ciu-gate"]["budget"]) + margin_seconds
    )
    assert canary_budget_seconds <= _duration_seconds(
        assay_lanes["ciu-gate"]["budget"]
    )
    # The R2 lane's canary runs the same suite, so check it against the same
    # two-baseline minimum.
    ciu_canary_budget_seconds = _duration_seconds(
        assay_lanes["ciu"]["judge"]["canary"]["budget_per_attempt"]
    )
    assert ciu_canary_budget_seconds >= 2 * measured_baseline_seconds
    with pytest.raises(ValueError, match="sub-minute remainder"):
        _duration_minutes("1108s")
    spec = _flat((REPO_ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8"))
    assert "import-break canary" in spec


def test_ciu_r2_worker_budget_matches_the_three_worker_pilot():
    """Run-Gate must request workers within the measured CPU and memory envelope."""
    lanes = tomllib.loads((REPO_ROOT / "run-gate.toml").read_text(encoding="utf-8"))["lanes"]
    lane = lanes["ciu"]
    assert lane["jobs"] == "auto"
    assert lane["resources"]["cpus"] == "3"
    assert lane["resources"]["memory"] == "3g"
    assert lane["resources"]["candidate_ram"] == "400m"


def test_run_gate_ciu_lane_declares_cgroup_observer_for_r2():
    """CIU-190: R2 candidate resource counters need an observer separate from liveness.

    The release gate `ciu-gate` runs no mutation and must not declare one.
    """
    lanes = tomllib.loads((REPO_ROOT / "run-gate.toml").read_text(encoding="utf-8"))["lanes"]
    assert lanes["ciu"]["resource_observer"] == "cgprofile"
    assert lanes["ciu"]["resources"]["pids"] == 8192
    assert "resource_observer" not in lanes["ciu-gate"]
    assay = tomllib.loads((REPO_ROOT / "assay.toml").read_text(encoding="utf-8"))["lanes"]
    assert assay["ciu"]["judge"]["mutation"]["liveness"] is True
    assert "R2" not in assay["ciu-gate"]["rigor"]
