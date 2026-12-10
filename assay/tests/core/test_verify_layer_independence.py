"""P21 phase-2 review: the raw verifier is a SECOND independent witness, and
every payload-free R2 terminal a producer can reach is verify-clean.

Two defects this module exists to keep closed, both found by feeding real
producer output back through ``assay verify`` rather than by reading the diff:

1. **A producer terminal its own verifier rejected.** ``run_lane`` renders a
   payload-free R2 claim from a caught ``AssayError`` for seven distinct
   reasons while R0 PASSed. ``_check_r2_rederivation`` compared every one of
   them against that passing baseline (``judge_mutation``'s ``mutation is
   None`` branch propagates the baseline verbatim), so ``assay run`` emitted
   artifacts ``assay verify`` refused. The reachable-today instance is P21's
   own ``ERROR``/``MUTATION_DISCOVERY_FAILED`` (work item 4 / A-171).

2. **A cross-object rule with only one witness.** The raw sweep binding
   ``claim.mutation``'s operators to ``judgment.r2.operators`` visited
   ``survived``/``crashed``/``budget_exceeded`` but not ``killed`` — the one
   bucket P21 work item 3 exists to bring under that binding (A-180). The
   model caught it through reconstruction, so ``verify_document`` still said
   no; the INDEPENDENCE A-182 assigns separately to model and raw verifier
   did not.

Defect 2 is why several tests here call ``verify._check_judgment_matches_
claims`` DIRECTLY. ``verify_document`` appends reconstruction failures to the
same list as raw failures, so a passing ``verify_document`` assertion cannot
distinguish "the raw layer caught it" from "only the model did" — which is
exactly how the omission survived a green suite and 28 green locked cases.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
from pathlib import Path

import pytest
from conftest import (
    TESTS_ROOT,
    GitRepo,
    process_tree_evidence_dict,
    write_coverage_json,
    zero_resource_limit_evidence_dict,
)

from assay import verify
from assay.candidate_identity import candidate_id_from_fields
from assay.cli import main
from assay.errors import REASON_CODES, Outcome, ReasonCode
from assay.resource_limits import ResourceLimitObservationError
from assay.verdict import VERDICT_SCHEMA_VERSION

#: (P33/V5-3) FIVE buckets since v5. `equivalent` joins the raw operator
#: sweep for the same reason `killed` did in P21: a bucket the sweep does not
#: visit is a bucket in which an undeclared operator is structurally
#: unobservable.
_BUCKETS = ("killed", "survived", "crashed", "budget_exceeded", "equivalent")


def _mutant(
    operator: str = "python:compare-swap",
    start: int = 25,
    *,
    bucket: str = "killed",
) -> dict:
    item = {
        "path": "src/m.py",
        "lineno": 2,
        "start_byte": start,
        "end_byte": start + 1,
        "replacement_sha256": (
            "b60080dc8b8982d2a2bff6f8f3715c1939614dc553cd223ef21832b88c815866"
        ),
        "operator": operator,
        "description": "Lt->LtE",
    }
    source_sha256 = hashlib.sha256(f"source:{start}".encode()).hexdigest()
    mutated_file_sha256 = hashlib.sha256(f"mutated:{start}".encode()).hexdigest()
    item.update(
        {
            "candidate_id": candidate_id_from_fields(
                path=item["path"],
                source_sha256=source_sha256,
                start_byte=item["start_byte"],
                end_byte=item["end_byte"],
                mutated_file_sha256=mutated_file_sha256,
                operator=operator,
            ),
            "source_sha256": source_sha256,
            "mutated_file_sha256": mutated_file_sha256,
            "execution": {"mode": "full"},
            "resource_limit_evidence": zero_resource_limit_evidence_dict(),
            "process_tree_evidence": process_tree_evidence_dict(
                leader_status=(
                    "timeout-killed"
                    if bucket == "hung"
                    else "not-started"
                    if bucket == "budget_exceeded"
                    else "exited"
                )
            ),
            # B205/schema v18: only a killed entry names its failing test.
            **({"first_failing_test": None} if bucket == "killed" else {}),
        }
    )
    return item


def _r2_document(*, bucket: str, operator: str) -> dict:
    """A complete v4 artifact whose R2 payload records ONE outcome in
    *bucket*, produced by *operator*, against a policy declaring only
    ``compare-swap``."""
    payload = {"candidate_count": 1, "total": 1, **{name: [] for name in _BUCKETS}}
    payload[bucket] = [_mutant(operator, bucket=bucket)]
    payload["candidate_ids"] = [payload[bucket][0]["candidate_id"]]
    status, reason = {
        "killed": ("PASS", None),
        "survived": ("FAIL", "MUTANTS_SURVIVED"),
        "crashed": ("ERROR", "EXEC_FAILED"),
        "budget_exceeded": ("BUDGET_EXCEEDED", "LANE_TIMEOUT"),
        # P33/A-223d: killed + survived == 0 with a non-empty `equivalent`.
        "equivalent": ("INCONCLUSIVE", "ALL_MUTANTS_EQUIVALENT"),
    }[bucket]
    claim = {
        "rigor": "R2",
        "source": "computed",
        "status": status,
        "verified_by_assay": True,
        "mutation": payload,
    }
    if reason is not None:
        claim["reason_code"] = reason
    outcome = Outcome(status)
    document = {
        "schema_version": VERDICT_SCHEMA_VERSION,
        "assay_version": "0.1.0",
        "lane": "package",
        "commit": "4" * 40,
        "outcome": status,
        "exit_code": outcome.exit_code,
        "started": "2026-08-09T11:00:00+00:00",
        "ended": "2026-08-09T11:00:01+00:00",
        "declared_rigor": ["R0", "R2"],
        "declared_evidence": [],
        "argv_declared": ["pytest", "-q"],
        "argv_appended": [],
        "argv_effective": ["pytest", "-q"],
        "argv_modified": False,
        "env_declared": {},
        "env_effective": {},
        "env_passthrough": [],
        "env_effective_passthrough_sha256": {},
        "scope": "S1",
        "enforcement": "gate",
        "snapshot_policy": {"selection": "repository"},
        "judgment": {
            # P33/V5-1: an R0,R2 lane records what it judged. This is the
            # exact shape v4 could not express -- no language, no source
            # roots, no comparison commit -- while R2 scopes mutation to
            # changed lines against precisely that commit.
            "resolved": {
                "language": "python",
                "source_roots": ["pkg"],
                "base": "a" * 40,
            },
            "r2": {
                # B046/schema v9: required, and `native` is what every
                # hand-built policy in this module has always described.
                "producer": "native",
                "cold_witness_kills": False,
                "r2_command": None,
                "equivalence_ledger": None,
                "jobs": 1,
                "attribution": "serial",
                # B203/B206/B207 (schema v18): the telemetry summaries.
                "worker_counts": {"1": 1},
                "profile": {
                    "status_counts": {"MEASURED": 0, "PARTIAL": 0, "NO_MEASUREMENT": 1},
                    "reason_counts": {"OBSERVER_UNAVAILABLE": 1},
                    "observer": {
                        "name": "cgprofile", "version": None, "contracts": [3], "modes": [],
                    },
                },
                "schedule": {
                    "policy": "canonical", "thresholds": None,
                    "memory_budget_bytes": None, "jobs": 1,
                    "prediction_sources": {}, "error": None,
                },
                "max_mutants": 50,
                "operators": ["python:compare-swap"],
                "kill_attribution": "unattributed",
                # B035/A-329: required at v8, and `changed_lines` here is the
                # honest value -- `resolved.base` above says this document
                # judged a diff.
                "mode": "changed_lines",
                # P33/V5-3: the `equivalent` bucket is paired
                # both-present-or-both-absent with this declaration (A-209's
                # pattern), because equivalence is established by comparing
                # this artifact's bytes and nothing else may be inferred
                # from. Declared only for the bucket that uses it, so the
                # other four rows still exercise the absent half.
                **(
                    {"equivalence_artifact": ".assay/schema-dump.sql"}
                    if bucket == "equivalent"
                    else {}
                ),
            },
        },
        "claims": [
            {"rigor": "R0", "source": "computed", "status": "PASS", "verified_by_assay": True},
            claim,
        ],
        "evidence": [],
    }
    if reason is not None:
        document["reason_code"] = reason
    return document


def _raw_failures(document: dict) -> list[str]:
    """ONLY the raw, pre-reconstruction cross-field layer.

    Deliberately not `verify_document`: that merges these with the model's
    own reconstruction failures, and the whole point of the rule under test
    is that this layer speaks independently.
    """
    failures: list[str] = []
    verify._check_judgment_matches_claims(document, failures)
    return failures


# ---------------------------------------------------------------------------
# Defect 2 — the raw operator-policy sweep covers every bucket
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bucket", _BUCKETS)
def test_the_raw_layer_alone_rejects_an_operator_outside_the_declared_policy(bucket):
    # `boolop-swap` is a real member of the closed catalogue, so neither the
    # schema enum nor `MutantOutcome`'s own closure objects: the ONLY thing
    # wrong with this artifact is that the recorded policy never selected it.
    # That makes it exactly the cross-object rule the raw layer must own.
    document = _r2_document(bucket=bucket, operator="python:boolop-swap")
    failures = _raw_failures(document)
    assert failures, (
        f"the raw layer accepted an undeclared operator in {bucket!r}; before "
        f"this repair `killed` was omitted from the sweep and only the model "
        f"objected"
    )
    assert any("python:boolop-swap" in item and "never declared" in item for item in failures)


@pytest.mark.parametrize("bucket", _BUCKETS)
def test_the_raw_layer_accepts_the_same_bucket_when_the_policy_declares_it(bucket):
    # The negative's control: identical artifact, operator inside the policy.
    # Without this, a raw check that rejected everything would pass above.
    document = _r2_document(bucket=bucket, operator="python:compare-swap")
    assert _raw_failures(document) == []


def test_verify_document_also_rejects_the_undeclared_killed_operator_end_to_end():
    document = _r2_document(bucket="killed", operator="python:boolop-swap")
    failures = verify.verify_document(document)
    assert failures
    # Both witnesses must speak, not just reconstruction. The raw message is
    # worded differently from the model's on purpose (P16's own finding), so
    # their presence is separately observable.
    assert any("never declared" in item for item in failures)
    assert any(item.startswith("schema: ") and "outside judgment.r2" in item for item in failures)


# ---------------------------------------------------------------------------
# Defect 1 — payload-free R2 terminals a producer actually reaches
# ---------------------------------------------------------------------------

#: Every reason `run_lane` can render as a payload-free R2 claim for R2's OWN
#: cause, independently of the baseline, with where it comes from.
INDEPENDENT_TERMINALS: dict[str, str] = {
    "MUTATION_DISCOVERY_FAILED": "run_mutation's discovery boundary (A-171)",
    "DIRTY_TREE": "post-command refusal and R2's own measurability guard",
    "HEAD_CHANGED": "post-command clean HEAD move (A-178)",
    "BASE_IS_HEAD": "R2's own measurability guard",
    "GIT_FAILED": "the diff R2 resolves targets from",
    "UNREADABLE_ARTIFACT": "the bounded source read during target resolution",
    "EXEC_FAILED": "B145 cgroup counter refusal or resource-limit event",
    # (B525) A lane that opts into `strict_test_selection` refuses
    # `ERROR`/`BAD_LANE_CONFIG` AFTER its R0 command passed, so this is the
    # one BAD_LANE_CONFIG producer whose R2 claim is not a whole-lane refusal
    # rendered identically on every level.
    "BAD_LANE_CONFIG": "B525 strict_test_selection refusal beside a PASSing baseline",
    "LANE_TIMEOUT": "B649 the lane deadline ending in an R2 step beside a PASSing baseline",
}


def _payload_free_r2(status: str, reason: str, *, r0_status: str = "PASS") -> dict:
    document = _r2_document(bucket="survived", operator="python:compare-swap")
    document["outcome"] = status
    document["reason_code"] = reason
    document["exit_code"] = Outcome(status).exit_code
    del document["judgment"]
    document["claims"] = [
        {
            "rigor": "R0",
            "source": "computed",
            "status": r0_status,
            "verified_by_assay": True,
            **({} if r0_status == "PASS" else {"reason_code": "COMMAND_FAILED"}),
        },
        {
            "rigor": "R2",
            "source": "computed",
            "status": status,
            "reason_code": reason,
            "verified_by_assay": True,
        },
    ]
    return document


@pytest.mark.parametrize("reason", sorted(INDEPENDENT_TERMINALS))
def test_a_payload_free_terminal_reached_for_r2s_own_reason_is_verify_clean(reason):
    # The baseline PASSed and R2 still refused, for its own cause. Comparing
    # such a claim against the baseline is what made `assay run` emit
    # artifacts `assay verify` rejected.
    owner = next(o for o, codes in REASON_CODES.items() if ReasonCode(reason) in codes)
    document = _payload_free_r2(owner.value, reason)
    assert verify.verify_document(document) == [], INDEPENDENT_TERMINALS[reason]


@pytest.mark.parametrize("reason", sorted(INDEPENDENT_TERMINALS))
def test_a_payload_free_terminal_paired_with_a_foreign_outcome_is_rejected(reason):
    # The repair re-derives the STATUS from the closed vocabulary rather than
    # trusting the document, so it is not a blanket accept: every outcome the
    # vocabulary does not bind to this reason stays refused.
    owner = next(o for o, codes in REASON_CODES.items() if ReasonCode(reason) in codes)
    for other in Outcome:
        if other is owner or other is Outcome.PASS:
            continue  # PASS is separately unconstructible for a bare R2 claim.
        document = _payload_free_r2(other.value, reason)
        failures = verify.verify_document(document)
        assert failures, f"{other.value}/{reason} was accepted"


def test_baseline_propagation_still_decides_reasons_outside_that_set():
    # `COMMAND_FAILED` is NOT an independent terminal: a payload-free R2 claim
    # carrying it can only have come from a baseline that did not pass, so the
    # original comparison is the correct one and must survive the repair.
    good = _payload_free_r2("FAIL", "COMMAND_FAILED", r0_status="FAIL")
    good["claims"][1]["reason_code"] = "COMMAND_FAILED"
    assert verify.verify_document(good) == []

    # ... and the mismatch it exists to catch is still caught: R0 says the
    # command failed, R2 claims a different propagated pair.
    forged = copy.deepcopy(good)
    forged["claims"][1]["status"] = "ERROR"
    forged["claims"][1]["reason_code"] = "COMMAND_FAILED"
    assert any("disagrees" in item for item in verify.verify_document(forged))

    # B145's counter refusal can be emitted only after a passing baseline;
    # when R0 itself has the same failure, the producer propagates that pair.
    propagated = _payload_free_r2("ERROR", "EXEC_FAILED", r0_status="ERROR")
    propagated["claims"][0]["reason_code"] = "EXEC_FAILED"
    assert verify.verify_document(propagated) == []


# ---------------------------------------------------------------------------
# A-245 (closing A-241) — "independent of the baseline's REASON" was being
# read as "independent of whether the baseline ran"
# ---------------------------------------------------------------------------
#
# The repair above re-derives only the OUTCOME from the closed vocabulary, so
# every one of the seven reasons was accepted beside every baseline. Four of
# them are producible ONLY after the command PASSED — `runner.py` puts target
# resolution and mutation discovery inside `if r2_declared and result.outcome
# is Outcome.PASS`, and the not-PASS arm propagates the baseline's own pair
# verbatim instead (A-116). The other three have a real producer path beside a
# FAILING baseline, so tightening all seven would reject truthful artifacts;
# both directions are witnessed below.

#: The verbatim-propagation message this repair adds, matched on the half that
#: cannot collide with the pre-existing "disagrees with the re-derived
#: judgment" wording.
_POST_BASELINE_MESSAGE = "names a refusal reachable only after a PASSING baseline"

_POST_BASELINE_ONLY = (
    "MUTATION_DISCOVERY_FAILED",
    "BASE_IS_HEAD",
    "UNREADABLE_ARTIFACT",
    "EXEC_FAILED",
    # (B646) The one-file ingested report the lane's own command wrote is read
    # only inside the `result.outcome is Outcome.PASS` arm, so the terminal
    # can only be produced after a passing baseline.
    "FORMAT_MISMATCH",
    # (B525) `strict_test_selection` refuses inside the same PASS arm, so an
    # R2-only refusal is reachable ONLY after a passing baseline. The
    # equal-pair escape below keeps a whole-lane refusal (which renders the
    # identical pair on R0 too) accepted.
    "BAD_LANE_CONFIG",
    # (B649) An R2-only timeout claim is accepted after a PASSING baseline
    # only. Beside a failed baseline only the identical pair is accepted; the
    # cleanup replacement shape stays refused (B652).
    "LANE_TIMEOUT",
)
_BASELINE_INDEPENDENT = ("GIT_FAILED", "DIRTY_TREE", "HEAD_CHANGED")


@pytest.mark.parametrize("reason", _POST_BASELINE_ONLY)
def test_a_post_baseline_only_terminal_beside_a_failing_baseline_is_rejected(reason):
    owner = next(o for o, codes in REASON_CODES.items() if ReasonCode(reason) in codes)
    document = _payload_free_r2(owner.value, reason, r0_status="FAIL")
    failures = verify.verify_document(document)
    assert any(_POST_BASELINE_MESSAGE in item for item in failures), failures
    assert any("FAIL, COMMAND_FAILED" in item for item in failures), (
        "the message must name the baseline it was checked against"
    )


@pytest.mark.parametrize("reason", _POST_BASELINE_ONLY)
def test_the_same_terminal_beside_a_passing_baseline_stays_accepted(reason):
    # The differential half: the identical claim is clean when the baseline
    # really did pass, so the check above cannot be passing by rejecting the
    # reason code outright.
    owner = next(o for o, codes in REASON_CODES.items() if ReasonCode(reason) in codes)
    document = _payload_free_r2(owner.value, reason, r0_status="PASS")
    assert verify.verify_document(document) == []


def test_a_whole_lane_timeout_on_every_level_stays_accepted():
    # (B649) Verbatim propagation: the same pair on R0 and R2.
    document = _payload_free_r2(
        "BUDGET_EXCEEDED", "LANE_TIMEOUT", r0_status="BUDGET_EXCEEDED"
    )
    document["claims"][0]["reason_code"] = "LANE_TIMEOUT"
    assert verify.verify_document(document) == []


@pytest.mark.parametrize("reason", _BASELINE_INDEPENDENT)
def test_a_genuinely_baseline_independent_terminal_survives_a_failing_baseline(reason):
    # The over-tightening guard. Each of these three has a producer path that
    # renders it beside a baseline that did NOT pass (A-193/A-194's cleanup
    # replacement; A-195/A-178's post-command refusal), so this repair must
    # NOT reach them. Two of the three are witnessed end to end below.
    owner = next(o for o, codes in REASON_CODES.items() if ReasonCode(reason) in codes)
    document = _payload_free_r2(owner.value, reason, r0_status="FAIL")
    failures = verify.verify_document(document)
    assert not any(_POST_BASELINE_MESSAGE in item for item in failures), failures


def test_a_failing_lane_that_leaves_the_tree_dirty_round_trips_through_verify(
    git_repo: GitRepo, tmp_path: Path
):
    """The producer witness for the over-tightening guard, through the real
    entry point: a command that BOTH fails and leaves an untracked file behind
    yields ``R0 = FAIL/COMMAND_FAILED`` beside ``R2 =
    NO_MEASUREMENT/DIRTY_TREE`` (A-195 keeps the real R0 claim and marks every
    other declared level). Requiring verbatim propagation for ``DIRTY_TREE``
    would refuse this document."""
    repo = git_repo
    repo.write("src/m.py", "x = 1\n")
    repo.write(".gitignore", "verdict.json\n")
    repo.write(
        "assay.toml",
        'schema_version = 2\n'
        "[lanes.package]\n"
        'scope = "S1"\nrigor = ["R0", "R2"]\nenforcement = "gate"\n'
        'argv = ["/bin/sh", "-c", "touch left-behind.py; exit 1"]\n'
        'env = {}\nenv_passthrough = ["PATH"]\n'
        'budget = "1m"\nallow_argv_append = false\n'
        "[lanes.package.isolation]\nsnapshot_selection = \"repository\"\n"
        "[lanes.package.judge]\n"
        'language = "python"\nsource_roots = ["src"]\nbase = "HEAD^"\n'
        "[lanes.package.judge.mutation]\n"
        'jobs = 1\nmax_mutants = 5\noperators = ["python:compare-swap"]\n',
    )
    repo.commit_all("lane")
    repo.write("src/m.py", "def f(x):\n    return x > 0\n")
    repo.commit_all("a mutable change")

    target = repo.path / "verdict.json"
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["run", "package", "--file", str(repo.path / "assay.toml"),
         "--verdict-json", str(target)],
        stdout=out,
        stderr=err,
    )

    assert code != 0
    document = json.loads(target.read_text(encoding="utf-8"))
    pairs = {
        claim["rigor"]: (claim["status"], claim.get("reason_code"))
        for claim in document["claims"]
    }
    assert pairs["R0"] == ("FAIL", "COMMAND_FAILED"), pairs
    assert pairs["R2"] == ("NO_MEASUREMENT", "DIRTY_TREE"), pairs
    assert verify.verify_document(document) == [], (
        "assay run emitted an artifact its own assay verify rejects"
    )


# ---------------------------------------------------------------------------
# The producer-to-verify round trip, through the real installed entry point
# ---------------------------------------------------------------------------


def test_assay_run_emits_a_discovery_failure_artifact_its_own_verify_accepts(
    git_repo: GitRepo, tmp_path: Path
):
    """The end-to-end witness. A real R2 lane whose changed file does not
    parse must produce the discovery terminal AND an artifact `assay verify`
    accepts — the two halves of one product disagreeing about one document is
    what this repair closes."""
    repo = git_repo
    repo.write("src/m.py", "x = 1\n")
    repo.write(".gitignore", "verdict.json\n")
    repo.write(
        "assay.toml",
        'schema_version = 2\n'
        "[lanes.package]\n"
        'scope = "S1"\nrigor = ["R0", "R2"]\nenforcement = "gate"\n'
        'argv = ["/bin/true"]\nenv = {}\nenv_passthrough = ["PATH"]\n'
        'budget = "1m"\nallow_argv_append = false\n'
        "[lanes.package.isolation]\nsnapshot_selection = \"repository\"\n"
        "[lanes.package.judge]\n"
        'language = "python"\nsource_roots = ["src"]\nbase = "HEAD^"\n'
        "[lanes.package.judge.mutation]\n"
        'jobs = 1\nmax_mutants = 5\noperators = ["python:compare-swap"]\n',
    )
    repo.commit_all("lane")
    repo.write("src/m.py", "def broken(\n")
    repo.commit_all("unparseable change")

    target = repo.path / "verdict.json"
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["run", "package", "--file", str(repo.path / "assay.toml"),
         "--verdict-json", str(target)],
        stdout=out,
        stderr=err,
    )

    assert code == Outcome.ERROR.exit_code
    document = json.loads(target.read_text(encoding="utf-8"))
    r2 = next(claim for claim in document["claims"] if claim["rigor"] == "R2")
    assert (r2["status"], r2["reason_code"]) == ("ERROR", "MUTATION_DISCOVERY_FAILED")
    assert "mutation" not in r2, "a failed discovery boundary produced no candidate set"
    assert document["claims"][0]["status"] == "PASS", "R0 really did pass"
    assert verify.verify_document(document) == [], (
        "assay run emitted an artifact its own assay verify rejects"
    )


def test_assay_run_emits_a_b145_counter_refusal_its_own_verify_accepts(
    git_repo: GitRepo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """B145's required counters can be unavailable after R0 passes. The
    resulting payload-free R2 ERROR must round-trip through the independent
    verifier rather than be mistaken for a propagated R0 failure."""
    repo = git_repo
    repo.write("src/m.py", "def f(x):\n    return x > 0\n")
    repo.write(".gitignore", "verdict.json\n")
    repo.write(
        "assay.toml",
        'schema_version = 2\n'
        "[lanes.package]\n"
        'scope = "S1"\nrigor = ["R0", "R2"]\nenforcement = "gate"\n'
        'argv = ["/bin/true"]\nenv = {}\nenv_passthrough = ["PATH"]\n'
        'budget = "1m"\nallow_argv_append = false\n'
        "[lanes.package.isolation]\nsnapshot_selection = \"repository\"\n"
        "[lanes.package.judge]\n"
        'language = "python"\nsource_roots = ["src"]\nbase = "HEAD^"\n'
        "[lanes.package.judge.mutation]\n"
        'jobs = 1\nmax_mutants = 5\noperators = ["python:compare-swap"]\n',
    )
    repo.commit_all("lane")
    repo.write("src/m.py", "def f(x):\n    return x >= 0\n")
    repo.commit_all("measurable source change")

    def counters_unavailable(**_kwargs):
        raise ResourceLimitObservationError("required cgroup counters unavailable")

    monkeypatch.setattr(
        "assay.mutation.read_candidate_resource_counters", counters_unavailable
    )
    target = repo.path / "verdict.json"
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["run", "package", "--file", str(repo.path / "assay.toml"),
         "--verdict-json", str(target)],
        stdout=out,
        stderr=err,
    )

    # The pre-candidate probe is the one place a missing observer reports
    # NO_MEASUREMENT (post-preflight observer loss is ERROR/EXEC_FAILED).
    assert code == Outcome.NO_MEASUREMENT.exit_code
    document = json.loads(target.read_text(encoding="utf-8"))
    r0, r2 = document["claims"]
    assert (r0["status"], r0.get("reason_code")) == ("PASS", None)
    assert (r2["status"], r2.get("reason_code")) == (
        "NO_MEASUREMENT",
        "CGROUP_OBSERVATION_UNAVAILABLE",
    )
    assert "mutation" not in r2, "counter preflight ran before candidate execution"
    assert verify.verify_document(document) == [], (
        "assay run emitted an artifact its own assay verify rejects"
    )


def test_ignored_untracked_exact_file_root_is_refused_before_a_false_zero_of_zero(
    git_repo: GitRepo, tmp_path: Path
):
    """A file root that exists only in the caller's ignored worktree is not
    part of the judged snapshot. Refuse before R0 so its absence cannot erase
    all changed source from R1 and produce a plausible 0/0 PASS."""
    repo = git_repo
    repo.write("src/other.py", "def f():\n    return 1\n")
    repo.write(".gitignore", "src/owned.py\nverdict.json\n")
    write_coverage_json(
        repo.path / "coverage.json",
        {"src/other.py": {"executed_lines": [1, 2], "missing_lines": []}},
    )
    repo.write(
        "assay.toml",
        'schema_version = 2\n'
        "[lanes.package]\n"
        'scope = "S1"\nrigor = ["R0", "R1"]\nenforcement = "gate"\n'
        'argv = ["/bin/echo", "SHOULD_NOT_RUN"]\n'
        'env = {}\nenv_passthrough = ["PATH"]\n'
        'budget = "1m"\nallow_argv_append = false\n'
        "[lanes.package.isolation]\nsnapshot_selection = \"repository\"\n"
        "[lanes.package.judge]\n"
        'language = "python"\nsource_roots = ["src/owned.py"]\n'
        'fail_under = 100.0\nallow_excluded = false\nbase = "HEAD^"\n'
        'coverage = { format = "coverage-py-json", artifact = "coverage.json" }\n',
    )
    repo.commit_all("lane and coverage baseline")
    repo.write("src/other.py", "def f():\n    return 2\n")
    repo.commit_all("change a sibling source file")
    repo.write("src/owned.py", "def owned():\n    return True\n")

    target = repo.path / "verdict.json"
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["run", "package", "--file", str(repo.path / "assay.toml"),
         "--verdict-json", str(target)],
        stdout=out,
        stderr=err,
    )

    assert code == Outcome.ERROR.exit_code
    document = json.loads(target.read_text(encoding="utf-8"))
    pairs = {
        (claim["status"], claim.get("reason_code")) for claim in document["claims"]
    }
    assert pairs == {("ERROR", "BAD_LANE_CONFIG")}, pairs
    assert verify.verify_document(document) == []


# ---------------------------------------------------------------------------
# P33 — the five cross-object invariants, at the RAW layer, ONE CLAUSE EACH
# ---------------------------------------------------------------------------
#
# Work item 3 is explicit that each invariant gets its own controlled break
# "per clause, not per function". These call the raw checks DIRECTLY rather
# than through `verify_document`, for this module's founding reason (A-182):
# `verify_document` merges the raw layer with the model's reconstruction, so
# a passing end-to-end negative cannot distinguish "the raw layer caught it"
# from "reconstruction caught it and the raw branch is dead code". Every test
# below is differential -- the clean document produces NO failure from the
# same function in the same breath -- so none can pass because a check
# rejects everything.


def _sql_r2_document(*, language: str = "sql", **overrides) -> dict:
    """A minimal, complete R0,R2 SQL document. SQL is used deliberately: it is
    the shape v4 could not express at all, so every clause below is exercised
    against the artifact this migration exists to make possible."""
    mutant = {
        "path": "schema/001.sql",
        "lineno": 3,
        "start_byte": 10,
        "end_byte": 20,
        "replacement_sha256": "c" * 64,
        "operator": "sql:drop-check",
        "description": "drop the CHECK constraint",
    }
    source_sha256 = hashlib.sha256(b"sql-source").hexdigest()
    mutated_file_sha256 = hashlib.sha256(b"sql-mutated").hexdigest()
    mutant.update(
        {
            "candidate_id": candidate_id_from_fields(
                path=mutant["path"],
                source_sha256=source_sha256,
                start_byte=mutant["start_byte"],
                end_byte=mutant["end_byte"],
                mutated_file_sha256=mutated_file_sha256,
                operator=mutant["operator"],
            ),
            "source_sha256": source_sha256,
            "mutated_file_sha256": mutated_file_sha256,
            "execution": {"mode": "full"},
            "resource_limit_evidence": zero_resource_limit_evidence_dict(),
            "process_tree_evidence": process_tree_evidence_dict(
                leader_status="exited"
            ),
            # B205/schema v18: a native killed entry states its failing test
            # (null: a SQL lane has no pytest plugin events).
            "first_failing_test": None,
        }
    )
    document = {
        "schema_version": VERDICT_SCHEMA_VERSION,
        "assay_version": "0.1.0",
        "lane": "package",
        "commit": "4" * 40,
        "outcome": "PASS",
        "exit_code": 0,
        "started": "2026-08-09T11:00:00+00:00",
        "ended": "2026-08-09T11:00:01+00:00",
        "declared_rigor": ["R0", "R2"],
        "declared_evidence": [],
        "argv_declared": ["make", "test"],
        "argv_appended": [],
        "argv_effective": ["make", "test"],
        "argv_modified": False,
        "env_declared": {},
        "env_effective": {},
        "env_passthrough": [],
        "env_effective_passthrough_sha256": {},
        "scope": "S1",
        "enforcement": "gate",
        "snapshot_policy": {"selection": "repository"},
        "judgment": {
            "resolved": {
                "language": language,
                "source_roots": ["schema"],
                "base": "a" * 40,
            },
            "r2": {
                # B046/schema v9: required, and `native` is what every
                # hand-built policy in this module has always described.
                "producer": "native",
                "cold_witness_kills": False,
                "r2_command": None,
                "equivalence_ledger": None,
                "jobs": 1,
                "attribution": "serial",
                # B203/B206/B207 (schema v18): the telemetry summaries.
                "worker_counts": {"1": 1},
                "profile": {
                    "status_counts": {"MEASURED": 0, "PARTIAL": 0, "NO_MEASUREMENT": 1},
                    "reason_counts": {"OBSERVER_UNAVAILABLE": 1},
                    "observer": {
                        "name": "cgprofile", "version": None, "contracts": [3], "modes": [],
                    },
                },
                "schedule": {
                    "policy": "canonical", "thresholds": None,
                    "memory_budget_bytes": None, "jobs": 1,
                    "prediction_sources": {}, "error": None,
                },
                "max_mutants": 50,
                "operators": ["sql:drop-check"],
                "kill_attribution": "unattributed",
                "mode": "changed_lines",
            },
        },
        "claims": [
            {"rigor": "R0", "source": "computed", "status": "PASS",
             "verified_by_assay": True},
            {
                "rigor": "R2", "source": "computed", "status": "PASS",
                "verified_by_assay": True,
                "mutation": {
                    "candidate_count": 1, "total": 1, "killed": [mutant],
                    "candidate_ids": [mutant["candidate_id"]],
                    "survived": [], "crashed": [], "budget_exceeded": [],
                    "equivalent": [],
                },
            },
        ],
        "evidence": [],
    }
    document.update(overrides)
    return document


def _raw(fn, document: dict) -> list[str]:
    failures: list[str] = []
    fn(document, failures)
    return failures


def test_raw_layer_clause_operator_prefix_must_equal_the_resolved_language():
    """Invariant 1. The schema closes each language's vocabulary but has no
    `$data`, so it cannot see that these `sql:` operators sit beside a
    `python` resolution."""
    check = verify._check_resolved_language_owns_every_operator
    clean = _sql_r2_document()
    assert _raw_two_arg(check, clean) == []
    broken = _sql_r2_document(language="python")
    failures = _raw_two_arg(check, broken)
    assert failures and any("sql:drop-check" in f for f in failures), failures


def _raw_two_arg(fn, document: dict) -> list[str]:
    failures: list[str] = []
    fn(document, document["judgment"], failures)
    return failures


def _operator_document(*, language: str, declared: list[str], applied: str) -> dict:
    """An R0,R2 document with invariant 1's two inputs set INDEPENDENTLY.

    `_sql_r2_document(language=...)` moves both at once -- it flips the
    resolved language, which makes the declared list AND every recorded
    outcome foreign in the same breath. That is what the two tests below
    exist to stop being the only shape available.
    """
    document = _sql_r2_document()
    document["judgment"]["resolved"]["language"] = language
    document["judgment"]["r2"]["operators"] = list(declared)
    for claim in document["claims"]:
        if claim.get("rigor") == "R2":
            for name in ("killed", "survived", "crashed", "budget_exceeded",
                         "equivalent"):
                for entry in claim["mutation"][name]:
                    entry["operator"] = applied
                    entry["candidate_id"] = candidate_id_from_fields(
                        path=entry["path"],
                        source_sha256=entry["source_sha256"],
                        start_byte=entry["start_byte"],
                        end_byte=entry["end_byte"],
                        mutated_file_sha256=entry["mutated_file_sha256"],
                        operator=applied,
                    )
            claim["mutation"]["candidate_ids"] = [
                claim["mutation"][name][0]["candidate_id"]
                for name in ("killed", "survived", "crashed", "budget_exceeded",
                             "equivalent")
                if claim["mutation"][name]
            ]
    return document


def test_raw_layer_clause_operator_language_the_DECLARED_half_alone():
    """Invariant 1a, isolated (P33 work item 3: per CLAUSE, not per function).

    `test_raw_layer_clause_operator_prefix_must_equal_the_resolved_language`
    above flips `judgment.resolved.language` on the whole document, which
    trips this clause AND the per-outcome clause together -- so either one
    surviving keeps it green. Here only the DECLARED list is foreign; every
    recorded outcome matches the resolution. The negative this defends:
    deleting the `judgment.r2.operators` sweep leaves a lane free to declare
    another language's catalogue as long as it never used it.
    """
    check = verify._check_resolved_language_owns_every_operator
    clean = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="python:compare-swap")
    assert _raw_two_arg(check, clean) == []
    broken = _operator_document(
        language="python", declared=["python:compare-swap", "sql:drop-check"],
        applied="python:compare-swap")
    failures = _raw_two_arg(check, broken)
    assert len(failures) == 1, failures
    assert "judgment.r2.operators" in failures[0], failures
    assert "sql:drop-check" in failures[0], failures


def test_raw_layer_clause_operator_language_the_PER_OUTCOME_half_alone():
    """Invariant 1b, isolated. The mirror of the test above: the declared
    policy is entirely clean and a single recorded mutant carries a foreign
    operator.

    The negative this defends is the sharper of the two, because a payload
    is what a run actually DID: deleting this sweep lets an artifact record
    mutants produced by a catalogue the lane's own resolution says it does
    not have, with the policy object agreeing with the language throughout.
    """
    check = verify._check_resolved_language_owns_every_operator
    clean = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="python:compare-swap")
    assert _raw_two_arg(check, clean) == []
    broken = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="sql:drop-check")
    failures = _raw_two_arg(check, broken)
    assert len(failures) == 1, failures
    assert "mutation payload" in failures[0], failures
    assert "sql:drop-check" in failures[0], failures


def test_model_clause_operator_language_the_DECLARED_half_alone():
    """Invariant 1a at the MODEL layer, isolated the same way.

    Reached through `_reconstruct_verdict` rather than `verify_document`, so
    no raw failure can stand in for the model's own refusal -- the same
    independence this module's header describes for defect 2.
    """
    clean = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="python:compare-swap")
    verify._reconstruct_verdict(clean)
    broken = _operator_document(
        language="python", declared=["python:compare-swap", "sql:drop-check"],
        applied="python:compare-swap")
    with pytest.raises(ValueError, match="judgment.r2.operators names"):
        verify._reconstruct_verdict(broken)


def test_model_clause_operator_language_the_PER_OUTCOME_half_alone():
    """Invariant 1b at the MODEL layer, isolated.

    The assertion is on the MESSAGE, not merely on "something raised", and
    that is load-bearing: a foreign operator in the payload is necessarily
    also an undeclared one, so if this clause were deleted the model would
    still raise -- from the undeclared-operator sweep that runs directly
    after it. Both messages open with the identical
    `claim[R2].mutation records outcome(s) for ...` prefix, so the pattern
    below deliberately anchors on the LANGUAGE clause's own tail instead.
    Anchoring on the shared prefix was tried first and the controlled break
    proved it vacuous: the sweep satisfied it verbatim.
    """
    clean = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="python:compare-swap")
    verify._reconstruct_verdict(clean)
    broken = _operator_document(
        language="python", declared=["python:compare-swap"],
        applied="sql:drop-check")
    with pytest.raises(ValueError, match=r"judgment\.resolved\.language is"):
        verify._reconstruct_verdict(broken)


def test_raw_layer_clause_base_is_required_when_r1_judges_changed_lines():
    """Invariant, A-223a's `if` half, NARROWED by B033/A-325 to the case the
    document can witness: `judgment.r1.mode`. An `r2` with no `r1` no longer
    forces a base -- a whole-target R2 legitimately has none, and v7 records
    nothing that distinguishes it (B035)."""
    check = verify._check_base_matches_the_tiers_present
    changed_lines = {
        "resolved": {
            "language": "python",
            "source_roots": ["pkg"],
            "base": "9" * 40,
        },
        "r1": {
            "coverage_format": "cobertura",
            "coverage_artifact": "cov.xml",
            "fail_under": 0.0,
            "allow_excluded": False,
            "mode": "changed_lines",
            "require_branch": False,
        },
    }
    assert _raw(lambda d, f: check(d, f), changed_lines) == []
    broken = json.loads(json.dumps(changed_lines))
    del broken["resolved"]["base"]
    failures = _raw(lambda d, f: check(d, f), broken)
    assert failures and any("omits base" in f for f in failures), failures


def test_raw_layer_clause_base_is_forbidden_when_r1_judges_whole_targets():
    """B033/A-325's new only-if half: whole-target scope replaces the diff at
    EVERY tier, so a base recorded alongside a whole-target r1 describes a
    comparison nothing made -- even when an r2 is present, which the old
    rule treated as licence to record one."""
    check = verify._check_base_matches_the_tiers_present
    whole = {
        "resolved": {
            "language": "python",
            "source_roots": ["pkg"],
            "base": "9" * 40,
        },
        "r1": {
            "coverage_format": "cobertura",
            "coverage_artifact": "cov.xml",
            "fail_under": 0.0,
            "allow_excluded": False,
            "mode": "whole_target",
            "targets": ["pkg/mod.py"],
            "require_branch": False,
        },
        "r2": {
            # B046/schema v9: required; native is this policy's own meaning.
            "producer": "native",
            "jobs": 1,
            "attribution": "serial",
            "max_mutants": 50,
            "operators": ["python:compare-swap"],
            "kill_attribution": "unattributed",
            # B035/A-329: r1 declares whole-target scope here, and mode is a
            # LANE-level fact, so r2 must agree -- a disagreeing pair is now
            # its own refusal (asserted separately below).
            "mode": "whole_target",
            "targets": ["pkg/mod.py"],
        },
    }
    failures = _raw(lambda d, f: check(d, f), whole)
    assert failures and any("whole-target mode" in f for f in failures), failures
    clean = json.loads(json.dumps(whole))
    del clean["resolved"]["base"]
    assert _raw(lambda d, f: check(d, f), clean) == []


def test_raw_layer_clause_binds_an_r2_only_base_to_r2s_own_mode():
    """**B035/A-329 closes the gap this test used to document.** With
    `judgment.r2.mode` on the wire at v8, an `r1`-absent document says for
    itself whether its R2 diffed or mutated whole files, so the raw layer
    enforces both directions for the `R0,R2` shape -- every SQL lane -- that
    A-325 had to leave unconstrained. Differentially, as this module always
    does: each defect's own clean control is asserted in the same test."""
    check = verify._check_base_matches_the_tiers_present

    diffed = _sql_r2_document()["judgment"]
    assert diffed["r2"]["mode"] == "changed_lines"
    assert _raw(lambda d, f: check(d, f), diffed) == []
    diffed_without_base = _sql_r2_document()["judgment"]
    del diffed_without_base["resolved"]["base"]
    failures = _raw(lambda d, f: check(d, f), diffed_without_base)
    assert failures and any(
        "records r2 in changed-line mode" in f for f in failures
    ), failures

    whole = _sql_r2_document()["judgment"]
    whole["r2"]["mode"] = "whole_target"
    whole["r2"]["targets"] = ["pkg/mod.py"]
    honest = json.loads(json.dumps(whole))
    del honest["resolved"]["base"]
    assert _raw(lambda d, f: check(d, f), honest) == []
    failures = _raw(lambda d, f: check(d, f), whole)
    assert failures and any("r2 in whole-target mode" in f for f in failures), failures


def test_raw_layer_clause_refuses_two_tiers_that_disagree_about_the_mode():
    """B035/A-329: one judgment records one lane scope. Worded differently
    from the model's own message on purpose -- this module's own convention
    (see `_check_resolved_language_owns_every_operator`), so "is the raw
    branch even reached" stays testable by message content."""
    check = verify._check_base_matches_the_tiers_present
    agreeing = {
        "resolved": {"language": "python", "source_roots": ["pkg"], "base": "a" * 40},
        "r1": {
            "coverage_format": "coverage-py-json",
            "coverage_artifact": "cov.json",
            "fail_under": 0.0,
            "allow_excluded": False,
            "mode": "changed_lines",
            "require_branch": False,
        },
        "r2": {
            # B046/schema v9: required; native is this policy's own meaning.
            "producer": "native",
            "jobs": 1,
            "attribution": "serial",
            "max_mutants": 50,
            "operators": ["python:compare-swap"],
            "kill_attribution": "unattributed",
            "mode": "changed_lines",
        },
    }
    assert _raw(lambda d, f: check(d, f), agreeing) == []
    disagreeing = json.loads(json.dumps(agreeing))
    disagreeing["r2"]["mode"] = "whole_target"
    disagreeing["r2"]["targets"] = ["pkg/mod.py"]
    failures = _raw(lambda d, f: check(d, f), disagreeing)
    assert failures and any("one judgment records one lane's scope" in f for f in failures), (
        failures
    )
    differing_targets = json.loads(json.dumps(agreeing))
    differing_targets["r1"]["mode"] = "whole_target"
    differing_targets["r1"]["targets"] = ["pkg/a.py"]
    differing_targets["r2"]["mode"] = "whole_target"
    differing_targets["r2"]["targets"] = ["pkg/b.py"]
    del differing_targets["resolved"]["base"]
    failures = _raw(lambda d, f: check(d, f), differing_targets)
    assert failures and any("different target sets" in f for f in failures), failures


def test_raw_layer_clause_base_is_forbidden_when_neither_r1_nor_r2_is_present():
    """A-227's `only-if` half -- the other clause of the same rule, broken
    separately because a single collapsed check could satisfy one and not the
    other."""
    check = verify._check_base_matches_the_tiers_present
    r3_only = {
        "resolved": {"language": "python", "source_roots": ["pkg"]},
        "r3": {"mechanism": "uncovered-line", "target": "pkg/mod.py"},
    }
    assert _raw(lambda d, f: check(d, f), r3_only) == []
    broken = json.loads(json.dumps(r3_only))
    broken["resolved"]["base"] = "9" * 40
    failures = _raw(lambda d, f: check(d, f), broken)
    assert failures and any("neither r1 nor r2" in f for f in failures), failures


def test_verify_document_accepts_a_real_base_resolution_value():
    """(B008 round 3, found by the registered release gate, not by any test
    in this file) `_reconstruct_judgment_resolved` built a `JudgmentResolved`
    without passing `base_resolution` through, so `verify_document` on a
    REAL producer artifact carrying it (`"merge-base"`/`"first-parent"`)
    rejected it as `"unknown judgment.resolved field(s): ['base_resolution']"`
    -- the field round-tripped fine through the JSON Schema (optional,
    additive) but not through this hand-written reconstruction layer, which
    only `assay verify`/`verify_document` exercises. Every other test that
    proved `base_resolution` schema-valid used the JSON Schema validator
    alone, never this one."""
    document = _sql_r2_document()
    document["judgment"]["resolved"]["base_resolution"] = "merge-base"
    assert verify.verify_document(document) == []


def test_verify_document_accepts_a_real_env_effective_incomplete_value():
    """(B025 round 3, same class of gap as base_resolution above)
    `_reconstruct_verdict`'s `lane_kwargs` never forwarded
    `env_effective_incomplete`, so a real degraded-refusal artifact carrying
    it was rejected as an unknown top-level field by this same
    reconstruction layer."""
    document = _sql_r2_document()
    document["env_effective_incomplete"] = True
    assert verify.verify_document(document) == []


def test_raw_lane_group_requires_redacted_passthrough_values_and_matching_digests():
    document = _sql_r2_document()
    document["env_passthrough"] = ["SCHEMA_GATE_DSN"]
    document["env_effective"] = {"SCHEMA_GATE_DSN": "<passthrough>"}
    document["env_effective_passthrough_sha256"] = {
        "SCHEMA_GATE_DSN": "a" * 64
    }
    assert _raw(verify._check_lane_resolved_group, document) == []
    assert verify.verify_document(document) == []

    leaked = copy.deepcopy(document)
    leaked["env_effective"]["SCHEMA_GATE_DSN"] = "postgresql://u:p@db/schema"
    failures = _raw(verify._check_lane_resolved_group, leaked)
    assert failures and any("must be '<passthrough>'" in item for item in failures)

    malformed = copy.deepcopy(document)
    malformed["env_effective_passthrough_sha256"]["SCHEMA_GATE_DSN"] = "A" * 64
    failures = _raw(verify._check_lane_resolved_group, malformed)
    assert failures and any("64 lowercase hexadecimal" in item for item in failures)


def test_raw_layer_clause_equivalent_entries_require_a_declared_artifact():
    """Invariant 2, and its control: the SAME payload with the declaration
    present raises nothing."""
    check = verify._check_equivalence_pairing
    document = _sql_r2_document()
    claim = document["claims"][1]
    mutation = claim["mutation"]
    mutation["equivalent"] = mutation.pop("killed")
    mutation["killed"] = []
    paired = dict(document["judgment"]["r2"],
                  equivalence_artifact=".assay/schema-dump.sql")
    assert _raw(lambda d, f: check(claim, paired, f), document) == []
    failures = _raw(lambda d, f: check(claim, document["judgment"]["r2"], f), document)
    assert failures and any("equivalence proof source" in f for f in failures), failures


def test_raw_layer_clause_declared_attribution_requires_its_artifact():
    """Invariant 4, clause 1."""
    check = verify._check_kill_attribution
    document = _sql_r2_document()
    claim = document["claims"][1]
    claim["mutation"]["killed"][0]["kill_signal"] = "23514"
    declared = dict(
        document["judgment"]["r2"],
        kill_attribution="declared",
        kill_signal_artifact=".assay/kill-signal.txt",
    )
    assert _raw(lambda d, f: check(claim, declared, f), document) == []
    orphaned = {k: v for k, v in declared.items() if k != "kill_signal_artifact"}
    failures = _raw(lambda d, f: check(claim, orphaned, f), document)
    assert failures and any("names no" in f for f in failures), failures


def test_raw_layer_clause_declared_attribution_requires_every_kill_explained():
    """Invariant 4, clause 2 -- a separate break, because an implementation
    can satisfy clause 1 and still let a kill go unexplained."""
    check = verify._check_kill_attribution
    declared_policy = {
        "producer": "native",
        "jobs": 1, "attribution": "serial",
        "max_mutants": 50, "operators": ["sql:drop-check"],
        "kill_attribution": "declared",
        "kill_signal_artifact": ".assay/kill-signal.txt",
    }
    document = _sql_r2_document()
    claim = document["claims"][1]
    claim["mutation"]["killed"][0]["kill_signal"] = "23514"
    assert _raw(lambda d, f: check(claim, declared_policy, f), document) == []
    broken = _sql_r2_document()
    broken_claim = broken["claims"][1]
    failures = _raw(lambda d, f: check(broken_claim, declared_policy, f), broken)
    assert failures and any("no kill_signal" in f for f in failures), failures


def test_raw_layer_clause_unattributed_forbids_a_signal_anywhere():
    """Invariant 4, clause 3 -- the one the schema deliberately leaves open,
    because a `kill_signal` on a KILLED entry is locally legal and only a
    layer that can see `kill_attribution` can refuse it."""
    check = verify._check_kill_attribution
    document = _sql_r2_document()
    claim = document["claims"][1]
    policy = document["judgment"]["r2"]
    assert _raw(lambda d, f: check(claim, policy, f), document) == []
    claim["mutation"]["killed"][0]["kill_signal"] = "23514"
    failures = _raw(lambda d, f: check(claim, policy, f), document)
    assert failures and any("no mechanism to name" in f for f in failures), failures


def test_raw_layer_clause_a_helper_entry_needs_a_correspondingly_judged_claim():
    """Invariant 5, observable direction only (A-223c)."""
    check = verify._check_helpers_have_a_judged_claim
    document = _sql_r2_document()
    document["helpers"] = [{
        "role": "mutation-sites", "tool": "assay-sql-sites",
        "resolved_path": "/opt/assay-helpers/bin/assay-sql-sites",
        "identity": "assay-sql-sites 0.1.0",
    }]
    assert _raw(check, document) == []
    broken = _sql_r2_document()
    broken["helpers"] = [dict(document["helpers"][0], role="statement-positions")]
    failures = _raw(check, broken)
    assert failures and any("statement-positions" in f for f in failures), failures


def test_raw_layer_clause_an_empty_helpers_array_is_refused():
    """A-230a's omission rule, at the layer that reads foreign documents."""
    check = verify._check_helpers_have_a_judged_claim
    assert _raw(check, _sql_r2_document()) == []
    failures = _raw(check, _sql_r2_document(helpers=[]))
    assert failures and any("present but empty" in f for f in failures), failures

# ---------------------------------------------------------------------------
# A-251 — the RAW layer's own witness for "a judged status carries its payload"
# ---------------------------------------------------------------------------
#
# This module's founding reason applies exactly: `verify_document` merges the raw
# layer with the model's reconstruction, so a passing end-to-end negative cannot
# distinguish "the raw branch caught it" from "reconstruction did and the raw
# branch is dead code". The model has enforced this rule since P16
# (`Claim._check_a_judged_status_carries_its_own_payload`) and the schema now
# does too (A-251), which makes the raw branch the layer most at risk of being
# unreachable and never noticed. So these call it DIRECTLY.

_HOLLOW_RAW_CASES = [
    ("r1_pass.json", "R1", "coverage", "PASS"),
    ("r1_fail_uncovered_lines.json", "R1", "coverage", "FAIL"),
    ("r2_pass_with_judgment.json", "R2", "mutation", "PASS"),
    ("r3_pass.json", "R3", "canary", "PASS"),
    ("r3_fail_canary_survived_unexpected_pass.json", "R3", "canary", "FAIL"),
    ("r3_inconclusive_canary_inconclusive.json", "R3", "canary", "INCONCLUSIVE"),
]


def _fixture(name: str) -> dict:
    path = TESTS_ROOT / "fixtures" / "verdicts" / name
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("fixture, rigor, payload, status", _HOLLOW_RAW_CASES)
def test_the_raw_layer_alone_rejects_a_judged_status_whose_payload_was_deleted(
    fixture, rigor, payload, status,
):
    document = _fixture(fixture)
    clean = _raw(verify._check_a_judged_status_carries_its_own_payload, document)
    assert clean == [], f"the untouched {fixture} must be clean at this layer"

    claim = next(item for item in document["claims"] if item["rigor"] == rigor)
    assert claim["status"] == status
    del claim[payload]

    failures = _raw(verify._check_a_judged_status_carries_its_own_payload, document)
    assert any(
        f"reports {status} with no {payload} payload" in item for item in failures
    ), failures


def test_the_raw_layer_alone_rejects_each_mutation_only_reason_without_its_buckets():
    """All three members of the model's `_MUTATION_ONLY_REASON_CODES`, not just
    the one the schema was missing -- the raw table is transcribed from the model
    verbatim, so its coverage is the model's."""
    for reason in sorted(verify._MUTATION_ONLY_REASON_CODE_NAMES):
        document = _fixture("r2_fail_mutants_survived.json")
        claim = next(item for item in document["claims"] if item["rigor"] == "R2")
        claim["reason_code"] = reason
        claim["status"] = "FAIL" if reason == "MUTANTS_SURVIVED" else "INCONCLUSIVE"
        assert _raw(verify._check_a_judged_status_carries_its_own_payload, document) == [], (
            f"{reason} WITH its payload must be clean here"
        )
        del claim["mutation"]
        failures = _raw(verify._check_a_judged_status_carries_its_own_payload, document)
        assert any(
            f"reports {reason} with no mutation payload" in item for item in failures
        ), (reason, failures)


def test_the_raw_layers_message_is_worded_differently_from_the_models():
    """P16's own finding: identical wording makes the raw branch's failure
    indistinguishable from reconstruction catching the same defect, which leaves
    "is this branch reached" untestable by message content."""
    document = _fixture("r1_pass.json")
    claim = next(item for item in document["claims"] if item["rigor"] == "R1")
    del claim["coverage"]

    raw_only = _raw(verify._check_a_judged_status_carries_its_own_payload, document)
    assert raw_only and all("claim[R1]:" not in item for item in raw_only), raw_only

    everything = verify.verify_document(document)
    assert any("claim[R1]: PASS without a coverage payload" in item for item in everything), (
        "the model's own message should also appear, from reconstruction"
    )
    assert any(item in everything for item in raw_only), (
        "the raw layer's message must survive into verify_document's list"
    )


def test_a_payload_free_r2_fail_stays_clean_at_the_raw_layer_too():
    """A-116's propagation shape, at the layer most likely to over-tighten it.
    A-245 fixed the neighbouring rule one layer over and its whole lesson was
    that a blanket rule here refuses truthful artifacts."""
    document = _fixture("r2_error_exec_failed_baseline_crashed.json")
    claim = next(item for item in document["claims"] if item["rigor"] == "R2")
    assert "mutation" not in claim
    assert claim["status"] != "PASS"
    assert _raw(verify._check_a_judged_status_carries_its_own_payload, document) == []


def test_verify_registers_the_b012_shard_fields_the_producer_actually_emits():
    """B031/A-320 + A-323: the THIRD registration point, live on `main` until
    this commit for two separate B012 fields.

    `assay.verify` reconstructs its own comparison object from the raw
    untrusted document rather than trusting it (A-182), so a field the
    reconstruction functions do not read is a field `_reject_unknown_keys`
    refuses -- even though it passes JSON Schema validation cleanly. Both of
    B012's shard fields were in that state:

        assay verify: schema: unknown mutation field(s): ['candidate_ids']
        assay verify: schema: unknown judgment.r2 field(s):
                              ['shard_count', 'shard_index']

    The second was reproduced by driving a REAL `assay run <lane> --shard 0/1`
    through the installed CLI and feeding its own artifact straight back to
    `assay verify` -- the exact round-trip A-317 says `tests/` never
    performs. Both are registered now; this test is the guard.
    """
    document = _fixture("r2_fail_mutants_survived.json")
    assert verify.verify_document(document) == [], "the fixture must start clean"

    claim = next(item for item in document["claims"] if item["rigor"] == "R2")
    claim["mutation"]["candidate_ids"] = ["a" * 64, "b" * 64]
    document["judgment"]["r2"]["shard_index"] = 0
    document["judgment"]["r2"]["shard_count"] = 2

    failures = verify.verify_document(document)
    assert not any("unknown mutation field" in item for item in failures), failures
    assert not any("unknown judgment.r2 field" in item for item in failures), failures


def test_verify_still_refuses_a_field_no_registration_point_knows():
    """The other half of the guard above: registering the two real fields must
    not have loosened `_reject_unknown_keys` itself. `progress_artifact` --
    removed from the dataclass AND the schema by B031/A-320 -- is the probe.
    """
    document = _fixture("r2_fail_mutants_survived.json")
    claim = next(item for item in document["claims"] if item["rigor"] == "R2")
    claim["mutation"]["progress_artifact"] = ".assay/package.progress.jsonl"

    failures = verify.verify_document(document)
    assert any(
        "unknown mutation field(s): ['progress_artifact']" in item for item in failures
    ), failures
