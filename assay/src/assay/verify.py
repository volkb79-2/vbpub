"""``assay verify`` — an independent ARTIFACT VALIDATOR, not a lane-canary
runner (A-129, correcting a stale planning note that predates this ruling).

``assay verify <path>`` (``-`` for stdin, matching ``--verdict-json``'s own
convention) reads a verdict-JSON artifact and answers one question: *is this
a schema-conformant, internally self-consistent verdict?* It never re-runs a
lane, never re-judges a change, and never becomes the sole witness to its own
correctness (DESIGN-GUIDE §9) — it is a SECONDARY consumer, exercised
alongside the independent jsonschema fixture suite (O2), never in place of
it.

Two things this module refuses to be, on purpose:

* **A JSON-Schema engine.** assay ships zero runtime dependencies (A-005);
  ``jsonschema`` is a *test*-only extra. So "validates against packaged
  schema v2" is not achieved by running a general Draft 2020-12 evaluator at
  runtime — it is achieved by RECONSTRUCTING the same
  :mod:`assay.verdict` dataclass graph the schema is maintained equivalent
  to. That module's own docstring states the invariant this leans on: the
  dataclasses "refuse to construct a verdict the schema would refuse to
  accept." Reusing that (never reimplementing JSON Schema by hand, which
  would only prove a hand-rolled checker agrees with itself, A-056) is what
  ``verdict.load_schema()``/``verdict.rollup()`` being explicitly importable
  from this forbidden-to-edit module is FOR.
* **A generator of expected artifacts.** Nothing here ever builds a
  "reference" verdict to diff against — it only ever asks "would the
  existing, already-proven construction-time rules accept this JSON as
  written," field by field, the same rules every producer test in this
  project is already held to.

Three stages:

1. Checks the packaged schema v5 (`load_schema()` is not called here — schema
   *conformance* is the RECONSTRUCTION below; loading the raw schema document
   would only be useful to a real JSON-Schema evaluator, which this module
   deliberately is not) cannot skip: reconstructing ``claims``/``evidence``
   and every nested payload (``coverage``/``canary``/``mutation``/
   ``judgment``) into their real dataclasses, and rejecting any top-level or
   nested key the reconstructed object's own ``to_dict()`` does not also
   carry — the "unknown-key" rejection O2 names, achieved without ever
   calling ``Verdict(**document)`` blindly (an unexpected top-level key like
   ``exit_code``/``argv_modified`` is a LEGAL schema field but not a
   constructor parameter — both are *derived* properties — so a blind
   ``**document`` unpack would reject those two universally, which is wrong).
2. What JSON Schema 2020-12 cannot express at all, because it needs to
   compare two locations in the SAME instance: outcome-agrees-with-rollup
   (:func:`assay.verdict.rollup`, imported — never reimplemented),
   ``argv_effective == argv_declared + argv_appended``, claims-cover-
   declared-rigor exactly, evidence-covers-declared-evidence exactly, and
   (P16) ``judgment.r1`` exists exactly when the R1 claim carries
   ``coverage``. These run against the RAW parsed document, ahead of
   reconstruction, so their own rejection branches are independently
   reachable by a test — reconstruction ALONE would also catch every one of
   them (they live inside :meth:`~assay.verdict.Verdict.__post_init__` too),
   which would make a test written the other way around exercise
   unreachable code.
3. (P16, sol finding 2) INDEPENDENT re-derivation of R1/R2/R3 *status* from
   their own payload plus recorded policy — never merely trusting that the
   producer-selected ``status`` agrees with its own ``coverage``/
   ``mutation``/``canary`` evidence, which schema shape and rollup agreement
   alone cannot catch (a ``PASS`` reporting 0% coverage, a ``PASS`` with a
   surviving mutant, or a ``PASS`` canary whose transform never actually
   failed are all schema-valid AND rollup-consistent). **R3 no longer reuses
   ``assay.canary.judge_canary``** (it did up to v9, on the recorded ground
   that the function was already pure over a reconstructed payload): B007/
   A-432 made the v10 judgement an AGGREGATION over an ordered attempt array
   with its own bookkeeping, and importing the producer's aggregation would
   make this check agree with the producer by construction rather than by
   argument — exactly what A-182 forbids. It is hand-transcribed here, as R4's
   ``PASS iff before != PASS and after == PASS`` is. R2 reuses
   :func:`assay.mutation.judge_mutation`'s bucket precedence rather than
   copying its mapping, via a minimal stand-in for the ``runner.
   CommandResult`` baseline it expects (see :func:`_check_r2_rederivation`
   for why that is safe). R1 has no existing pure judgment function to
   import — :mod:`assay.evaluate`'s own precedence (unclassified > excluded
   > uncovered-floor > pass) is restated directly against ``Coverage`` plus
   ``judgment.r1`` instead of importing that module, which would pull
   assay's whole diff/git/adapter pipeline into an artifact validator that
   never re-runs a lane.

Exit 0 only when all three stages find nothing to report; otherwise every
distinct failure is printed to stderr, one per line, and the process exits 1.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime
from types import MappingProxyType, SimpleNamespace
from typing import Any, TextIO

from .candidate_identity import candidate_id_from_fields
from .mutation import judge_mutation
from .process_tree import ProcessTreeEvidence
from .r2_command import R2_APPENDED, R2_TRANSFORM_ID, UnrecognizedCoverageOption, transform_argv
from .verdict import (
    CLAIM_DETAIL_BYTES,
    DISCARD_REASONS,
    EXIT_CODES,
    MUTATION_BUCKETS,
    REASON_CODES,
    VERDICT_SCHEMA_VERSION,
    CanaryAttempt,
    CanaryResult,
    CampaignBinding,
    CandidateOutcomeError,
    ChangedDiff,
    Claim,
    Coverage,
    Evidence,
    EvidenceDeclaration,
    Helper,
    JudgeProvenance,
    Judgment,
    JudgmentR1,
    JudgmentR2,
    JudgmentR3,
    JudgmentR4,
    JudgmentResolved,
    EquivalenceLedger,
    MutantOutcome,
    Mutation,
    MutationExecution,
    MutationWitnessReceipt,
    MutantEvidence,
    R2BaselineFacts,
    R2Command,
    ResourceLimitEvidence,
    UnderlyingOutcome,
    MutationProducerTool,
    Outcome,
    ReasonCode,
    RedFirstResult,
    SnapshotPolicy,
    SourcePosition,
    WorktreeIntegrity,
    Verdict,
    is_ingested_operator,
    operator_language,
    rollup,
)

__all__ = ["build_verify_parser", "cmd_verify", "verify_document", "verify_text"]

#: The twelve-field lane-resolved group, exactly `verdict.LANE_RESOLVED_FIELDS`
#: minus the derived `argv_modified` — transcribed by hand rather than
#: imported, the same independence `tests/core/test_errors.py` already applies to
#: the outcome/reason_code tables (A-092's house style).
_LANE_RESOLVED_FIELDS: tuple[str, ...] = (
    "declared_rigor",
    "declared_evidence",
    "argv_declared",
    "argv_appended",
    "argv_effective",
    "env_declared",
    "env_effective",
    "env_passthrough",
    "env_effective_passthrough_sha256",
    "scope",
    "enforcement",
)


#: (A-251) ``(rigor, payload, judged statuses)``, transcribed from
#: :meth:`assay.verdict.Claim._check_a_judged_status_carries_its_own_payload`.
#: A table rather than open-coded conditionals so the SCOPE is auditable at a
#: glance -- the first attempt at this rule failed on scope, not mechanism.
_JUDGED_STATUS_REQUIRES_PAYLOAD: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("R1", "coverage", frozenset({"PASS", "FAIL"})),
    ("R2", "mutation", frozenset({"PASS"})),
    ("R3", "canary", frozenset({"PASS", "FAIL", "INCONCLUSIVE"})),
)

#: ``verdict._MUTATION_ONLY_REASON_CODES`` by name, for the raw layer, which
#: reads strings and must never import the model's enum to compare them.
_MUTATION_ONLY_REASON_CODE_NAMES: frozenset[str] = frozenset(
    {"MUTANTS_SURVIVED", "NO_MUTANTS", "ALL_MUTANTS_EQUIVALENT"}
)


def _outcome_of(value: Any) -> Outcome | None:
    try:
        return Outcome(value)
    except (ValueError, TypeError):
        return None


def _reason_code_of(value: Any) -> ReasonCode | None:
    try:
        return ReasonCode(value)
    except (ValueError, TypeError):
        return None


def _check_outcome_and_reason_code(document: dict, failures: list[str]) -> Outcome | None:
    outcome = _outcome_of(document.get("outcome"))
    if "outcome" in document and outcome is None:
        failures.append(
            f"outcome {document['outcome']!r} is not one of "
            f"{[member.value for member in Outcome]}"
        )

    if "reason_code" in document:
        reason_code = _reason_code_of(document["reason_code"])
        if reason_code is None:
            failures.append(
                f"reason_code {document['reason_code']!r} is not a recognised "
                f"reason code"
            )
        elif outcome is not None and reason_code not in REASON_CODES[outcome]:
            valid = sorted(code.value for code in REASON_CODES[outcome])
            failures.append(
                f"reason_code {reason_code.value} is not valid for outcome "
                f"{outcome.value}; valid: {valid}"
            )
    return outcome


def _check_exit_code(document: dict, outcome: Outcome | None, failures: list[str]) -> None:
    if outcome is None or "exit_code" not in document:
        return
    expected = EXIT_CODES[outcome]
    if document["exit_code"] != expected:
        failures.append(
            f"exit_code {document['exit_code']!r} does not match outcome "
            f"{outcome.value}'s exit code {expected}"
        )


def _check_lane_resolved_group(document: dict, failures: list[str]) -> None:
    """A-129's ``argv_effective == argv_declared + argv_appended`` check,
    plus the schema's own all-present-or-all-absent rule one level up, and
    ``argv_modified``'s own derivation — every one compared on the RAW
    document so a test can trip each branch without depending on whether
    reconstruction later would also have caught it.
    """
    present = [name for name in _LANE_RESOLVED_FIELDS if name in document]
    if not present:
        return
    if len(present) != len(_LANE_RESOLVED_FIELDS):
        missing = sorted(set(_LANE_RESOLVED_FIELDS) - set(present))
        failures.append(
            f"the lane-resolved fields are all present or all absent, but "
            f"{', '.join(missing)} is missing"
        )
        return

    declared = document["argv_declared"]
    appended = document["argv_appended"]
    effective = document["argv_effective"]
    expected_effective = list(declared) + list(appended)
    if list(effective) != expected_effective:
        failures.append(
            f"argv_effective {effective!r} is not argv_declared + "
            f"argv_appended {expected_effective!r}"
        )
    fixed_env = document["env_declared"]
    passthrough = document["env_passthrough"]
    # Malformed values are the schema/model layer's concern. Keep this raw
    # cross-field check total over untrusted JSON: a list-valued name, for
    # example, must be reported as invalid input rather than raising here.
    if (
        isinstance(fixed_env, dict)
        and isinstance(passthrough, list)
        and all(isinstance(name, str) for name in passthrough)
    ):
        collisions = sorted(set(fixed_env) & set(passthrough))
        if collisions:
            failures.append(
                f"env_passthrough names {collisions!r} collide with env_declared"
            )

    effective_env = document["env_effective"]
    digests = document["env_effective_passthrough_sha256"]
    if not isinstance(digests, dict):
        failures.append("env_effective_passthrough_sha256 must be an object")
    if (
        isinstance(effective_env, dict)
        and isinstance(passthrough, list)
        and all(isinstance(name, str) for name in passthrough)
        and isinstance(digests, dict)
    ):
        present_passthrough = set(effective_env) & set(passthrough)
        if set(digests) != present_passthrough:
            failures.append(
                "env_effective_passthrough_sha256 names must match the present "
                "env_effective passthrough names"
            )
        for name, digest in digests.items():
            if not (
                isinstance(digest, str)
                and len(digest) == 64
                and all(character in "0123456789abcdef" for character in digest)
            ):
                failures.append(
                    f"env_effective_passthrough_sha256[{name!r}] must be 64 "
                    "lowercase hexadecimal characters"
                )
        for name in present_passthrough:
            if effective_env[name] != "<passthrough>":
                failures.append(
                    f"env_effective[{name!r}] must be '<passthrough>' for a "
                    "passthrough value"
                )

    expected_modified = bool(appended)
    if "argv_modified" not in document:
        failures.append("argv_modified is required once a lane has resolved")
    elif document["argv_modified"] != expected_modified:
        failures.append(
            f"argv_modified {document['argv_modified']!r} does not match "
            f"bool(argv_appended) = {expected_modified}"
        )


#: (B006(a)/A-269, §5.3) transcribed by hand from
#: :data:`assay.config.SNAPSHOT_SELECTIONS` -- the raw layer reads strings
#: and must never import the model's/loader's own vocabulary to compare
#: them, the identical independence every other closed-vocabulary check in
#: this module already keeps.
_SNAPSHOT_SELECTIONS: frozenset[str] = frozenset(
    {"repository", "repository-minus-unsafe-symlinks"}
)

#: (B046, schema v9) ``judgment.r2.producer``'s closed vocabulary, transcribed
#: by hand for :data:`_SNAPSHOT_SELECTIONS`' own reason -- the raw layer reads
#: strings and never imports the model's vocabulary to compare them.
#:
#: **This is a closed SET rather than the two bare ``== "ingested"`` string
#: comparisons that shipped.** Those compared for equality and treated
#: everything else as native, so `"Ingested"`, `"INGESTED"` or `"ingsted"`
#: routed silently to the native branch and SKIPPED every ingested check --
#: and a skipped check is indistinguishable from a satisfied one at a green
#: bar. The schema layer catches the misspelling end to end, so this was never
#: exploitable; it was a layer-independence violation, which is a defect in
#: the property the raw layer exists to have. A value outside this set is a
#: failure named by :func:`_check_r2_producer_vocabulary`, and every other
#: reader of the field declines to branch at all rather than guess.
_R2_PRODUCERS: frozenset[str] = frozenset({"native", "ingested"})


def _validated_r2_producer(r2: object) -> str | None:
    """*r2*'s ``producer`` when it is in the closed set, else ``None``.

    ``None`` means "do not branch": either there is no ``judgment.r2`` to read
    or its producer is outside the vocabulary, and in the second case
    :func:`_check_r2_producer_vocabulary` has already recorded the failure.
    Callers must not fall back to the native rule on ``None`` -- silently
    applying one producer's rule to an unrecognised producer is the exact
    behaviour this helper exists to end.
    """
    if not isinstance(r2, dict):
        return None
    producer = r2.get("producer")
    return producer if producer in _R2_PRODUCERS else None


def _check_r2_producer_vocabulary(document: dict, failures: list[str]) -> None:
    """(B046, fix round 1) ``judgment.r2.producer`` is one of a closed set.

    Enforced exactly the way :func:`_check_snapshot_policy` enforces
    ``selection``: name the offending value, name the legal set, and let every
    other check in this module stop branching on an unvalidated string.
    """
    judgment = document.get("judgment")
    if not isinstance(judgment, dict):
        return
    r2 = judgment.get("r2")
    if not isinstance(r2, dict):
        return
    producer = r2.get("producer")
    if producer not in _R2_PRODUCERS:
        failures.append(
            f"judgment.r2.producer {producer!r} is not one of "
            f"{sorted(_R2_PRODUCERS)}; the producer selects which set of R2 "
            f"rules applies, so an unrecognised spelling would silently skip "
            f"one set rather than fail"
        )


def _positions_are_ascending(
    values: object, what: str, failures: list[str]
) -> None:
    """(B046, fix round 1) One ``source_position`` array is strictly ascending
    by ``(path, lineno)``.

    Array ORDER is not expressible in draft 2020-12, so the packaged schema's
    own descriptions of ``survived_uncovered`` and ``lines_without_candidates``
    say it "is checked by the model and the raw verifier". The model half was
    real (``JudgmentR2.__post_init__``); the raw half was NOT -- the only
    ordering check this module had was ``unsafe_symlink_omissions``'. Three
    shipped v9 field descriptions therefore promised two witnesses and had
    one, which is the state three-place registration exists to prevent, so the
    missing witness is built rather than the promise walked back.

    Deliberately NOT shared with :func:`_check_snapshot_policy`'s own
    byte-ascending loop: that one orders repo paths by UTF-8 bytes, this one
    orders (path, line) pairs, and the two are different orders over different
    things. A shared helper would let one edit silently weaken both -- the
    reasoning A-366 already applies to these lists' grammars one layer up.
    """
    if not isinstance(values, list):
        return
    keys: list[tuple[str, int]] = []
    for position in values:
        if not isinstance(position, dict):
            return
        path = position.get("path")
        lineno = position.get("lineno")
        if not isinstance(path, str) or isinstance(lineno, bool):
            return
        if not isinstance(lineno, int):
            return
        keys.append((path, lineno))
    for previous, current in zip(keys, keys[1:]):
        if not previous < current:
            failures.append(
                f"{what} must be strictly ascending by (path, lineno); "
                f"{previous} is not before {current}"
            )
            return


def _raw_mutant_identity(entry: object) -> tuple | None:
    """(B070/v11) One raw ``mutant_outcome`` object's A-180 wire identity
    ``(path, start_byte, end_byte, replacement_sha256, operator)``, or ``None``
    when the object is too malformed to have one.

    Read straight off the untrusted document rather than off a reconstructed
    :class:`~assay.verdict.MutantOutcome`, which is this module's whole
    premise: the raw layer must be able to refuse a document with no help from
    the model layer (A-182/A-317). ``None`` rather than a partial tuple —
    half an identity would silently compare equal to another half identity,
    which is the opposite of what an identity is for; a malformed entry is
    already refused by the schema and by the model, and this function's
    callers simply have nothing to say about it.
    """
    if not isinstance(entry, dict):
        return None
    fields = (
        entry.get("path"),
        entry.get("start_byte"),
        entry.get("end_byte"),
        entry.get("replacement_sha256"),
        entry.get("operator"),
    )
    if not isinstance(fields[0], str) or not isinstance(fields[3], str):
        return None
    if not isinstance(fields[4], str):
        return None
    for value in (fields[1], fields[2]):
        if not _is_int(value):
            return None
    return fields


def _mutant_identities_are_ascending(
    values: object, what: str, failures: list[str]
) -> None:
    """(B070/v11) One ``mutant_outcome`` array is strictly ascending by the
    A-180 identity — the exact ordering
    :func:`assay.verdict._check_mutant_outcome_tuple` enforces in the model,
    stated here independently.

    The sibling of :func:`_positions_are_ascending`, and separate from it for
    that function's own stated reason: a different order over different
    things, and a shared helper would let one edit weaken both. Strictly
    ascending, not merely non-descending: two entries that compare equal under
    the site identity ARE the same experiment recorded twice.
    """
    if not isinstance(values, list):
        return
    keys: list[tuple] = []
    for entry in values:
        identity = _raw_mutant_identity(entry)
        if identity is None:
            return
        keys.append(identity)
    for previous, current in zip(keys, keys[1:]):
        if not previous < current:
            failures.append(
                f"{what} must be strictly ascending by (path, start_byte, "
                f"end_byte, replacement_sha256, operator); {previous} is not "
                f"before {current}"
            )
            return


def _check_snapshot_policy(document: dict, failures: list[str]) -> None:
    """(B006(a)/A-269, §5.1/§5.3) ``snapshot_policy`` is present iff
    ``declared_rigor`` contains R1, R2 or R3 -- and, when present, obeys its
    own closed grammar independently of the model: a closed ``selection``,
    ``unsafe_symlink_omissions`` present iff omission mode, 1..64 entries,
    each a non-empty forward-slash path of at most 4096 UTF-8 bytes with no
    empty/``.``/``..``/``.git`` component, and the list strictly ascending
    by UTF-8 bytes -- draft 2020-12 cannot express array ORDER or a
    UTF-8-BYTE (as opposed to code-point) ceiling, so both are checked here
    on the raw list rather than trusted to the packaged schema.
    """
    declared_rigor = document.get("declared_rigor")
    higher_rigor_declared = isinstance(declared_rigor, list) and any(
        level != "R0" for level in declared_rigor
    )
    policy = document.get("snapshot_policy")
    has_policy = "snapshot_policy" in document
    if higher_rigor_declared and not has_policy:
        failures.append(
            "declared_rigor contains a higher-rigor level but "
            "snapshot_policy is absent"
        )
    if not higher_rigor_declared and has_policy:
        failures.append(
            "snapshot_policy is present but declared_rigor names no "
            "higher-rigor level"
        )
    if not has_policy or not isinstance(policy, dict):
        return
    selection = policy.get("selection")
    if selection not in _SNAPSHOT_SELECTIONS:
        failures.append(
            f"snapshot_policy.selection {selection!r} is not one of "
            f"{sorted(_SNAPSHOT_SELECTIONS)}"
        )
        return
    # (B041(b)/A-366, order check added in fix round 1) Checked BEFORE the
    # selection fork, for A-366's own reason: `link_paths` is independent of
    # `selection`, and a check placed inside one branch is a check that
    # silently applies under only one selection -- which, under `repository`,
    # is exactly where the early `return` below would have dropped it.
    #
    # The shipped schema's description of this field says its order "is checked
    # by the model and the raw verifier". The model half was real; this is the
    # raw half, which did not exist -- see `_positions_are_ascending`.
    link_paths = policy.get("link_paths")
    if isinstance(link_paths, list):
        encoded_links: list[bytes] = []
        for index, path in enumerate(link_paths):
            if not _is_text(path):
                failures.append(
                    f"snapshot_policy.link_paths[{index}] must be a non-empty "
                    f"string"
                )
                encoded_links = []
                break
            encoded_links.append(path.encode("utf-8"))
        for previous, current in zip(encoded_links, encoded_links[1:]):
            if not previous < current:
                failures.append(
                    "snapshot_policy.link_paths must be strictly ascending by "
                    "UTF-8 bytes"
                )
                break

    omissions = policy.get("unsafe_symlink_omissions")
    if selection == "repository":
        if omissions is not None:
            failures.append(
                "snapshot_policy.unsafe_symlink_omissions is present under "
                "selection = 'repository', where it is forbidden"
            )
        return
    if not isinstance(omissions, list) or not (1 <= len(omissions) <= 64):
        failures.append(
            "snapshot_policy.unsafe_symlink_omissions must be a list of "
            "1..64 entries under selection = "
            "'repository-minus-unsafe-symlinks'"
        )
        return
    encoded: list[bytes] = []
    for index, path in enumerate(omissions):
        if not _is_text(path):
            failures.append(
                f"snapshot_policy.unsafe_symlink_omissions[{index}] must be "
                f"a non-empty string"
            )
            return
        if "\\" in path or "\x00" in path or path.startswith("/") or path.endswith("/"):
            failures.append(
                f"snapshot_policy.unsafe_symlink_omissions[{index}] {path!r} "
                f"is not a normalized forward-slash path"
            )
            return
        parts = path.split("/")
        if any(part in ("", ".", "..", ".git") for part in parts):
            failures.append(
                f"snapshot_policy.unsafe_symlink_omissions[{index}] {path!r} "
                f"has an invalid path component"
            )
            return
        try:
            as_bytes = path.encode("utf-8")
        except UnicodeEncodeError:
            failures.append(
                f"snapshot_policy.unsafe_symlink_omissions[{index}] {path!r} "
                f"cannot be encoded as strict UTF-8"
            )
            return
        if len(as_bytes) > 4096:
            failures.append(
                f"snapshot_policy.unsafe_symlink_omissions[{index}] exceeds "
                f"4096 UTF-8 bytes"
            )
            return
        encoded.append(as_bytes)
    for previous, current in zip(encoded, encoded[1:]):
        if not previous < current:
            failures.append(
                "snapshot_policy.unsafe_symlink_omissions must be strictly "
                "ascending by UTF-8 bytes"
            )
            return


def _check_worktree_integrity(document: dict, failures: list[str]) -> None:
    """Check the raw B102 (v12-introduced) dirty-tree provenance shape.

    An overridden path is a valid fact in a structurally valid artifact, not
    a verifier failure. ``cmd_verify`` reports that fact explicitly so
    release consumers can refuse it without making ordinary verification
    pretend the JSON is malformed.
    """
    raw = document.get("worktree_integrity")
    if raw is None:
        return
    if not isinstance(raw, dict):
        failures.append("worktree_integrity must be an object")
        return
    for key in ("ignored_dirty_paths", "overridden_dirty_paths"):
        values = raw.get(key)
        if not isinstance(values, list):
            failures.append(f"worktree_integrity.{key} must be an array")
            continue
        all_strings = all(isinstance(path, str) for path in values)
        if not all_strings:
            failures.append(f"worktree_integrity.{key} entries must be strings")
        if all_strings and values != sorted(values, key=lambda path: path.encode("utf-8")):
            failures.append(
                f"worktree_integrity.{key} must be sorted by UTF-8 bytes"
            )
        if len(set(values)) != len(values):
            failures.append(f"worktree_integrity.{key} contains a duplicate path")
    ignored = raw.get("ignored_dirty_paths")
    overridden = raw.get("overridden_dirty_paths")
    if isinstance(ignored, list) and isinstance(overridden, list):
        overlap = sorted(set(ignored) & set(overridden))
        if overlap:
            failures.append(
                f"worktree_integrity path(s) appear in both dirty lists: {overlap}"
            )


def _check_claims_cover_declared_rigor(document: dict, failures: list[str]) -> None:
    if "declared_rigor" not in document:
        return
    declared_rigor = document["declared_rigor"]
    claims = document.get("claims") or []
    claim_rigors = [item.get("rigor") for item in claims if isinstance(item, dict)]
    missing = [level for level in declared_rigor if level not in claim_rigors]
    if missing:
        failures.append(
            f"declared_rigor {list(declared_rigor)} has no claim for {missing}"
        )
    surplus = sorted({level for level in claim_rigors if level not in declared_rigor})
    if surplus:
        failures.append(f"claim(s) for undeclared rigor level(s): {surplus}")


def _check_evidence_covers_declared_evidence(document: dict, failures: list[str]) -> None:
    if "declared_evidence" not in document:
        return
    declared = [
        (item.get("source"), item.get("key"))
        for item in document["declared_evidence"]
        if isinstance(item, dict)
    ]
    rendered = [
        (item.get("source"), item.get("key"))
        for item in (document.get("evidence") or [])
        if isinstance(item, dict)
    ]
    missing = [identity for identity in declared if identity not in rendered]
    if missing:
        failures.append(f"declared evidence {missing} rendered no judgement")
    surplus = [identity for identity in rendered if identity not in declared]
    if surplus:
        failures.append(f"evidence {surplus} was never declared")


def _check_outcome_agrees_with_rollup(
    document: dict, outcome: Outcome | None, failures: list[str]
) -> None:
    """A-129's ``rollup()`` re-import, applied to the RAW claim/evidence
    statuses rather than a reconstructed :class:`~assay.verdict.Verdict` —
    independently reachable the same way the other three checks above are.
    """
    claims = document.get("claims")
    evidence = document.get("evidence")
    if not isinstance(claims, list) or not isinstance(evidence, list):
        return
    statuses: list[Outcome] = []
    for item in (*claims, *evidence):
        if not isinstance(item, dict):
            return
        status = _outcome_of(item.get("status"))
        if status is None:
            return
        statuses.append(status)
    if not statuses or outcome is None:
        return
    implied = rollup(statuses)
    if implied is not outcome:
        failures.append(
            f"outcome {outcome.value} disagrees with the rollup of its claims "
            f"and evidence ({implied.value})"
        )


def _check_judgment_matches_claims(document: dict, failures: list[str]) -> None:
    """P16's ``judgment.r1``-vs-``Claim.coverage`` correspondence
    (:meth:`assay.verdict.Verdict._check_judgment_matches_claims`), reached
    on the RAW document the same way the other cross-field checks above are
    — reconstruction alone would also catch this (the identical rule lives
    in ``Verdict.__post_init__`` too), so a test exercising this branch
    specifically can stay schema-valid rather than depend on reconstruction.
    Worded DELIBERATELY differently from the model's own two messages (never
    the identical string): a mutation test proved that an identical wording
    makes the raw check's own failure indistinguishable from reconstruction
    independently catching the same defect, which would make "is this raw
    check even reached" untestable by message content alone.

    **P19/A-148 widens this to R2 and R3**, worded differently again from
    :meth:`assay.verdict.Verdict._check_judgment_matches_claims`'s own R2/R3
    messages for the identical reason, plus the one check no schema and no
    reconstruction alone can express as cleanly on the raw document: every
    operator/mechanism a claim's payload NAMES must be one the recorded
    policy actually declared.
    """
    claims = document.get("claims")
    if not isinstance(claims, list):
        return
    judgment = document.get("judgment")

    r1_claim = _raw_claim(claims, "R1")
    r1_judged = r1_claim is not None and "coverage" in r1_claim
    # wave-1 §6/A-264: R1 records its policy whenever R1 was ATTEMPTED, one
    # case wider than "rendered a payload" -- the closed set of exactly two
    # payload-free terminals, mirroring the R2 widening for
    # MUTATION_UNSUPPORTED immediately below. Worded from the raw document
    # rather than reusing the model's own phrasing, for the reason this
    # function's docstring already gives.
    r1_attempted = r1_judged or (
        r1_claim is not None
        and r1_claim.get("reason_code")
        in ("BRANCH_UNAVAILABLE", "TARGET_NOT_MEASURED")
    )
    judgment_r1_present = isinstance(judgment, dict) and "r1" in judgment
    _raw_policy_iff_attempted(
        judgment_r1_present,
        r1_attempted,
        orphan=(
            "judgment.r1 is declared without a corresponding R1 coverage "
            "claim or BRANCH_UNAVAILABLE/TARGET_NOT_MEASURED terminal"
        ),
        missing=(
            "an R1 coverage claim or BRANCH_UNAVAILABLE/TARGET_NOT_MEASURED "
            "terminal is declared without a corresponding judgment.r1"
        ),
        failures=failures,
    )

    r2_claim = _raw_claim(claims, "R2")
    r2_judged = r2_claim is not None and "mutation" in r2_claim
    # P21/A-183: the unsupported-capability terminal ALSO resolved and applied
    # the policy, so it records one. Worded from the raw document rather than
    # reusing the model's own phrasing, for the reason this function's
    # docstring already gives.
    r2_attempted = r2_judged or (
        r2_claim is not None
        and r2_claim.get("reason_code") == "MUTATION_UNSUPPORTED"
    )
    judgment_r2 = judgment.get("r2") if isinstance(judgment, dict) else None
    judgment_r2_present = isinstance(judgment, dict) and "r2" in judgment
    _raw_policy_iff_attempted(
        judgment_r2_present,
        r2_attempted,
        orphan=(
            "judgment.r2 is declared without a corresponding R2 mutation claim "
            "or unsupported-capability terminal"
        ),
        missing=(
            "an R2 mutation claim or unsupported-capability terminal is "
            "declared without a corresponding judgment.r2"
        ),
        failures=failures,
    )
    if r2_judged and judgment_r2_present and isinstance(judgment_r2, dict):
        mutation = r2_claim.get("mutation")
        operators = judgment_r2.get("operators")
        if isinstance(mutation, dict) and isinstance(operators, list):
            observed: set = set()
            # (P21 phase-2 review) `killed` belongs in this sweep exactly as
            # it does in the model's own (A-180): under v3 it was a bare
            # count, so a killed mutant produced by an operator the lane
            # never selected was structurally unobservable, and closing that
            # is this package's own work item 3. Omitting it here left the
            # single largest bucket with only ONE witness -- the producer
            # model reached through reconstruction -- which is precisely the
            # independence A-182 assigns to model AND raw verifier
            # separately.
            # (P33/A-228) `equivalent` joins the sweep for the identical
            # reason `killed` did: a bucket this loop does not visit is a
            # bucket in which an operator the policy never selected is
            # structurally unobservable to the raw layer, leaving the model
            # as its only witness -- which is precisely the independence
            # A-182 assigns to model AND raw verifier separately.
            for _bucket_name, entry in _mutant_entries(mutation):
                if isinstance(entry.get("operator"), str):
                    observed.add(entry["operator"])
            unknown_operators = sorted(observed - set(operators))
            if unknown_operators:
                failures.append(
                    f"the R2 mutation payload names operator(s) "
                    f"{unknown_operators} that judgment.r2.operators "
                    f"{operators} never declared"
                )

    if isinstance(judgment, dict):
        _check_resolved_language_owns_every_operator(document, judgment, failures)
        _check_base_matches_the_tiers_present(judgment, failures)
    if isinstance(judgment_r2, dict) and r2_judged:
        _check_equivalence_pairing(r2_claim, judgment_r2, failures)
        _check_kill_attribution(r2_claim, judgment_r2, failures)

    r3_claim = _raw_claim(claims, "R3")
    r3_judged = r3_claim is not None and "canary" in r3_claim
    judgment_r3 = judgment.get("r3") if isinstance(judgment, dict) else None
    judgment_r3_present = isinstance(judgment, dict) and "r3" in judgment
    _raw_policy_iff_attempted(
        judgment_r3_present,
        r3_judged,
        orphan="judgment.r3 is declared without a corresponding R3 canary claim",
        missing=(
            "an R3 canary claim is declared without a corresponding judgment.r3"
        ),
        failures=failures,
    )
    if r3_judged and judgment_r3_present and isinstance(judgment_r3, dict):
        canary = r3_claim.get("canary")
        if isinstance(canary, dict):
            observed_mechanism = canary.get("mechanism")
            declared_mechanism = judgment_r3.get("mechanism")
            if observed_mechanism != declared_mechanism:
                failures.append(
                    f"the R3 canary payload's mechanism "
                    f"{observed_mechanism!r} does not match "
                    f"judgment.r3.mechanism {declared_mechanism!r}"
                )
            # P21/A-152/A-O18: the half schema v3 could not witness at all,
            # which is why that migration existed. Both sides are normalized
            # by their own grammar, so this equality is over one spelling.
            # B007/A-432 (schema v10) generalises it from one equality to a
            # PAIRWISE, IN-ORDER one over the whole array: attempt i is the
            # record of target i. A shorter list would let a lane declare
            # probes it never recorded; a reordered one would let a surviving
            # probe be reported under a caught probe's name.
            attempts = canary.get("attempts")
            observed_targets = (
                [
                    item.get("target")
                    for item in attempts
                    if isinstance(item, dict)
                ]
                if isinstance(attempts, list)
                else None
            )
            declared_targets = judgment_r3.get("targets")
            if observed_targets != declared_targets:
                failures.append(
                    f"the R3 canary payload recorded attempts for "
                    f"{observed_targets!r} while judgment.r3.targets declares "
                    f"{declared_targets!r}; the recorded canary answers for "
                    f"different files, or in a different order, than the "
                    f"policy asked about"
                )


def _mutant_entries(mutation: Any) -> list[tuple[str, dict]]:
    """Every ``(bucket_name, entry)`` pair in a raw mutation payload.

    One helper rather than five open-coded loops, for A-228's own reason: a
    bucket that reaches some of the layers that constrain the others and not
    the rest is precisely how the fifth bucket's constraints went missing the
    first time.
    """
    if not isinstance(mutation, dict):
        return []
    pairs: list[tuple[str, dict]] = []
    for name in MUTATION_BUCKETS:
        entries = mutation.get(name)
        if not isinstance(entries, list):
            continue
        pairs.extend((name, entry) for entry in entries if isinstance(entry, dict))
    return pairs


def _check_resolved_language_owns_every_operator(
    document: dict, judgment: dict, failures: list[str]
) -> None:
    """(P33/V5-2, invariant 1) every operator's prefix equals
    ``judgment.resolved.language``, on the RAW document.

    The schema closes each language's vocabulary but cannot relate one field
    to another (no ``$data`` in draft 2020-12), so on its own it accepts a
    Python lane recording a complete set of SQL operators. Worded
    deliberately differently from the model's own two messages, the
    convention this module has followed since P16: identical wording would
    make the raw check's failure indistinguishable from reconstruction
    catching the same defect, and "is this raw branch even reached" would
    stop being testable by message content.
    """
    resolved = judgment.get("resolved")
    if not isinstance(resolved, dict):
        return
    language = resolved.get("language")
    if not isinstance(language, str):
        return
    r2 = judgment.get("r2")
    # (B046, schema v9) The PRODUCER decides which of two exact rules applies,
    # and this is the RAW half of the fork the model states independently in
    # `Verdict._check_operator_language_agrees`. Before v9 there was one rule;
    # applying it unchanged would refuse every ingested mutant, because
    # `operator_language("stryker:X")` answers `"stryker"` -- a NAMESPACE assay
    # owns, never a language, and no language is named `stryker`.
    #
    # The ingested branch is not merely "skip the check": it is the exact
    # mirror. A native document naming an INGESTED operator is refused just as
    # firmly as an ingested one naming a native operator, so neither producer
    # can borrow the other's vocabulary.
    #
    # The fork is taken on the VALIDATED producer (fix round 1). A bare
    # `== "ingested"` treated every other spelling as native and skipped the
    # ingested rules entirely; here an unrecognised producer takes NEITHER
    # branch, because there is no honest rule to apply to a producer this
    # layer does not recognise. `_check_r2_producer_vocabulary` is what says
    # so out loud.
    if isinstance(r2, dict) and _validated_r2_producer(r2) is None:
        return
    ingested = _validated_r2_producer(r2) == "ingested"
    declared = r2.get("operators") if isinstance(r2, dict) else None
    if isinstance(declared, list):
        # `operators` is FORBIDDEN on an ingested document (A-360) and the
        # schema already refuses it there, so this branch is native-only in
        # practice; the guard keeps that true rather than assuming it.
        foreign = sorted(
            {
                operator
                for operator in declared
                if isinstance(operator, str)
                and not is_ingested_operator(operator)
                and operator_language(operator) != language
            }
        )
        if foreign:
            failures.append(
                f"judgment.r2.operators declares {foreign}, whose language "
                f"prefix is not the resolved language {language!r} recorded in "
                f"judgment.resolved"
            )
    claims = document.get("claims")
    if not isinstance(claims, list):
        return
    r2_claim = _raw_claim(claims, "R2")
    operators = [
        entry["operator"]
        for _, entry in _mutant_entries(_mutation_of(r2_claim))
        if isinstance(entry.get("operator"), str)
    ]
    if ingested:
        native = sorted(
            {
                operator
                for operator in operators
                if not is_ingested_operator(operator)
            }
        )
        if native:
            failures.append(
                f"the R2 mutation payload records mutants produced by "
                f"{native} while judgment.r2.producer is 'ingested'; an "
                f"ingested run reports the foreign tool's own namespaced "
                f"mutator names, and assay's native catalogue names a "
                f"catalogue that run never used"
            )
        return
    applied = sorted(
        {
            operator
            for operator in operators
            if is_ingested_operator(operator)
            or operator_language(operator) != language
        }
    )
    if applied:
        failures.append(
            f"the R2 mutation payload records mutants produced by {applied} "
            f"while judgment.resolved.language is {language!r}; a run cannot "
            f"apply a catalogue belonging to another language"
        )


def _check_ingested_r2_agrees_with_its_payload(
    document: dict, failures: list[str]
) -> None:
    """(B046, FOURTH re-derivation added by B070/v11) Re-derive an INGESTED
    ``judgment.r2``'s derived facts from the R2 mutation payload, at the RAW
    layer.

    **This closes a real hole rather than adding belt-and-braces.** Before
    B046 the raw layer said NOTHING about an ingested document: every existing
    R2 check in this module is guarded by an ``isinstance`` test on
    ``judgment.r2.operators`` or by the resolved-language rule, and on an
    ingested document ``operators`` is absent by contract (A-360) -- so those
    checks SKIP rather than pass. A skipped check and a satisfied one look
    identical from a green bar, and an ingested document was reaching the
    reconstruction stage having been checked by nothing at all.

    Four independent re-derivations, each from the payload alone:

    1. every ``survived_uncovered`` position is a position the ``survived``
       bucket actually records. An entry that is not describes a mutant the
       document does not contain -- which is how a report could claim to have
       surfaced untested lines it never had;
    2. no ``lines_without_candidates`` position is a line a recorded mutant
       starts on. The field means "the tool produced NO mutant here", and a
       line with a mutant on it contradicts that in the same document;
    3. ``survived_uncovered`` is a SUBSET of ``survived``, never of the whole
       payload: a ``NoCoverage`` mutant maps to ``survived`` and to nothing
       else, so an entry matching a killed mutant's position would be
       laundering a kill into the worst-survivor list;
    4. **(B070/v11) ``discarded`` is re-derived against the payload in three
       ways at once**, now that it lists the mutants instead of counting
       them. Its entries are ascending and unique by mutant identity; their
       identities are DISJOINT from all five buckets (a discarded mutant was
       never run, so it cannot also have an outcome); no entry's LINE appears
       in ``lines_without_candidates`` (the tool DID produce a candidate
       there, it merely produced an invalid one); and the FIFTH-DISPOSITION
       arithmetic ``candidate_count - total == len(discarded)`` holds, because
       every candidate the report listed was either attempted -- and is in a
       bucket -- or discarded, and is listed here.

    **The arithmetic is the load-bearing one, and it is a re-derivation, not
    a bound.** Through schema v10 this field was an integer count and was
    DECLARED, NOT VERIFIED by ruling (B051/DA-D4/DA-R26): a discarded mutant
    was outside the document it would have to be derived from, ``9999`` on a
    real 109-mutant document verified clean (A-437), and every upper bound
    that caught that (``discarded <= total``, ``<= candidate_count``) equally
    refused the honest high-discard report the field exists to surface --
    which is exactly why DA-R26 rejected one. Listing the mutants supplies
    the missing quantity: an inflated list no longer agrees with the payload
    beside it and refuses BY NAME, while a truthful report with 900 discarded
    mutants and 905 candidates passes, because 905 - 5 IS 900.

    **What this function still does NOT check, stated so a green bar cannot
    be misread.** The UN-LISTED half: a tool that drops candidates before
    reporting them at all emits a document indistinguishable from one that
    never generated them. Nothing in any artifact assay receives witnesses
    that, so it stays in A-230a's declared-by-artifact tier -- the same tier
    ``producer_tool`` sits in. Note also what is NOT at stake either way:
    ``discarded`` never enters the ``Mutation`` buckets, so the mutation
    score's denominator is unaffected by construction (DA-R23) and no value
    of this field can manufacture a green.

    The MUTATION SCORE itself (``killed / (killed + survived)``) is re-derived
    by :func:`_check_r2_rederivation` through
    :func:`assay.mutation.judge_mutation`, which an ingested claim goes
    through unchanged (A-379) -- so the status of an ingested R2 claim is
    checkable from its buckets with no external policy input, exactly as a
    native one's is. That is why this function does not re-derive it a second
    time: one owner, not two that could disagree.
    """
    judgment = document.get("judgment")
    if not isinstance(judgment, dict):
        return
    r2 = judgment.get("r2")
    # The VALIDATED producer (fix round 1): an unrecognised spelling routed
    # here too, and skipped every re-derivation below in exactly the silence
    # this function was written to end.
    if _validated_r2_producer(r2) != "ingested":
        return
    assert isinstance(r2, dict)

    claims = document.get("claims")
    r2_claim = _raw_claim(claims, "R2") if isinstance(claims, list) else None
    payload = _mutation_of(r2_claim)
    if payload is None:
        failures.append(
            "judgment.r2 records producer 'ingested' but the R2 claim carries "
            "no mutation payload; the ingested facts beside it describe a "
            "payload that is not in this document"
        )
        return

    survived: set[tuple[str, int]] = set()
    every: set[tuple[str, int]] = set()
    # B070/v11: the bucketed IDENTITIES, for the disjointness re-derivation.
    # Built from the raw entries here rather than from the reconstructed model
    # for this module's whole reason for existing: the raw layer must be able
    # to refuse a document with no help from the model layer.
    bucketed_identities: set[tuple] = set()
    for bucket, entry in _mutant_entries(payload):
        path = entry.get("path")
        lineno = entry.get("lineno")
        if not isinstance(path, str) or not isinstance(lineno, int):
            continue
        every.add((path, lineno))
        identity = _raw_mutant_identity(entry)
        if identity is not None:
            bucketed_identities.add(identity)
        if bucket == "survived":
            survived.add((path, lineno))

    for label, expected, message in (
        (
            "survived_uncovered",
            survived,
            "is not a position the payload's own 'survived' bucket records; a "
            "NoCoverage mutant maps to 'survived' and to nothing else, so this "
            "entry describes a mutant this document does not contain",
        ),
    ):
        positions = r2.get(label)
        if not isinstance(positions, list):
            failures.append(
                f"judgment.r2.{label} is required on an ingested judgment "
                f"(possibly empty) and is absent or not an array"
            )
            continue
        _positions_are_ascending(positions, f"judgment.r2.{label}", failures)
        for position in positions:
            if not isinstance(position, dict):
                continue
            pair = (position.get("path"), position.get("lineno"))
            if not isinstance(pair[0], str) or not isinstance(pair[1], int):
                continue
            if pair not in expected:
                failures.append(
                    f"judgment.r2.{label} names {pair[0]}:{pair[1]}, which "
                    f"{message}"
                )

    without = r2.get("lines_without_candidates")
    if not isinstance(without, list):
        failures.append(
            "judgment.r2.lines_without_candidates is required on an ingested "
            "judgment (possibly empty) and is absent or not an array"
        )
    else:
        _positions_are_ascending(
            without, "judgment.r2.lines_without_candidates", failures
        )
        for position in without:
            if not isinstance(position, dict):
                continue
            pair = (position.get("path"), position.get("lineno"))
            if not isinstance(pair[0], str) or not isinstance(pair[1], int):
                continue
            if pair in every:
                failures.append(
                    f"judgment.r2.lines_without_candidates names "
                    f"{pair[0]}:{pair[1]}, but the R2 payload records a mutant "
                    f"starting on that exact line; a line cannot both have no "
                    f"candidate and carry one"
                )

    # B070/v11: the FOURTH re-derivation. See the docstring for why the three
    # statements below are a difference this function can take and an upper
    # bound is not.
    discarded = r2.get("discarded")
    if not isinstance(discarded, list):
        failures.append(
            f"judgment.r2.discarded is required on an ingested judgment "
            f"(possibly empty) and must be an ARRAY of the mutants the report "
            f"marked CompileError/RuntimeError, got {discarded!r}. Through "
            f"schema v10 it was an integer count; a count has nothing in the "
            f"document to be a difference of, which is why it could never be "
            f"verified (B051/B070)"
        )
    else:
        _mutant_identities_are_ascending(
            discarded, "judgment.r2.discarded", failures
        )
        for entry in discarded:
            if not isinstance(entry, dict):
                continue
            reason = entry.get("discard_reason")
            if reason not in DISCARD_REASONS:
                failures.append(
                    f"judgment.r2.discarded entry {entry.get('path')} has "
                    f"discard_reason {reason!r}, expected one of "
                    f"{list(DISCARD_REASONS)}"
                )
        barren = {
            (position.get("path"), position.get("lineno"))
            for position in (without if isinstance(without, list) else [])
            if isinstance(position, dict)
        }
        for entry in discarded:
            if not isinstance(entry, dict):
                continue
            identity = _raw_mutant_identity(entry)
            if identity is not None and identity in bucketed_identities:
                failures.append(
                    f"judgment.r2.discarded names {entry.get('path')}"
                    f":{entry.get('lineno')} ({entry.get('operator')}), which "
                    f"the R2 payload also records in one of its five buckets; "
                    f"a discarded mutant was never run, so it cannot also have "
                    f"an outcome"
                )
            pair = (entry.get("path"), entry.get("lineno"))
            if pair in barren:
                failures.append(
                    f"judgment.r2.lines_without_candidates names {pair[0]}"
                    f":{pair[1]}, but judgment.r2.discarded records a mutant "
                    f"starting on that exact line; the tool DID produce a "
                    f"candidate there, it merely produced an invalid one"
                )
        total = payload.get("total")
        candidate_count = payload.get("candidate_count")
        if _is_int(total) and _is_int(candidate_count):
            residual = candidate_count - total
            if residual != len(discarded):
                failures.append(
                    f"judgment.r2.discarded lists {len(discarded)} mutant(s), "
                    f"but the R2 payload records {candidate_count} candidate(s) "
                    f"against {total} attempted -- a residual of {residual}. "
                    f"Every candidate the ingested report listed was either "
                    f"attempted (and is in one of the five buckets) or "
                    f"discarded (and is listed here), so these two numbers are "
                    f"the same number written twice"
                )

    tool = r2.get("producer_tool")
    if not isinstance(tool, dict):
        failures.append(
            "judgment.r2 records producer 'ingested' with no producer_tool; a "
            "verdict resting on a foreign tool's word must name the tool "
            "(A-230a/A-361 -- declared by artifact, and said so)"
        )


#: (B245, schema v20) The literals the raw verifier compares, TRANSCRIBED and
#: never imported from the model's vocabulary (the independence every closed
#: vocabulary in this module keeps): the unobserved producer version, the
#: cargo-mutants producer name, the argv placeholder and the full-OID grammar.
_UNOBSERVED_PRODUCER_VERSION = "unobserved"
_CARGO_MUTANTS_TOOL = "cargo-mutants"
_CARGO_MUTANTS_REPORT_SCHEMA = "outcomes.json"
_CHANGED_LINES_MODE = "changed_lines"
_CHANGED_DIFF_PLACEHOLDER = "{assay.changed_diff}"
_COMMIT_OID_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_CHANGED_DIFF_KEYS = {"base_rev", "head_rev", "relative_to", "sha256", "bytes"}


def _check_v20_r2_fields(document: dict, failures: list[str]) -> None:
    """(B245, schema v20) Independently re-state the `report_absent` and
    `changed_diff` rules of ``judgment.r2`` at the raw layer.

    * Both keys are ingested-only.
    * `report_absent` is the boolean `true` (omitted, never false), pairs with
      the producer version literal `unobserved` in both directions, needs the
      producer `cargo-mutants` / report schema `outcomes.json` (Q1), and needs
      an `INCONCLUSIVE/NO_MUTANTS` R2 claim whose payload has `total == 0` and
      `candidate_count == 0`.
    * `changed_diff` is required iff `argv_declared` holds the whole
      placeholder token, the ingested producer is cargo-mutants and the R2
      scope is `changed_lines`, forbidden otherwise; when present its shapes are checked, `base_rev` equals
      `judgment.resolved.base` and `head_rev` equals the verdict commit. The
      digest cannot be recomputed from the document alone.
    """
    judgment = document.get("judgment")
    r2 = judgment.get("r2") if isinstance(judgment, dict) else None
    producer = _validated_r2_producer(r2)
    if producer is None:
        return
    assert isinstance(r2, dict)
    if producer != "ingested":
        for key in ("report_absent", "changed_diff"):
            if key in r2:
                failures.append(
                    f"judgment.r2.{key} is legal only under producer 'ingested'"
                )
        return
    tool = r2.get("producer_tool")
    tool = tool if isinstance(tool, dict) else {}
    unobserved = tool.get("version") == _UNOBSERVED_PRODUCER_VERSION
    absent = r2.get("report_absent")
    if "report_absent" in r2 and absent is not True:
        failures.append(
            "judgment.r2.report_absent must be the boolean true when present "
            "(omitted, never false)"
        )
    if absent is True and not unobserved:
        failures.append(
            "judgment.r2.report_absent is true but producer_tool.version is "
            f"not {_UNOBSERVED_PRODUCER_VERSION!r}"
        )
    if unobserved and absent is not True:
        failures.append(
            f"judgment.r2.producer_tool.version {_UNOBSERVED_PRODUCER_VERSION!r} "
            "is legal only with report_absent true"
        )
    if absent is True:
        if (
            tool.get("name") != _CARGO_MUTANTS_TOOL
            or tool.get("report_schema_version") != _CARGO_MUTANTS_REPORT_SCHEMA
        ):
            failures.append(
                "judgment.r2.report_absent is true but producer_tool is not "
                f"{_CARGO_MUTANTS_TOOL} with report_schema_version "
                f"{_CARGO_MUTANTS_REPORT_SCHEMA!r}: only a cargo-mutants run "
                "writes no report for an empty diff"
            )
        claims = document.get("claims")
        claim = _raw_claim(claims, "R2") if isinstance(claims, list) else None
        payload = _mutation_of(claim)
        if (
            not isinstance(claim, dict)
            or not isinstance(payload, dict)
            or claim.get("status") != "INCONCLUSIVE"
            or claim.get("reason_code") != "NO_MUTANTS"
        ):
            failures.append(
                "judgment.r2.report_absent is true but the R2 claim is not "
                "INCONCLUSIVE/NO_MUTANTS with a mutation payload"
            )
        elif payload.get("total") != 0 or payload.get("candidate_count") != 0:
            failures.append(
                "judgment.r2.report_absent is true but the R2 payload records "
                f"total {payload.get('total')!r} and candidate_count "
                f"{payload.get('candidate_count')!r}; an absent report lists "
                "no candidate"
            )
    argv = document.get("argv_declared")
    expected = (
        isinstance(argv, list)
        and _CHANGED_DIFF_PLACEHOLDER in argv
        and tool.get("name") == _CARGO_MUTANTS_TOOL
        and r2.get("mode", _CHANGED_LINES_MODE) == _CHANGED_LINES_MODE
    )
    diff = r2.get("changed_diff")
    if expected and "changed_diff" not in r2:
        failures.append(
            "judgment.r2.changed_diff is required: argv_declared holds "
            f"{_CHANGED_DIFF_PLACEHOLDER}, the ingested producer is "
            f"{_CARGO_MUTANTS_TOOL} and the lane is in {_CHANGED_LINES_MODE} mode"
        )
    if "changed_diff" not in r2:
        return
    if not expected:
        failures.append(
            "judgment.r2.changed_diff is forbidden unless argv_declared holds "
            f"{_CHANGED_DIFF_PLACEHOLDER}, the ingested producer is "
            f"{_CARGO_MUTANTS_TOOL} and the lane is in {_CHANGED_LINES_MODE} mode"
        )
    if not isinstance(diff, dict) or set(diff) != _CHANGED_DIFF_KEYS:
        failures.append(
            "judgment.r2.changed_diff must be an object with exactly "
            f"{sorted(_CHANGED_DIFF_KEYS)}"
        )
        return
    for name in ("base_rev", "head_rev"):
        value = diff[name]
        if not isinstance(value, str) or not _COMMIT_OID_PATTERN.fullmatch(value):
            failures.append(
                f"judgment.r2.changed_diff.{name} must be a full lowercase hex "
                f"commit OID, got {value!r}"
            )
    relative = diff["relative_to"]
    if relative != "." and (
        not _is_text(relative)
        or "\\" in relative
        or "\x00" in relative
        or relative.startswith("/")
        or any(part in ("", ".", "..") for part in relative.split("/"))
    ):
        failures.append(
            "judgment.r2.changed_diff.relative_to must be '.' or a normalized "
            f"relative forward-slash path, got {relative!r}"
        )
    if not _is_sha256_digest(diff["sha256"]):
        failures.append(
            "judgment.r2.changed_diff.sha256 must be 64 lowercase hex characters"
        )
    if not _is_int(diff["bytes"]) or diff["bytes"] < 0:
        failures.append(
            "judgment.r2.changed_diff.bytes must be a non-negative integer"
        )
    resolved = judgment.get("resolved") if isinstance(judgment, dict) else None
    base = resolved.get("base") if isinstance(resolved, dict) else None
    if isinstance(base, str) and diff["base_rev"] != base:
        failures.append(
            f"judgment.r2.changed_diff.base_rev {diff['base_rev']!r} differs "
            f"from judgment.resolved.base {base!r}"
        )
    if diff["head_rev"] != document.get("commit"):
        failures.append(
            f"judgment.r2.changed_diff.head_rev {diff['head_rev']!r} differs "
            f"from the verdict commit {document.get('commit')!r}"
        )


def _check_base_matches_the_tiers_present(judgment: dict, failures: list[str]) -> None:
    """(P33/A-223a/A-227, widened by wave-1 §6/A-260, CORRECTED by
    B033/A-325, COMPLETED by B035/A-329) ``judgment.resolved.base`` is
    required when the lane's own mode -- witnessed by ``r1`` if present, else
    by ``r2`` -- is ``"changed_lines"``, forbidden when it is
    ``"whole_target"``, and forbidden when neither tier is present at all.

    The old rule made ``r2`` alone force a base. That was false as soon as
    ``whole_file_r2`` shipped: ``mode`` is a LANE-level scope, so a
    whole-target R2 mutates whole declared files and reads no comparison
    commit, exactly as a whole-target R1 does. Under the old rule an honest
    whole-target R2 artifact could not be produced at all -- the producer
    had to record a base nothing compared against.

    **B035/A-329, at schema v8:** the exemption A-325 had to carve out for an
    ``r1``-absent document is GONE. ``judgment.r2.mode`` now witnesses the
    lane's scope whenever ``r1`` does not, so both halves are enforceable for
    every shape -- including the ``R0,R2`` one this rule most needed and
    least covered (every SQL lane; dstdns's ``cw2b_schema`` by name). Where
    both tiers are present their modes must agree, since one judgment records
    one lane scope; a document holding two would make "the lane's mode"
    ambiguous, and an ambiguous premise cannot carry the rule below.

    The producer cannot reach the forbidden half for an ordinary
    ``changed_lines`` lane -- A-062 refuses ``judge.base`` on an ``R0,R3``
    lane as inert config, and the loader does the same for every whole-target
    lane -- but this verifier exists for FOREIGN documents, which is exactly
    the population that can.
    """
    resolved = judgment.get("resolved")
    if not isinstance(resolved, dict):
        return
    r1 = judgment.get("r1")
    r2 = judgment.get("r2")
    has_base = "base" in resolved
    if isinstance(r1, dict) and isinstance(r2, dict):
        if r1.get("mode") != r2.get("mode"):
            failures.append(
                f"judgment.r1 declares mode {r1.get('mode')!r} while "
                f"judgment.r2 declares {r2.get('mode')!r}; one judgment "
                f"records one lane's scope and both tiers judge under it"
            )
        if r1.get("targets") != r2.get("targets"):
            failures.append(
                "judgment.r1 and judgment.r2 declare different target sets, "
                "though both name the DECLARED targets of the same lane"
            )
    witness = r1 if isinstance(r1, dict) else r2
    if not isinstance(witness, dict):
        if has_base:
            failures.append(
                "judgment.resolved records a base although judgment carries "
                "neither r1 nor r2; no tier present here reads a comparison "
                "commit"
            )
        return
    which = "r1" if witness is r1 else "r2"
    if witness.get("mode") == "changed_lines" and not has_base:
        failures.append(
            f"judgment.resolved omits base while judgment records {which} in "
            f"changed-line mode, which judges a diff against a resolved "
            f"comparison commit"
        )
    if witness.get("mode") == "whole_target" and has_base:
        failures.append(
            f"judgment.resolved records a base although judgment records "
            f"{which} in whole-target mode; whole-target scope replaces the "
            f"diff at every tier, so no tier here reads a comparison commit"
        )


def _check_equivalence_pairing(
    claim: dict, judgment_r2: dict, failures: list[str]
) -> None:
    """(P33/V5-3, invariant 2) equivalent entries require a declared
    ``equivalence_artifact``.

    Equivalence is established by byte comparison of that artifact against
    the baseline run's, so with none declared the claim was inferred from
    something else -- and "inferred from something else" is the whole thing
    A-209's both-present-or-both-absent pattern refuses.
    """
    mutation = _mutation_of(claim)
    if not isinstance(mutation, dict):
        return
    equivalent = mutation.get("equivalent")
    if not isinstance(equivalent, list) or not equivalent:
        return
    artifact = judgment_r2.get("equivalence_artifact")
    ledger = judgment_r2.get("equivalence_ledger")
    if artifact is not None and ledger is not None:
        failures.append(
            "judgment.r2 declares both equivalence_artifact and equivalence_ledger"
        )
    if artifact is None and ledger is None:
        failures.append(
            f"the R2 payload claims {len(equivalent)} provably-inert mutant(s) "
            f"while judgment.r2 declares no equivalence proof source to have "
            f"compared them against"
        )


def _check_kill_attribution(
    claim: dict, judgment_r2: dict, failures: list[str]
) -> None:
    """(P33/V5-4, invariant 4) attribution consistency, one clause at a time.

    Three separate failures rather than one, because they are three separate
    defects: an attribution whose declared source is missing, an attributed
    run that left some kill unexplained, and an unattributed run carrying a
    signal it could not have observed. A single collapsed diagnostic would
    make a document violating two of them look like it violated one.
    """
    attribution = judgment_r2.get("kill_attribution")
    artifact_declared = "kill_signal_artifact" in judgment_r2
    if attribution == "declared" and not artifact_declared:
        failures.append(
            "judgment.r2 claims attributed kills but names no "
            "kill_signal_artifact for them to have been read from"
        )
    if attribution == "unattributed" and artifact_declared:
        failures.append(
            "judgment.r2 names a kill_signal_artifact while reporting kills as "
            "unattributed; the attribution value is derived from that field's "
            "presence, so the two cannot disagree"
        )
    mutation = _mutation_of(claim)
    entries = _mutant_entries(mutation)
    if attribution == "declared":
        unexplained = [
            entry.get("path")
            for name, entry in entries
            if name == "killed" and "kill_signal" not in entry
        ]
        if unexplained:
            failures.append(
                f"an attributed R2 run leaves killed mutant(s) in "
                f"{sorted(set(unexplained))} with no kill_signal; attribution "
                f"that covers only some kills is not attribution"
            )
    elif attribution == "unattributed":
        signalled = sorted(
            {name for name, entry in entries if "kill_signal" in entry}
        )
        if signalled:
            failures.append(
                f"an unattributed R2 run records a kill_signal in bucket(s) "
                f"{signalled}; observing an exit status supplies no mechanism "
                f"to name"
            )


def _check_helpers_have_a_judged_claim(document: dict, failures: list[str]) -> None:
    """(P33/V5-5, A-223c/A-227) every ``helpers`` entry requires a
    correspondingly-judged claim.

    Only the OBSERVABLE direction. The converse -- a claim produced with a
    helper requires an entry -- has no readable antecedent in the artifact
    bytes, so implementing it here would be vacuous; P29 owns it (A-282:
    route (i) gives SQL ``external_tools = ()``, so P34 can never witness
    it), with the adapter that makes the state reachable.
    """
    helpers = document.get("helpers")
    if not isinstance(helpers, list):
        return
    if not helpers:
        failures.append(
            "helpers is present but empty; a run that invoked no helper omits "
            "the array rather than recording an empty one"
        )
        return
    claims = document.get("claims")
    claims = claims if isinstance(claims, list) else []
    def judged(rigor: str, payload: str) -> bool:
        return any(
            isinstance(item, dict) and item.get("rigor") == rigor and payload in item
            for item in claims
        )
    r1_judged = judged("R1", "coverage")
    r2_judged = judged("R2", "mutation")
    needs = {
        "statement-positions": r1_judged,
        "mutation-sites": r2_judged,
        "executable-code": r1_judged or r2_judged,
    }
    for helper in helpers:
        if not isinstance(helper, dict):
            continue
        role = helper.get("role")
        if role in needs and not needs[role]:
            failures.append(
                f"a helper with role {role!r} is recorded, but no claim in this "
                f"verdict carries the payload such a helper would have produced"
            )


def _check_a_judged_status_carries_its_own_payload(document: dict, failures: list[str]) -> None:
    """(A-251) A judged status must carry the payload it was judged FROM.

    The converse of :func:`_check_mutation_payload_shapes`' first rule: that
    forbids a payload where nothing was measured, this forbids a judged status
    where no payload was measured. Deleting a payload -- rather than
    contradicting it -- makes every re-derivation below return with nothing to
    judge while the rollup still agrees, so a ``PASS`` backed by no evidence at
    all was accepted. That is the strongest form of the lie P16 exists to catch,
    and it is the *gate-defeating* direction.

    Mirrors :meth:`assay.verdict.Claim.
    _check_a_judged_status_carries_its_own_payload` and
    ``verdict._MUTATION_ONLY_REASON_CODES`` VERBATIM -- transcribed as a table
    rather than hand-picked, because scope is exactly what the first attempt at
    this got wrong (A-240 refused an overbroad branch set and drew the wrong
    conclusion from the breakage). Two shapes must stay LEGAL and are not
    listed:

    * a payload-free R2 **FAIL** -- A-116's own truthful propagation, the R2
      claim reusing a failed baseline's ``(outcome, reason_code)`` verbatim;
    * a payload-free R1/R2/R3 ``ERROR``/``NO_MEASUREMENT``/``BUDGET_EXCEEDED``
      -- those describe the machinery failing to produce a result at all, not a
      judgement of one.

    Worded differently from both the model's messages and the schema's, for the
    reason P16 recorded: identical wording makes "is this raw branch even
    reached" untestable by message content alone.
    """
    claims = document.get("claims")
    if not isinstance(claims, list):
        return
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        rigor = claim.get("rigor")
        status = claim.get("status")
        for level, payload, judged in _JUDGED_STATUS_REQUIRES_PAYLOAD:
            if rigor == level and status in judged and payload not in claim:
                failures.append(
                    f"the {level} claim reports {status} with no {payload} "
                    f"payload; that status is a judgement OF one, so nothing "
                    f"but its own producer could re-derive it"
                )
        if rigor == "R2" and "mutation" not in claim:
            reason = claim.get("reason_code")
            if reason in _MUTATION_ONLY_REASON_CODE_NAMES:
                failures.append(
                    f"the R2 claim reports {reason} with no mutation payload; "
                    f"that reason code is read off the mutation buckets and "
                    f"nowhere else, so a run that never got as far as mutants "
                    f"could not have produced it"
                )


def _check_interval_is_ordered(document: dict, failures: list[str]) -> None:
    """(P21/A-182, work item 7) ``ended >= started`` on the RAW document.

    Parsed as offset-aware INSTANTS, never compared as strings: the
    canonical combined artifact runs ``12:00+01:00`` -> ``11:01+00:00``,
    which is a valid one-minute window whose lexical order is backwards, so
    a string comparison would reject a correct artifact. Draft 2020-12 has
    no ``$data`` and therefore cannot express this at all -- the schema is
    deliberately not credited with it, and this check plus the model's own
    are the only two places it exists.
    """
    started_raw = document.get("started")
    ended_raw = document.get("ended")
    if not isinstance(started_raw, str) or not isinstance(ended_raw, str):
        return
    moments: dict[str, datetime] = {}
    for name, value in (("started", started_raw), ("ended", ended_raw)):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            failures.append(f"{name} {value!r} is not a parseable timestamp")
            continue
        if parsed.tzinfo is None or parsed.tzinfo.utcoffset(parsed) is None:
            failures.append(f"{name} {value!r} has no UTC offset to place it on a timeline")
            continue
        moments[name] = parsed
    if len(moments) == 2 and moments["ended"] < moments["started"]:
        failures.append(
            f"the recorded interval runs backwards: ended {ended_raw!r} is an "
            f"earlier instant than started {started_raw!r} once both offsets "
            f"are applied"
        )


def _mutation_of(claim: Any) -> Any:
    mutation = claim.get("mutation") if isinstance(claim, dict) else None
    if isinstance(mutation, dict) and "hung" not in mutation:
        # (B091/RW-33, P7 A3) `hung` is additive under schema v11 (no v12
        # cut) -- a document produced before this bucket existed omits the
        # key entirely. Every raw check downstream iterates
        # `MUTATION_BUCKETS` uniformly (the sizes/arithmetic check below,
        # `_mutant_entries`, `_check_identities_are_unique`) and must see the
        # same "attempted and empty" shape a native document written AFTER
        # this bucket landed always has -- normalized here, ONCE, at this
        # module's one raw-accessor for the mutation payload, rather than at
        # each of those call sites (A-228's own "reaches some layers and not
        # others" lesson, applied to a MISSING key instead of a new one).
        mutation = {**mutation, "hung": []}
    return mutation


def _check_mutation_payload_shapes(document: dict, failures: list[str]) -> None:
    """(P21/A-163/A-183) the R2 terminal-versus-payload rules, re-derived on
    the RAW document and worded differently from the model's own messages.

    Same reasoning P16 recorded for the ``judgment.r1`` correspondence: a
    mutation test proved that identical wording makes the raw check's own
    failure indistinguishable from reconstruction catching the same defect,
    which would leave "is this raw branch even reached" untestable by
    message content alone.

    Four rules, matching :meth:`assay.verdict.Claim.
    _check_mutation_terminal_correspondence` and
    :meth:`assay.verdict.Verdict._check_mutation_cardinality` in substance
    and in nothing else.
    """
    claims = document.get("claims")
    if not isinstance(claims, list):
        return
    claim = _raw_claim(claims, "R2")
    if claim is None:
        return
    reason = claim.get("reason_code")
    mutation = _mutation_of(claim)

    if reason in ("MUTATION_UNSUPPORTED", "MUTATION_DISCOVERY_FAILED") and mutation is not None:
        failures.append(
            f"the R2 claim reports {reason} yet still attaches a mutation "
            f"payload; that terminal means no candidate set was ever produced"
        )
    if reason == "NO_MUTANTS" and mutation is None:
        failures.append(
            "the R2 claim reports NO_MUTANTS with no mutation payload; a "
            "supported analysis that observed nothing still records its "
            "zero/zero result, and omitting it is indistinguishable from an "
            "adapter that cannot analyse the language at all"
        )
    if not isinstance(mutation, dict):
        return

    total = mutation.get("total")
    candidate_count = mutation.get("candidate_count")
    # P33/A-228: `equivalent` is an ATTEMPTED mutant like any other -- it was
    # built, submitted and run; what it failed to do is change anything. So
    # it counts here, and only the mutation SCORE excludes it.
    buckets = MUTATION_BUCKETS
    sizes = [
        len(mutation[name]) for name in buckets if isinstance(mutation.get(name), list)
    ]
    if len(sizes) == len(buckets) and _is_int(total):
        if total != sum(sizes):
            failures.append(
                f"the R2 mutation payload says {total} attempted mutant(s) but "
                f"lists {sum(sizes)} identity/identities across its five buckets"
            )
    _check_identities_are_unique(mutation, buckets, failures)
    for bucket, entry in _mutant_entries(mutation):
        if "discard_reason" in entry:
            failures.append(
                f"mutation.{bucket} entry {entry.get('path')} carries "
                "discard_reason; that field is legal only on "
                "judgment.r2.discarded entries"
            )

    policy = document.get("judgment")
    policy_r2 = policy.get("r2") if isinstance(policy, dict) else None
    max_mutants = policy_r2.get("max_mutants") if isinstance(policy_r2, dict) else None
    if not _is_int(candidate_count):
        return
    if not _is_int(max_mutants):
        return
    if total == 0 and candidate_count > 0:
        if candidate_count != max_mutants + 1:
            failures.append(
                f"the R2 payload refuses before submission after seeing "
                f"{candidate_count} candidate(s), which is not one more than "
                f"the declared ceiling of {max_mutants}; a refusal that does "
                f"not sit exactly at the cap proves nothing about the cap"
            )
        if reason != "MUTANT_LIMIT_EXCEEDED":
            failures.append(
                f"the R2 payload has the pre-submission refusal shape but the "
                f"claim reports {reason!r} rather than MUTANT_LIMIT_EXCEEDED"
            )
    elif _is_int(total):
        if total > max_mutants:
            failures.append(
                f"the R2 payload attempted {total} mutant(s) against a declared "
                f"ceiling of {max_mutants}; a completed run above the cap means "
                f"the cap bounded nothing"
            )
        # (B070 fix round 1) The NATIVE residual, at the raw layer. `max_mutants`
        # is present only under `producer = "native"` (A-360), and assay's own
        # engine attempts every candidate it observes -- so outside the
        # pre-submission sentinel handled above, these two numbers are equal.
        # Through v10 `Mutation._check_arithmetic` held this for every producer;
        # B070 had to relax it there (an ingested payload legitimately carries a
        # residual), so the raw layer states the native half itself rather than
        # letting the model be its only witness.
        if candidate_count != total:
            failures.append(
                f"the R2 payload observed {candidate_count} candidate(s) and "
                f"attempted {total} under a declared ceiling of {max_mutants}; "
                f"a native run attempts every candidate it observes, and the "
                f"only native shape with an unattempted remainder is the "
                f"pre-submission refusal (zero attempted)"
            )


def _check_b106_mutation_provenance(document: dict, failures: list[str]) -> None:
    """Independently check v13 native candidate identity and scope coverage."""
    claims = document.get("claims")
    if not isinstance(claims, list):
        return
    claim = _raw_claim(claims, "R2")
    mutation = _mutation_of(claim)
    if not isinstance(mutation, dict):
        return
    judgment = document.get("judgment")
    policy = judgment.get("r2") if isinstance(judgment, dict) else None
    producer = policy.get("producer") if isinstance(policy, dict) else None
    if producer not in ("native", "ingested"):
        return
    b106_fields = {
        "candidate_id",
        "source_sha256",
        "mutated_file_sha256",
        "execution",
    }
    native_only_fields = b106_fields | {"evidence", "candidate_error"}
    entries = list(_mutant_entries(mutation))
    if producer == "ingested":
        if "candidate_ids" in mutation:
            failures.append(
                "an ingested mutation payload carries the native candidate inventory"
            )
        for bucket, entry in entries:
            present = sorted(native_only_fields & set(entry))
            if present:
                failures.append(
                    f"ingested mutation.{bucket} entry carries native B106 "
                    f"field(s) {present}"
                )
        return

    total = mutation.get("total")
    candidate_count = mutation.get("candidate_count")
    max_mutants = policy.get("max_mutants")
    reason = claim.get("reason_code") if isinstance(claim, dict) else None
    sentinel = (
        total == 0
        and _is_int(candidate_count)
        and _is_int(max_mutants)
        and candidate_count == max_mutants + 1
        and reason == "MUTANT_LIMIT_EXCEEDED"
    )
    if sentinel:
        if "candidate_ids" in mutation:
            failures.append(
                "a pre-submission mutant-limit sentinel carries candidate_ids "
                "although no candidate scope was submitted"
            )
        return

    inventory = mutation.get("candidate_ids")
    if not isinstance(inventory, list):
        failures.append(
            "a completed native mutation scope requires candidate_ids, "
            "including an empty array"
        )
        inventory = []
    inventory_values: list[str] = []
    for value in inventory:
        if not _is_sha256_digest(value):
            failures.append("mutation.candidate_ids contains a malformed digest")
        elif value in inventory_values:
            failures.append("mutation.candidate_ids contains a duplicate candidate ID")
        else:
            inventory_values.append(value)

    outcome_ids: list[str] = []
    for bucket, entry in entries:
        missing = sorted(b106_fields - set(entry))
        if missing:
            failures.append(
                f"native mutation.{bucket} entry is missing B106 field(s) {missing}"
            )
            continue
        candidate = entry.get("candidate_id")
        source_digest = entry.get("source_sha256")
        mutated_digest = entry.get("mutated_file_sha256")
        if not all(
            _is_sha256_digest(value)
            for value in (candidate, source_digest, mutated_digest)
        ):
            failures.append(
                f"native mutation.{bucket} entry has a malformed B106 digest"
            )
        else:
            outcome_ids.append(candidate)
            try:
                expected = candidate_id_from_fields(
                    path=entry.get("path"),
                    source_sha256=source_digest,
                    start_byte=entry.get("start_byte"),
                    end_byte=entry.get("end_byte"),
                    mutated_file_sha256=mutated_digest,
                    operator=entry.get("operator"),
                )
            except (TypeError, ValueError, AttributeError):
                expected = None
            if candidate != expected:
                failures.append(
                    f"native mutation.{bucket} candidate_id does not match its "
                    "recorded identity inputs"
                )
        cold_policy = (
            policy.get("cold_witness_kills")
            if type(policy.get("cold_witness_kills")) is bool
            else None
        )
        _check_b106_execution(
            bucket,
            entry.get("execution"),
            failures,
            cold_policy=cold_policy,
            ledger_declared=policy.get("equivalence_ledger") is not None,
        )
        _check_v15_evidence(bucket, entry, policy, failures)
        _check_b145_resource_limit_evidence(bucket, entry, failures)
        _check_b162_process_tree_evidence(bucket, entry, failures)

    if len(outcome_ids) != len(set(outcome_ids)):
        failures.append("native mutation outcomes contain a duplicate candidate ID")
    if set(inventory_values) != set(outcome_ids):
        failures.append(
            "native mutation.candidate_ids does not equal the candidate IDs "
            "listed across the outcome buckets"
        )


def _check_b106_execution(
    bucket: str,
    execution: Any,
    failures: list[str],
    *,
    cold_policy: bool | None = None,
    ledger_declared: bool = False,
) -> None:
    if not isinstance(execution, dict):
        failures.append(f"native mutation.{bucket} execution must be an object")
        return
    mode = execution.get("mode")
    if mode == "full":
        if set(execution) - {"mode", "witness"}:
            failures.append(
                f"mutation.{bucket} full execution carries witness-prefix fields"
            )
        if cold_policy is True and bucket == "killed" and "witness" not in execution:
            failures.append("cold-policy full kill requires a failed-call witness")
        if bucket != "killed" and "witness" in execution:
            failures.append(
                f"mutation.{bucket} full execution carries a kill witness"
            )
        if "witness" in execution:
            _check_b106_receipt(execution["witness"], bucket, failures)
        return
    if mode == "witness-cold":
        if set(execution) != {"mode", "witness"}:
            failures.append(
                "witness-cold execution must carry exactly its current witness receipt"
            )
        if bucket != "killed":
            failures.append("only a killed outcome may use witness-cold execution")
        if cold_policy is not True:
            failures.append("witness-cold execution requires cold_witness_kills true")
        _check_b106_receipt(execution.get("witness"), bucket, failures)
        return
    if mode == "ledger":
        if set(execution) != {"mode", "anchor"}:
            failures.append("ledger execution must carry exactly its anchor")
        if bucket != "equivalent":
            failures.append("only an equivalent outcome may use ledger execution")
        if not ledger_declared:
            failures.append("ledger execution requires a declared equivalence ledger")
        anchor = execution.get("anchor")
        try:
            anchor_size = len(anchor.encode("utf-8")) if isinstance(anchor, str) else None
        except UnicodeEncodeError:
            anchor_size = None
        if not isinstance(anchor, str) or not anchor or anchor_size is None or anchor_size > 4096:
            failures.append("ledger execution anchor must be non-empty UTF-8 of at most 4096 bytes")
        return
    if mode != "witness-prefix":
        failures.append(f"mutation.{bucket} has an unknown execution mode")
        return
    required = {
        "mode",
        "witness",
        "prior_verdict_sha256",
        "prior_node_id",
        "current_node_id",
    }
    if set(execution) != required:
        failures.append(
            "witness-prefix execution must carry exactly its prior digest, "
            "prior/current node IDs and current receipt"
        )
    if bucket != "killed":
        failures.append("only a killed outcome may use witness-prefix execution")
    prior_digest = execution.get("prior_verdict_sha256")
    if not _is_sha256_digest(prior_digest):
        failures.append("witness-prefix prior verdict digest is malformed")
    prior_node = execution.get("prior_node_id")
    current_node = execution.get("current_node_id")
    for label, node in (("prior", prior_node), ("current", current_node)):
        if not _is_bounded_node_id(node):
            failures.append(f"witness-prefix {label} node ID is malformed or oversized")
    receipt = execution.get("witness")
    _check_b106_receipt(receipt, bucket, failures)
    if isinstance(receipt, dict) and (
        prior_node != current_node or receipt.get("node_id") != current_node
    ):
        failures.append(
            "witness-prefix prior, current and receipt node IDs must be identical"
        )


def _check_v15_evidence(
    bucket: str, entry: dict[str, Any], policy: dict[str, Any], failures: list[str]
) -> None:
    """Validate v15 per-attempt collection facts without model reconstruction."""
    if "evidence" not in entry:
        if policy.get("cold_witness_kills") is True and bucket == "killed":
            failures.append("cold-witness kill requires collection evidence")
        elif policy.get("cold_witness_kills") is True and bucket == "survived":
            failures.append("cold-witness survivor requires collection evidence")
        return
    raw = entry.get("evidence")
    if not isinstance(raw, dict):
        failures.append(f"native mutation.{bucket} evidence must be an object")
        return
    required = {
        "command", "collection_count", "collection_sha256",
        "hook_fingerprint_sha256", "started_count", "failed_call_index",
    }
    if set(raw) != required:
        failures.append("mutant evidence must carry exactly its six v15 fields")
    if raw.get("command") not in ("r2", "declared"):
        failures.append("mutant evidence command must be 'r2' or 'declared'")
    count = raw.get("collection_count")
    if not _is_int(count) or count < 0:
        failures.append("mutant evidence collection_count must be an integer >= 0")
    for name in ("collection_sha256", "hook_fingerprint_sha256"):
        if not _is_sha256_digest(raw.get(name)):
            failures.append(f"mutant evidence {name} must be a SHA-256 digest")
    started = raw.get("started_count")
    failed_index = raw.get("failed_call_index")
    has_started = started is not None
    has_index = failed_index is not None
    if has_started != has_index:
        failures.append("mutant evidence started_count and failed_call_index must appear together")
    if has_started:
        if not _is_int(started) or started < 1:
            failures.append("mutant evidence started_count must be an integer >= 1")
        if not _is_int(failed_index):
            failures.append("mutant evidence failed_call_index must be an integer")
        if raw.get("command") != "r2":
            failures.append("only R2 evidence may record a failed call prefix")
        if _is_int(started) and _is_int(failed_index):
            if failed_index != started - 1:
                failures.append("mutant evidence failed_call_index must end the started prefix")
            if _is_int(count) and started > count:
                failures.append("mutant evidence started_count exceeds collection_count")
    if policy.get("cold_witness_kills") is not True:
        failures.append("cold-disabled native outcomes cannot carry evidence")
        return
    execution = entry.get("execution")
    mode = execution.get("mode") if isinstance(execution, dict) else None
    cold = mode == "witness-cold"
    if bucket == "killed":
        if mode == "witness-cold":
            if not has_started:
                failures.append("witness-cold kill requires started-prefix evidence")
            baseline_name = "r2_baseline"
            expected_command = "r2"
        elif mode == "witness-prefix":
            if has_started:
                failures.append("witness-prefix kill cannot carry started-prefix facts")
            baseline_name = "r2_baseline"
            expected_command = "r2"
        elif mode == "full":
            if has_started:
                failures.append("full kill evidence cannot carry started-prefix facts")
            baseline_name = "coverage_baseline"
            expected_command = "declared"
        else:
            failures.append(
                f"cold-policy killed outcome has unsupported execution mode {mode!r}"
            )
            return
        if raw.get("command") != expected_command:
            failures.append(
                f"{mode} kill evidence must use the {expected_command!r} command"
            )
    elif cold:
        failures.append("only a killed outcome may carry witness-cold evidence")
        if not has_started:
            failures.append("witness-cold kill requires started-prefix evidence")
        baseline_name = "r2_baseline"
    elif bucket == "survived":
        if has_started:
            failures.append("survivor evidence cannot carry started-prefix facts")
        if raw.get("command") not in ("r2", "declared"):
            failures.append("survivor evidence command must match an R2 or coverage baseline")
            return
        baseline_name = "r2_baseline" if raw.get("command") == "r2" else "coverage_baseline"
    else:
        if has_started:
            failures.append("non-cold outcome evidence cannot carry started-prefix facts")
        return
    command = policy.get("r2_command")
    baseline = command.get(baseline_name) if isinstance(command, dict) else None
    if not isinstance(baseline, dict):
        failures.append(f"mutant evidence has no {baseline_name} to match")
        return
    for name in ("collection_count", "collection_sha256", "hook_fingerprint_sha256"):
        if raw.get(name) != baseline.get(name):
            failures.append(f"mutant evidence {name} differs from {baseline_name}")


def _check_v15_r2_command(document: dict[str, Any], failures: list[str]) -> None:
    """Raw v15 policy, command, baseline, and ledger checks (X1–X12)."""
    claims = document.get("claims")
    claim = _raw_claim(claims, "R2") if isinstance(claims, list) else None
    if claim is None:
        return
    judgment = document.get("judgment")
    policy = judgment.get("r2") if isinstance(judgment, dict) else None
    if not isinstance(policy, dict):
        return
    producer = policy.get("producer")
    fields = {"cold_witness_kills", "r2_command", "equivalence_ledger"}
    if producer == "native":
        missing = sorted(fields - set(policy))
        if missing:
            failures.append(f"native judgment.r2 requires v15 field(s) {missing}")
        cold = policy.get("cold_witness_kills")
        if type(cold) is not bool:
            failures.append("native judgment.r2 cold_witness_kills must be a bool")
    elif producer == "ingested":
        present = sorted(fields & set(policy))
        if present:
            failures.append(f"ingested judgment.r2 forbids v15 native field(s) {present}")
        cold = None
    else:
        return

    mutation = _mutation_of(claim)
    payload_present = isinstance(mutation, dict)
    raw_command = policy.get("r2_command")
    if producer == "native":
        if cold is False and raw_command is not None:
            failures.append("r2_command requires cold_witness_kills true")
        if cold is True and payload_present and raw_command is None:
            failures.append("cold-witness R2 payload requires r2_command")
        if not payload_present and raw_command is not None:
            failures.append("payload-free R2 claim cannot carry r2_command")

    if raw_command is not None:
        if not isinstance(raw_command, dict):
            failures.append("judgment.r2.r2_command must be an object or null")
            raw_command = None
        else:
            expected_keys = {
                "transform", "argv_declared", "argv_transformed", "appended",
                "cwd", "config_sha256", "coverage_baseline", "r2_baseline",
            }
            if set(raw_command) != expected_keys:
                failures.append("r2_command has missing or unknown fields")
            if raw_command.get("transform") != R2_TRANSFORM_ID:
                failures.append(f"r2_command transform must be {R2_TRANSFORM_ID!r}")
            arrays: dict[str, list[str]] = {}
            for name in ("argv_declared", "argv_transformed", "appended"):
                value = raw_command.get(name)
                if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                    failures.append(f"r2_command.{name} must be a list of strings")
                else:
                    arrays[name] = value
            if "argv_declared" in arrays:
                try:
                    transformed = list(transform_argv(arrays["argv_declared"]))
                except (TypeError, UnrecognizedCoverageOption) as exc:
                    failures.append(f"r2_command argv_declared cannot be transformed: {exc}")
                else:
                    if arrays.get("argv_transformed") != transformed:
                        failures.append("r2_command argv_transformed differs from declared transform")
            if arrays.get("appended") is not None and tuple(arrays["appended"]) != R2_APPENDED:
                failures.append("r2_command appended argv is not the pinned no-cov plugin pair")
            if arrays.get("argv_declared") is not None and arrays["argv_declared"] != document.get("argv_declared"):
                failures.append("r2_command argv_declared differs from top-level argv_declared")
            cwd = raw_command.get("cwd")
            if (
                not isinstance(cwd, str) or not cwd or "\\" in cwd or "\x00" in cwd
                or cwd.startswith("/") or cwd.endswith("/")
                or (cwd != "." and any(part in ("", ".", "..") for part in cwd.split("/")))
            ):
                failures.append("r2_command cwd must be normalized and project-relative")
            config_sha = raw_command.get("config_sha256")
            if config_sha is not None and not _is_sha256_digest(config_sha):
                failures.append("r2_command config_sha256 must be a SHA-256 digest or null")
            baselines: dict[str, dict[str, Any]] = {}
            for name, keys in (
                ("coverage_baseline", {"collection_count", "collection_sha256", "duplicates", "hook_fingerprint_sha256", "hook_count", "runtime_fingerprint_sha256"}),
                ("r2_baseline", {"collection_count", "collection_sha256", "duplicates", "hook_fingerprint_sha256", "hook_count", "runtime_fingerprint_sha256", "wall_s"}),
            ):
                value = raw_command.get(name)
                if not isinstance(value, dict):
                    failures.append(f"r2_command.{name} must be an object")
                    continue
                baselines[name] = value
                if set(value) != keys:
                    failures.append(f"r2_command.{name} has missing or unknown fields")
                for count_name in ("collection_count", "duplicates", "hook_count"):
                    count = value.get(count_name)
                    if not _is_int(count) or count < 0:
                        failures.append(f"r2_command.{name}.{count_name} must be a non-negative integer")
                if value.get("duplicates") != 0 or type(value.get("duplicates")) is not int:
                    failures.append(f"r2_command.{name}.duplicates must equal 0")
                for digest_name in ("collection_sha256", "hook_fingerprint_sha256", "runtime_fingerprint_sha256"):
                    if not _is_sha256_digest(value.get(digest_name)):
                        failures.append(f"r2_command.{name}.{digest_name} must be a SHA-256 digest")
                if name == "coverage_baseline" and "wall_s" in value:
                    failures.append("coverage_baseline must omit wall_s")
                if name == "r2_baseline":
                    wall = value.get("wall_s")
                    if isinstance(wall, bool) or not isinstance(wall, (int, float)) or not math.isfinite(wall) or wall < 0:
                        failures.append("r2_baseline.wall_s must be finite and >= 0")
            coverage = baselines.get("coverage_baseline")
            r2 = baselines.get("r2_baseline")
            if coverage is not None and r2 is not None:
                for key in ("collection_count", "collection_sha256"):
                    if coverage.get(key) != r2.get(key):
                        failures.append(f"R2 and coverage baseline {key} values differ")

    raw_ledger = policy.get("equivalence_ledger")
    if raw_ledger is not None:
        if not isinstance(raw_ledger, dict):
            failures.append("equivalence_ledger must be an object or null")
            raw_ledger = None
        else:
            if set(raw_ledger) != {"path", "sha256", "entry_count", "audit_sha256"}:
                failures.append("equivalence_ledger has missing or unknown fields")
            path = raw_ledger.get("path")
            if (
                not _is_text(path) or "\\" in path or "\x00" in path
                or path.startswith("/") or path.endswith("/")
                or any(part in ("", ".", "..") for part in path.split("/"))
            ):
                failures.append("equivalence_ledger path is not normalized and relative")
            if not _is_sha256_digest(raw_ledger.get("sha256")) or not _is_sha256_digest(raw_ledger.get("audit_sha256")):
                failures.append("equivalence_ledger digests must be SHA-256 values")
            if not _is_int(raw_ledger.get("entry_count")) or raw_ledger.get("entry_count") < 1:
                failures.append("equivalence_ledger entry_count must be an integer >= 1")
    artifact = policy.get("equivalence_artifact")
    if raw_ledger is not None and artifact is not None:
        failures.append("equivalence_ledger cannot accompany equivalence_artifact")

    entries = list(_mutant_entries(mutation))
    ledger_entries = [entry for bucket, entry in entries if isinstance(entry.get("execution"), dict) and entry["execution"].get("mode") == "ledger"]
    if ledger_entries:
        for bucket, entry in entries:
            if isinstance(entry.get("execution"), dict) and entry["execution"].get("mode") == "ledger" and bucket != "equivalent":
                failures.append("ledger execution is legal only in the equivalent bucket")
        if raw_ledger is None:
            failures.append("ledger execution requires a declared equivalence_ledger")
    if raw_ledger is not None and isinstance(mutation, dict):
        equivalent = mutation.get("equivalent")
        equivalent = equivalent if isinstance(equivalent, list) else []
        if raw_ledger.get("entry_count") != len(equivalent):
            failures.append("equivalence ledger entry_count differs from equivalent outcomes")
        for entry in equivalent:
            execution = entry.get("execution") if isinstance(entry, dict) else None
            if not isinstance(execution, dict) or execution.get("mode") != "ledger":
                failures.append("every equivalence-ledger outcome must use ledger execution")
            if isinstance(entry, dict) and (
                "evidence" in entry
                or "resource_limit_evidence" in entry
                or "process_tree_evidence" in entry
            ):
                failures.append("ledger outcomes cannot carry candidate or resource evidence")
    elif raw_ledger is not None:
        failures.append("equivalence_ledger requires an R2 mutation payload")


def _check_v15_campaign(document: dict[str, Any], failures: list[str]) -> None:
    """Validate the optional top-level campaign binding, independently."""
    if "campaign" not in document:
        return
    raw = document.get("campaign")
    required = {"name", "deadline_sha256", "created_at_utc", "expires_at_utc"}
    if not isinstance(raw, dict):
        failures.append("campaign binding must be an object")
        return
    if set(raw) != required:
        failures.append("campaign binding has missing or unknown fields")
    name = raw.get("name")
    if not isinstance(name, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name) is None:
        failures.append("campaign.name does not match the campaign-name grammar")
    if not _is_sha256_digest(raw.get("deadline_sha256")):
        failures.append("campaign.deadline_sha256 must be a SHA-256 digest")
    moments: list[datetime] = []
    for field in ("created_at_utc", "expires_at_utc"):
        value = raw.get(field)
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value) is None:
            failures.append(f"campaign.{field} must use YYYY-MM-DDTHH:MM:SSZ")
            continue
        try:
            moments.append(datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError:
            failures.append(f"campaign.{field} is not a valid UTC timestamp")
    if len(moments) == 2 and moments[1] <= moments[0]:
        failures.append("campaign.expires_at_utc must be later than created_at_utc")


def _check_b145_resource_limit_evidence(
    bucket: str, entry: dict[str, Any], failures: list[str]
) -> None:
    execution = entry.get("execution")
    if isinstance(execution, dict) and execution.get("mode") == "ledger":
        if "resource_limit_evidence" in entry:
            failures.append(
                f"native mutation.{bucket} ledger execution cannot carry "
                "per-execution resource_limit_evidence"
            )
        return
    if "resource_limit_evidence" not in entry:
        # Candidate-window resource sampling is telemetry after the required
        # preflight. An unavailable or unstable window is represented by an
        # omitted optional field. PASS remains final; a killed candidate also
        # needs an independent, clean failed-call report.
        if bucket == "killed" and not _has_clean_failed_call_report(entry):
            failures.append(
                "native mutation.killed without resource_limit_evidence "
                "requires a clean failed-call witness"
            )
        return
    raw = entry["resource_limit_evidence"]
    if not isinstance(raw, dict):
        failures.append(
            f"native mutation.{bucket} entry resource_limit_evidence must be an object"
        )
        return
    if set(raw) != {"cgroup_version", "pids_events", "memory_events"}:
        failures.append(
            f"native mutation.{bucket} entry has invalid resource_limit_evidence fields"
        )
        return
    if type(raw["cgroup_version"]) is not int or raw["cgroup_version"] != 2:
        failures.append(
            f"native mutation.{bucket} entry resource_limit_evidence requires cgroup v2"
        )
        return
    pids = raw["pids_events"]
    memory = raw["memory_events"]
    if not isinstance(pids, dict) or set(pids) != {"max"}:
        failures.append(
            f"native mutation.{bucket} entry has invalid pids_events evidence"
        )
        return
    if not isinstance(memory, dict) or set(memory) != {
        "max",
        "oom",
        "oom_kill",
        "oom_group_kill",
    }:
        failures.append(
            f"native mutation.{bucket} entry has invalid memory_events evidence"
        )
        return

    positive_limit_delta = False
    for name, raw_delta, invalidates_candidate in (
        ("pids_events.max", pids["max"], True),
        ("memory_events.max", memory["max"], False),
        ("memory_events.oom", memory["oom"], True),
        ("memory_events.oom_kill", memory["oom_kill"], True),
        ("memory_events.oom_group_kill", memory["oom_group_kill"], True),
    ):
        if not isinstance(raw_delta, dict) or set(raw_delta) != {
            "before", "after", "delta"
        }:
            failures.append(
                f"native mutation.{bucket} entry has invalid {name} counter evidence"
            )
            continue
        before = raw_delta["before"]
        after = raw_delta["after"]
        delta = raw_delta["delta"]
        if any(
            type(value) is not int or value < 0
            for value in (before, after, delta)
        ):
            failures.append(
                f"native mutation.{bucket} entry has invalid non-negative integer {name} counters"
            )
            continue
        if after < before or delta != after - before:
            failures.append(
                f"native mutation.{bucket} entry has inconsistent {name} counter arithmetic"
            )
            continue
        positive_limit_delta = positive_limit_delta or (
            invalidates_candidate and delta > 0
        )
    if positive_limit_delta and bucket == "killed":
        failures.append(
            f"native mutation.{bucket} entry has a positive failed-fork or OOM "
            "counter delta; it cannot be classified as a test kill"
        )


def _has_clean_failed_call_report(entry: dict[str, Any]) -> bool:
    """Independently recognize a normal failed-call report for kill precedence."""
    execution = entry.get("execution")
    witness = execution.get("witness") if isinstance(execution, dict) else None
    process_tree = entry.get("process_tree_evidence")
    return (
        isinstance(witness, dict)
        and set(witness)
        == {
            "node_id",
            "when",
            "outcome",
            "session_exit_status",
            "process_exit_status",
        }
        and isinstance(witness.get("node_id"), str)
        and bool(witness.get("node_id"))
        and witness.get("when") == "call"
        and witness.get("outcome") == "failed"
        and type(witness.get("session_exit_status")) is int
        and witness.get("session_exit_status") == 1
        and type(witness.get("process_exit_status")) is int
        and witness.get("process_exit_status") == 1
        and isinstance(process_tree, dict)
        and process_tree.get("leader_status") == "exited"
        and type(process_tree.get("outliving_descendants")) is int
        and process_tree.get("outliving_descendants") == 0
        and process_tree.get("clean") is True
    )


def _check_b162_process_tree_evidence(
    bucket: str, entry: dict[str, Any], failures: list[str]
) -> None:
    """Require process cleanup proof before accepting a functional outcome."""
    execution = entry.get("execution")
    if isinstance(execution, dict) and execution.get("mode") == "ledger":
        if "process_tree_evidence" in entry:
            failures.append("ledger execution cannot carry process_tree_evidence")
        return
    raw = entry.get("process_tree_evidence")
    if not isinstance(raw, dict):
        failures.append(
            f"native mutation.{bucket} entry requires process_tree_evidence"
        )
        return
    required = {
        "protocol", "leader_status", "group_signalled_before_reap",
        "outliving_descendants", "descendants_signalled", "signal",
        "descendants", "clean",
    }
    if set(raw) != required:
        failures.append(
            f"native mutation.{bucket} entry has invalid process_tree_evidence fields"
        )
        return
    if raw.get("protocol") != "assay-process-tree/2":
        failures.append(
            f"native mutation.{bucket} entry has an unsupported process-tree protocol"
        )
    if raw.get("leader_status") not in {
        "exited", "signaled", "timeout-killed", "not-started"
    }:
        failures.append(
            f"native mutation.{bucket} entry has an invalid process-tree leader status"
        )
    if type(raw.get("group_signalled_before_reap")) is not bool:
        failures.append(
            f"native mutation.{bucket} entry has invalid process-tree group-signal evidence"
        )
    for name in ("outliving_descendants", "descendants_signalled"):
        if not _is_int(raw.get(name)) or raw[name] < 0:
            failures.append(
                f"native mutation.{bucket} entry has invalid process-tree {name}"
            )
    if (
        _is_int(raw.get("outliving_descendants"))
        and _is_int(raw.get("descendants_signalled"))
        and raw["descendants_signalled"] > raw["outliving_descendants"]
    ):
        failures.append(
            f"native mutation.{bucket} entry has more signalled descendants "
            "than outliving descendants"
        )
    leader_signal = raw.get("signal")
    if leader_signal is not None and (not _is_int(leader_signal) or leader_signal < 1):
        failures.append(
            f"native mutation.{bucket} entry has invalid process-tree signal"
        )
    if raw.get("leader_status") == "signaled" and leader_signal is None:
        failures.append(
            f"native mutation.{bucket} entry has a signaled leader that requires a signal"
        )
    if leader_signal is not None and raw.get("leader_status") not in {
        "signaled", "timeout-killed"
    }:
        failures.append(
            f"native mutation.{bucket} entry records a signal for a non-signaled leader"
        )
    descendants = raw.get("descendants")
    if not isinstance(descendants, list):
        failures.append(
            f"native mutation.{bucket} entry has invalid process-tree descendants"
        )
        descendants = []
    descendant_pids: list[int] = []
    for descendant in descendants:
        if not isinstance(descendant, dict) or set(descendant) not in (
            {"pid", "ppid", "comm"}, {"pid", "ppid", "comm", "cmdline"}
        ) or (
            "cmdline" in descendant
            and (
                not isinstance(descendant["cmdline"], list)
                or any(not isinstance(item, str) for item in descendant["cmdline"])
            )
        ):
            failures.append(
                f"native mutation.{bucket} entry has malformed descendant identity"
            )
            continue
        pid, ppid, comm = (
            descendant.get("pid"), descendant.get("ppid"), descendant.get("comm")
        )
        if not _is_int(pid) or pid < 1:
            failures.append(f"native mutation.{bucket} entry has invalid descendant pid")
        else:
            descendant_pids.append(pid)
        if (ppid is None) != (comm is None):
            failures.append(
                f"native mutation.{bucket} entry has incomplete descendant identity"
            )
        elif ppid is not None and (not _is_int(ppid) or ppid < 1):
            failures.append(f"native mutation.{bucket} entry has invalid descendant ppid")
        elif comm is not None and (not isinstance(comm, str) or not comm):
            failures.append(f"native mutation.{bucket} entry has invalid descendant comm")
    if descendant_pids != sorted(descendant_pids) or len(set(descendant_pids)) != len(descendant_pids):
        failures.append(
            f"native mutation.{bucket} entry descendant pids must be unique and sorted"
        )
    if _is_int(raw.get("outliving_descendants")) and len(descendants) != raw["outliving_descendants"]:
        failures.append(
            f"native mutation.{bucket} entry descendant identities do not match outliving_descendants"
        )
    if raw.get("clean") is not True:
        failures.append(
            f"native mutation.{bucket} entry does not prove a clean process tree"
        )
    underlying = entry.get("underlying_outcome")
    requires_underlying = (
        raw.get("leader_status") == "exited"
        and _is_int(raw.get("outliving_descendants"))
        and raw["outliving_descendants"] > 0
    )
    if (
        requires_underlying
        and underlying is None
        and not isinstance(entry.get("candidate_error"), dict)
    ):
        failures.append(
            f"native mutation.{bucket} completed process-tree leak requires underlying_outcome"
        )
    elif underlying is not None:
        if bucket != "crashed":
            failures.append(
                f"native mutation.{bucket} cannot carry underlying_outcome; "
                "a process-tree leak remains crashed"
            )
        if (
            not isinstance(underlying, dict)
            or set(underlying) - {"outcome", "returncode", "report_summary"}
            or not {"outcome", "returncode"}.issubset(underlying)
        ):
            failures.append(
                f"native mutation.{bucket} entry has malformed underlying_outcome"
            )
        else:
            outcome = underlying.get("outcome")
            returncode = underlying.get("returncode")
            summary = underlying.get("report_summary")
            expected_outcome = (
                "PASS" if returncode == 0
                else "FAIL" if _is_int(returncode) and returncode > 0
                else None
            )
            if summary is not None:
                valid_summary = (
                    isinstance(summary, dict)
                    and set(summary) == {"format", "total", "failed", "finished"}
                    and isinstance(summary.get("format"), str)
                    and bool(summary.get("format"))
                    and _is_int(summary.get("total"))
                    and summary["total"] > 0
                    and _is_int(summary.get("failed"))
                    and 0 <= summary["failed"] <= summary["total"]
                    and summary.get("finished") is True
                )
                if not valid_summary:
                    failures.append(
                        f"native mutation.{bucket} entry has invalid underlying report_summary"
                    )
                else:
                    expected_outcome = "PASS" if summary["failed"] == 0 else "FAIL"
            if (
                outcome not in {None, "PASS", "FAIL"}
                or not _is_int(returncode)
                or outcome != expected_outcome
            ):
                failures.append(
                    f"native mutation.{bucket} entry has inconsistent underlying_outcome"
                )
    if bucket in {"killed", "survived", "equivalent"} and (
        raw.get("leader_status") != "exited"
        or raw.get("outliving_descendants") != 0
    ):
        failures.append(
            f"native mutation.{bucket} has a functional outcome without a clean "
            "leader exit and zero outliving descendants"
        )
    if (
        _is_int(raw.get("outliving_descendants"))
        and raw["outliving_descendants"] > 0
        and bucket != "crashed"
        and not (
            raw.get("leader_status") == "timeout-killed"
            and bucket in {"hung", "budget_exceeded"}
        )
    ):
        failures.append(
            f"native mutation.{bucket} has outliving descendants without a "
            "timeout classification and must be crashed"
        )
    if bucket == "hung" and raw.get("leader_status") != "timeout-killed":
        failures.append(
            "native mutation.hung requires a timeout-killed process-tree leader"
        )
    if bucket == "budget_exceeded" and raw.get("leader_status") not in {
        "timeout-killed", "not-started"
    }:
        failures.append(
            "native mutation.budget_exceeded requires a timed-out or unstarted leader"
        )


def _check_b106_receipt(receipt: Any, bucket: str, failures: list[str]) -> None:
    required = {
        "node_id",
        "when",
        "outcome",
        "session_exit_status",
        "process_exit_status",
    }
    if not isinstance(receipt, dict):
        failures.append("mutation witness receipt must be an object")
        return
    if set(receipt) != required:
        failures.append("mutation witness receipt has missing or unknown fields")
    if not _is_bounded_node_id(receipt.get("node_id")):
        failures.append("mutation witness node ID is malformed or oversized")
    if receipt.get("when") != "call" or receipt.get("outcome") != "failed":
        failures.append("mutation witness must be a failed call-phase report")
    for name in ("session_exit_status", "process_exit_status"):
        if type(receipt.get(name)) is not int or receipt.get(name) != 1:
            failures.append(f"mutation witness {name} must equal 1")
    if bucket != "killed":
        failures.append("a mutation witness is legal only on a killed outcome")


def _raw_claim(claims: list, rigor: str) -> dict | None:
    """The first raw claim mapping of ``rigor``, or ``None``."""
    return next(
        (item for item in claims if isinstance(item, dict) and item.get("rigor") == rigor),
        None,
    )


def _claim_of(verdict: Verdict, rigor: str) -> Claim | None:
    """The first reconstructed claim of ``rigor``, or ``None``."""
    return next((item for item in verdict.claims if item.rigor == rigor), None)


def _raw_policy_iff_attempted(
    present: bool,
    attempted: bool,
    *,
    orphan: str,
    missing: str,
    failures: list[str],
) -> None:
    """Append ``orphan`` then ``missing`` for a policy/attempt mismatch."""
    if present and not attempted:
        failures.append(orphan)
    if attempted and not present:
        failures.append(missing)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value != ""


def _is_sha256_digest(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _is_bounded_node_id(value: Any) -> bool:
    if not _is_text(value):
        return False
    try:
        return len(value.encode("utf-8")) <= 4096
    except UnicodeEncodeError:
        return False


def _check_identities_are_unique(
    mutation: dict, buckets: tuple[str, ...], failures: list[str]
) -> None:
    """One mutant, one bucket (A-182) -- read off the raw identity tuples."""
    seen: dict[tuple, str] = {}
    for name in buckets:
        entries = mutation.get(name)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            identity = (
                entry.get("path"),
                entry.get("start_byte"),
                entry.get("end_byte"),
                entry.get("replacement_sha256"),
                entry.get("operator"),
            )
            start, end = entry.get("start_byte"), entry.get("end_byte")
            if isinstance(start, int) and isinstance(end, int) and end <= start:
                failures.append(
                    f"mutant identity {identity} spans no bytes: end_byte "
                    f"{end} does not follow start_byte {start}"
                )
            previous = seen.get(identity)
            if previous is not None:
                failures.append(
                    f"mutant identity {identity} is recorded in both "
                    f"{previous!r} and {name!r}; a mutant has one outcome"
                )
            seen[identity] = name


def _reject_unknown_keys(raw: dict, built: dict, what: str) -> None:
    unknown = sorted(set(raw.keys()) - set(built.keys()))
    if unknown:
        raise ValueError(f"unknown {what} field(s): {unknown}")


def _reconstruct_judge_provenance(raw: dict) -> JudgeProvenance:
    """(B018/A-327) The judge identity, rebuilt from raw JSON.

    Every field is a plain ``raw[...]`` lookup rather than ``raw.get(...)``:
    the object has no optional half, so a missing key must raise here instead
    of producing a `JudgeProvenance` with a hole in it.
    """
    identity = JudgeProvenance(
        name=raw["name"],
        version=raw["version"],
        artifact=raw["artifact"],
        digest_algorithm=raw["digest_algorithm"],
        digest=raw["digest"],
    )
    _reject_unknown_keys(raw, identity.to_dict(), "judge_provenance")
    return identity


def _reconstruct_coverage(raw: dict) -> Coverage:
    coverage = Coverage(
        covered=raw["covered"],
        executable=raw["executable"],
        pct=raw["pct"],
        considered=raw["considered"],
        exclusion_capability=raw["exclusion_capability"],
        missing_lines={key: frozenset(value) for key, value in raw["missing_lines"].items()},
        files_missing_coverage=tuple(raw["files_missing_coverage"]),
        unclassified_lines={
            key: frozenset(value) for key, value in raw["unclassified_lines"].items()
        },
        files_with_unclassified_lines=tuple(raw["files_with_unclassified_lines"]),
        excluded_lines={
            key: frozenset(value) for key, value in raw["excluded_lines"].items()
        },
        files_with_excluded_lines=tuple(raw["files_with_excluded_lines"]),
        branches_covered=raw["branches_covered"],
        branches_total=raw["branches_total"],
        branch_capability=raw["branch_capability"],
        missing_branch_lines={
            key: frozenset(value) for key, value in raw["missing_branch_lines"].items()
        },
        files_with_missing_branch_lines=tuple(raw["files_with_missing_branch_lines"]),
    )
    _reject_unknown_keys(raw, coverage.to_dict(), "coverage")
    return coverage


def _reconstruct_judgment_resolved(raw: dict) -> JudgmentResolved:
    resolved = JudgmentResolved(
        language=raw["language"],
        source_roots=tuple(raw["source_roots"]),
        base=raw.get("base"),
        base_resolution=raw.get("base_resolution"),
    )
    _reject_unknown_keys(raw, resolved.to_dict(), "judgment.resolved")
    return resolved


def _reconstruct_judgment_r1(raw: dict) -> JudgmentR1:
    r1 = JudgmentR1(
        coverage_format=raw["coverage_format"],
        # B045/A-323's lesson: REGISTERED in the same commit the dataclass and
        # the schema gain it. A field this function does not read is a field
        # `_reject_unknown_keys` below refuses, on a document the packaged
        # schema accepted cleanly -- which is exactly how `candidate_ids` and
        # `shard_index`/`shard_count` each shipped broken for a release.
        coverage_producer=raw.get("coverage_producer"),
        coverage_artifact=raw["coverage_artifact"],
        fail_under=raw["fail_under"],
        allow_excluded=raw["allow_excluded"],
        mode=raw["mode"],
        targets=tuple(raw["targets"]) if "targets" in raw else None,
        require_branch=raw["require_branch"],
        # B074: registered here in the same commit the dataclass and the
        # schema gain it, per the comment above. Absent means `False` -- the
        # value every verdict written before the flag existed carries, and
        # the value `to_dict` re-emits as absence, so reconstruction is
        # round-trip exact in both directions.
        allow_test_path_targets=raw.get("allow_test_path_targets", False),
    )
    _reject_unknown_keys(raw, r1.to_dict(), "judgment.r1")
    return r1


def _reconstruct_producer_tool(raw: dict) -> MutationProducerTool:
    """(B046) The ingested tool's identity, reconstructed from the raw
    document rather than trusted (A-182/A-317) -- including its own unknown-key
    refusal, because ``additionalProperties: false`` on the schema's
    ``mutation_producer_tool`` and ``_reject_unknown_keys`` here are two
    independent gates and a nested object needs both exactly as the top level
    does.
    """
    tool = MutationProducerTool(
        name=raw["name"],
        version=raw["version"],
        report_schema_version=raw["report_schema_version"],
    )
    _reject_unknown_keys(raw, tool.to_dict(), "judgment.r2.producer_tool")
    return tool


def _reconstruct_source_positions(
    raw: dict, key: str
) -> tuple[SourcePosition, ...] | None:
    """(B046) One of ``judgment.r2``'s two position lists, or ``None`` when the
    key is absent. An EMPTY list is preserved as an empty tuple, never folded
    into ``None``: absent means "this producer does not compute that at all"
    (a native judgment), empty means "the ingested path looked and found none",
    and collapsing the two would delete the distinction the fields exist for.
    """
    if key not in raw:
        return None
    positions = []
    for item in raw[key]:
        position = SourcePosition(path=item["path"], lineno=item["lineno"])
        _reject_unknown_keys(item, position.to_dict(), f"judgment.r2.{key} entry")
        positions.append(position)
    return tuple(positions)


def _reconstruct_discarded(raw: dict) -> tuple[MutantOutcome, ...] | None:
    """(B070, schema v11) ``judgment.r2.discarded``, or ``None`` when the key
    is absent.

    The same empty-vs-absent rule :func:`_reconstruct_source_positions` states
    one function up, and for the same reason: absent means ``producer =
    "native"``, where assay's own engine has no discard concept at all, while
    an EMPTY list is the positive statement "the ingested path looked and
    found none". Through schema v10 this key held an integer; a v10 document
    reaching here at all is already impossible — :func:`verify_document`
    refuses a foreign ``schema_version`` before any reconstruction runs.
    """
    if "discarded" not in raw:
        return None
    return tuple(_reconstruct_mutant_outcome(item) for item in raw["discarded"])


def _reconstruct_r2_baseline(raw: dict) -> R2BaselineFacts:
    baseline = R2BaselineFacts(**raw)
    _reject_unknown_keys(raw, baseline.to_dict(), "judgment.r2.r2_command baseline")
    return baseline


def _reconstruct_r2_command(raw: dict) -> R2Command:
    command = R2Command(
        transform=raw["transform"],
        argv_declared=tuple(raw["argv_declared"]),
        argv_transformed=tuple(raw["argv_transformed"]),
        appended=tuple(raw["appended"]),
        cwd=raw["cwd"],
        config_sha256=raw["config_sha256"],
        coverage_baseline=_reconstruct_r2_baseline(raw["coverage_baseline"]),
        r2_baseline=_reconstruct_r2_baseline(raw["r2_baseline"]),
    )
    _reject_unknown_keys(raw, command.to_dict(), "judgment.r2.r2_command")
    return command


def _reconstruct_judgment_r2(raw: dict) -> JudgmentR2:
    # B031/A-323: `shard_index`/`shard_count` are REGISTERED here. They were
    # not, from `7a4f6333` (which added them to the dataclass and the schema)
    # until now -- so `assay verify` rejected a REAL `assay run --shard 0/N`
    # artifact with `unknown judgment.r2 field(s): ['shard_count',
    # 'shard_index']`, on a document that passed JSON Schema validation
    # cleanly. Found by driving a real sharded run through the installed CLI
    # while verifying B031's own `mutation.candidate_ids` fix, not by reading
    # the diff -- the identical near-miss shape, one block over.
    # B046 (schema v9): `jobs`/`max_mutants`/`operators` are no longer
    # unconditionally present -- they are assay's OWN policy and exist only
    # under `producer = "native"`. Read with `.get` and let `JudgmentR2`'s own
    # producer fork decide whether their absence is legal, rather than
    # deciding it twice in two layers that could drift apart.
    operators = raw.get("operators")
    r2 = JudgmentR2(
        producer=raw["producer"],
        producer_tool=(
            _reconstruct_producer_tool(raw["producer_tool"])
            if "producer_tool" in raw
            else None
        ),
        survived_uncovered=_reconstruct_source_positions(
            raw, "survived_uncovered"
        ),
        # B070 (schema v11): a LIST of mutant identities, rebuilt through the
        # very same `_reconstruct_mutant_outcome` the five buckets go through
        # -- one reader, so a discarded entry and a bucketed one cannot be
        # validated by two implementations that drift. `.get` because the key
        # is absent by contract under `producer = "native"`; `JudgmentR2`'s own
        # producer fork decides whether that absence is legal.
        discarded=_reconstruct_discarded(raw),
        lines_without_candidates=_reconstruct_source_positions(
            raw, "lines_without_candidates"
        ),
        jobs=raw.get("jobs"),
        attribution=raw.get("attribution"),
        # (B203/B206/B207, schema v18) read with `.get` like `jobs`: absent
        # under `producer = "ingested"`, and `JudgmentR2`'s producer fork
        # decides whether the absence is legal.
        worker_counts=raw.get("worker_counts"),
        profile=raw.get("profile"),
        schedule=raw.get("schedule"),
        max_mutants=raw.get("max_mutants"),
        operators=None if operators is None else tuple(operators),
        kill_attribution=raw["kill_attribution"],
        kill_signal_artifact=raw.get("kill_signal_artifact"),
        equivalence_artifact=raw.get("equivalence_artifact"),
        # B035/A-329: registered in the SAME commit the dataclass and the
        # schema gain them, which is the whole of A-323's lesson. `mode` is a
        # required key at v8 (`raw["mode"]`, never `raw.get`) exactly as
        # `_reconstruct_judgment_r1` reads r1's; `targets` is conditional and
        # so is read the same way r1's is.
        mode=raw["mode"],
        targets=tuple(raw["targets"]) if "targets" in raw else None,
        # B050/A-427 (schema v10): registered here in the same commit the
        # dataclass and the schema gain it -- A-323's lesson, restated.
        fail_under=raw.get("fail_under"),
        shard_index=raw.get("shard_index"),
        shard_count=raw.get("shard_count"),
        # (B091/D-23/A1, real bug found and fixed by THIS session while
        # wiring RW-36's `liveness` beside it: this reconstruction never
        # read `budget_per_candidate_derived_s` back at all, so `assay
        # verify` raised a spurious "unknown judgment.r2 field(s):
        # ['budget_per_candidate_derived_s']" on every real document A1's
        # own auto-budget default produces -- `r2.to_dict()` omitted the
        # field entirely (it stayed at its `None` default), and
        # `_reject_unknown_keys` below compares `raw`'s keys against
        # exactly that. `.get` for the same reason every other optional
        # `judgment.r2` field above is read with it.
        budget_per_candidate_derived_s=raw.get("budget_per_candidate_derived_s"),
        # (B091/RW-36) `.get`: absent under `producer = "ingested"` and on
        # every pre-RW-36 document (additive schema). Already the exact
        # `{"active", "reason", "plugin"}` shape `JudgmentR2.__post_init__`
        # validates -- JSON's own dict, no separate reconstruction needed.
        liveness=raw.get("liveness"),
        cold_witness_kills=raw.get("cold_witness_kills"),
        # (B245, schema v20) read with `.get`: ingested-only and omitted when
        # false/absent; `JudgmentR2` decides whether a presence is legal, and
        # `_reject_unknown_keys` below refuses a serialised `false`.
        report_absent=raw.get("report_absent", False),
        changed_diff=(
            ChangedDiff.from_dict(raw["changed_diff"])
            if isinstance(raw.get("changed_diff"), dict)
            else None
        ),
        r2_command=(
            _reconstruct_r2_command(raw["r2_command"])
            if isinstance(raw.get("r2_command"), dict)
            else None
        ),
        equivalence_ledger=(
            EquivalenceLedger(**raw["equivalence_ledger"])
            if isinstance(raw.get("equivalence_ledger"), dict)
            else None
        ),
    )
    if isinstance(raw.get("equivalence_ledger"), dict):
        _reject_unknown_keys(
            raw["equivalence_ledger"],
            r2.equivalence_ledger.to_dict(),
            "judgment.r2.equivalence_ledger",
        )
    _reject_unknown_keys(raw, r2.to_dict(), "judgment.r2")
    return r2


def _reconstruct_judgment_r3(raw: dict) -> JudgmentR3:
    # B007/A-432 (schema v10): the singular `target` is gone; `targets` is an
    # ORDERED list and `aggregation` is present iff the lane declared the
    # plural spelling.
    r3 = JudgmentR3(
        mechanism=raw["mechanism"],
        targets=tuple(raw["targets"]),
        aggregation=raw.get("aggregation"),
    )
    _reject_unknown_keys(raw, r3.to_dict(), "judgment.r3")
    return r3


def _reconstruct_judgment_r4(raw: dict) -> JudgmentR4:
    r4 = JudgmentR4(
        tests=tuple(raw["tests"]),
        broken_commit=raw["broken_commit"],
        broken_commit_source=raw["broken_commit_source"],
    )
    _reject_unknown_keys(raw, r4.to_dict(), "judgment.r4")
    return r4


def _reconstruct_judgment(raw: dict) -> Judgment:
    judgment = Judgment(
        resolved=_reconstruct_judgment_resolved(raw["resolved"]),
        r1=_reconstruct_judgment_r1(raw["r1"]) if "r1" in raw else None,
        r2=_reconstruct_judgment_r2(raw["r2"]) if "r2" in raw else None,
        r3=_reconstruct_judgment_r3(raw["r3"]) if "r3" in raw else None,
        r4=_reconstruct_judgment_r4(raw["r4"]) if "r4" in raw else None,
    )
    _reject_unknown_keys(raw, judgment.to_dict(), "judgment")
    return judgment


def _reconstruct_canary_attempt(raw: dict) -> CanaryAttempt:
    transformed = raw.get("transformed_outcome")
    expected_rc = raw.get("expected_reason_code")
    observed_rc = raw.get("observed_reason_code")
    control = raw.get("control_outcome")
    attempt = CanaryAttempt(
        target=raw["target"],
        description=raw["description"],
        disposition=raw["disposition"],
        not_attempted_reason=raw.get("not_attempted_reason"),
        cause=raw["cause"],
        control_outcome=Outcome(control) if control is not None else None,
        transformed_outcome=Outcome(transformed) if transformed is not None else None,
        expected_reason_code=ReasonCode(expected_rc) if expected_rc is not None else None,
        observed_reason_code=ReasonCode(observed_rc) if observed_rc is not None else None,
    )
    _reject_unknown_keys(raw, attempt.to_dict(), "canary.attempts entry")
    return attempt


def _reconstruct_canary(raw: dict) -> CanaryResult:
    # B007/A-432 (schema v10): one mechanism, an ordered attempts array.
    canary = CanaryResult(
        mechanism=raw["mechanism"],
        attempts=tuple(
            _reconstruct_canary_attempt(item) for item in raw["attempts"]
        ),
    )
    _reject_unknown_keys(raw, canary.to_dict(), "canary")
    return canary


def _reconstruct_red_first(raw: dict) -> RedFirstResult:
    after = raw.get("after_outcome")
    red_first = RedFirstResult(
        broken_commit=raw["broken_commit"],
        tests=tuple(raw["tests"]),
        before_outcome=Outcome(raw["before_outcome"]),
        after_outcome=Outcome(after) if after is not None else None,
    )
    _reject_unknown_keys(raw, red_first.to_dict(), "red_first")
    return red_first


def _reconstruct_mutant_outcome(raw: dict, *, killed: bool = False) -> MutantOutcome:
    raw_execution = raw.get("execution")
    execution = None
    if isinstance(raw_execution, dict):
        raw_witness = raw_execution.get("witness")
        witness = (
            MutationWitnessReceipt(**raw_witness)
            if isinstance(raw_witness, dict)
            else None
        )
        execution = MutationExecution(
            mode=raw_execution["mode"],
            witness=witness,
            prior_verdict_sha256=raw_execution.get("prior_verdict_sha256"),
            prior_node_id=raw_execution.get("prior_node_id"),
            current_node_id=raw_execution.get("current_node_id"),
            anchor=raw_execution.get("anchor"),
        )
    item = MutantOutcome(
        path=raw["path"],
        lineno=raw["lineno"],
        start_byte=raw["start_byte"],
        end_byte=raw["end_byte"],
        replacement_sha256=raw["replacement_sha256"],
        operator=raw["operator"],
        description=raw["description"],
        kill_signal=raw.get("kill_signal"),
        first_failing_test=raw.get("first_failing_test"),
        discard_reason=raw.get("discard_reason"),
        candidate_id=raw.get("candidate_id"),
        source_sha256=raw.get("source_sha256"),
        mutated_file_sha256=raw.get("mutated_file_sha256"),
        execution=execution,
        resource_limit_evidence=(
            ResourceLimitEvidence.from_dict(raw["resource_limit_evidence"])
            if isinstance(raw.get("resource_limit_evidence"), dict)
            else None
        ),
        process_tree_evidence=(
            ProcessTreeEvidence.from_dict(raw["process_tree_evidence"])
            if isinstance(raw.get("process_tree_evidence"), dict)
            else None
        ),
        underlying_outcome=(
            UnderlyingOutcome.from_dict(raw["underlying_outcome"])
            if isinstance(raw.get("underlying_outcome"), dict)
            else None
        ),
        evidence=(
            MutantEvidence(**raw["evidence"])
            if isinstance(raw.get("evidence"), dict)
            else None
        ),
        candidate_error=(
            CandidateOutcomeError.from_dict(raw["candidate_error"])
            if isinstance(raw.get("candidate_error"), dict)
            else None
        ),
    )
    expected = item.to_dict()
    if killed and item.candidate_id is not None:
        # (B205/schema v18) every native killed entry states its failing test
        # id, or null when unknown; the key is never merely absent.
        if "first_failing_test" not in raw:
            raise ValueError(
                "a native killed mutant must carry first_failing_test "
                "(the failing test id, or null when unknown)"
            )
        expected["first_failing_test"] = item.first_failing_test
    _reject_unknown_keys(raw, expected, "mutant outcome")
    return item


def _reconstruct_mutation(raw: dict) -> Mutation:
    # B031/A-320: `candidate_ids` is REGISTERED here, not merely schema-legal.
    # `assay.verify` reconstructs its own comparison object from the raw
    # untrusted document rather than trusting it (A-182/A-317), so a field
    # this function does not read is a field `_reject_unknown_keys` refuses
    # below -- which is exactly what happened to `candidate_ids` between
    # `7a4f6333` (which added it to the dataclass and the schema) and B031
    # (`assay verify: schema: unknown mutation field(s): ['candidate_ids']`
    # on a document that passed JSON Schema validation cleanly).
    candidate_ids = raw.get("candidate_ids")
    bucket_kwargs = {
        name: tuple(
            _reconstruct_mutant_outcome(item, killed=name == "killed")
            for item in (
                # (B091/RW-33, P7 A3) `hung` is additive under schema v11
                # (no v12 cut, matching A1's own `budget_per_candidate_
                # derived_s` precedent): a document produced before this
                # bucket existed omits the key entirely and must still
                # reconstruct. The five ORIGINAL buckets keep their strict
                # `raw[name]` -- a document missing one of THOSE is
                # genuinely malformed, not merely old, and this must still
                # raise `KeyError` for it exactly as before.
                raw.get(name, [])
                if name == "hung"
                else raw[name]
            )
        )
        for name in MUTATION_BUCKETS
    }
    mutation = Mutation(
        candidate_count=raw["candidate_count"],
        total=raw["total"],
        candidate_ids=None if candidate_ids is None else tuple(candidate_ids),
        **bucket_kwargs,
    )
    _reject_unknown_keys(raw, mutation.to_dict(), "mutation")
    return mutation


def _reconstruct_claim(raw: dict) -> Claim:
    reason_code = raw.get("reason_code")
    claim = Claim(
        rigor=raw["rigor"],
        source=raw["source"],
        status=Outcome(raw["status"]),
        verified_by_assay=raw["verified_by_assay"],
        reason_code=ReasonCode(reason_code) if reason_code is not None else None,
        coverage=_reconstruct_coverage(raw["coverage"]) if "coverage" in raw else None,
        canary=_reconstruct_canary(raw["canary"]) if "canary" in raw else None,
        mutation=_reconstruct_mutation(raw["mutation"]) if "mutation" in raw else None,
        red_first=(
            _reconstruct_red_first(raw["red_first"]) if "red_first" in raw else None
        ),
        detail=raw.get("detail"),
        detail_dropped_bytes=raw.get("detail_dropped_bytes"),
    )
    _reject_unknown_keys(raw, claim.to_dict(), "claim")
    return claim


def _reconstruct_snapshot_policy(raw: dict) -> SnapshotPolicy:
    policy = SnapshotPolicy(
        selection=raw["selection"],
        unsafe_symlink_omissions=(
            tuple(raw["unsafe_symlink_omissions"])
            if "unsafe_symlink_omissions" in raw
            else None
        ),
        # B041(b)/A-323's lesson again: registered in the same commit the
        # dataclass and the schema gain it.
        link_paths=tuple(raw["link_paths"]) if "link_paths" in raw else None,
    )
    _reject_unknown_keys(raw, policy.to_dict(), "snapshot_policy")
    return policy


def _reconstruct_worktree_integrity(raw: dict) -> WorktreeIntegrity:
    integrity = WorktreeIntegrity(
        ignored_dirty_paths=tuple(raw["ignored_dirty_paths"]),
        overridden_dirty_paths=tuple(raw["overridden_dirty_paths"]),
    )
    _reject_unknown_keys(raw, integrity.to_dict(), "worktree_integrity")
    return integrity


def _reconstruct_helper(raw: dict) -> Helper:
    helper = Helper(
        role=raw["role"],
        tool=raw["tool"],
        resolved_path=raw["resolved_path"],
        identity=raw["identity"],
    )
    _reject_unknown_keys(raw, helper.to_dict(), "helpers entry")
    return helper


def _reconstruct_evidence(raw: dict) -> Evidence:
    reason_code = raw.get("reason_code")
    evidence = Evidence(
        source=raw["source"],
        key=raw["key"],
        status=Outcome(raw["status"]),
        verified_by_assay=raw["verified_by_assay"],
        reason_code=ReasonCode(reason_code) if reason_code is not None else None,
        producer=raw.get("producer"),
        attested_commit=raw.get("attested_commit"),
        reviewed_paths=tuple(raw["reviewed_paths"]) if "reviewed_paths" in raw else None,
    )
    _reject_unknown_keys(raw, evidence.to_dict(), "evidence")
    return evidence


def _reconstruct_verdict(document: dict) -> Verdict:
    """Attempt the same construction the real producer path already goes
    through — refusing anything the packaged schema would refuse, per
    :mod:`assay.verdict`'s own module docstring. Raises ``TypeError``/
    ``ValueError``/``KeyError`` on any shape the schema would reject; the
    caller turns that into one more entry in the failure list.
    """
    claims = tuple(_reconstruct_claim(item) for item in document["claims"])
    evidence = tuple(_reconstruct_evidence(item) for item in document["evidence"])

    lane_resolved = "declared_rigor" in document
    lane_kwargs: dict[str, Any] = {}
    if lane_resolved:
        lane_kwargs = dict(
            declared_rigor=tuple(document["declared_rigor"]),
            declared_evidence=tuple(
                EvidenceDeclaration(source=item["source"], key=item["key"])
                for item in document["declared_evidence"]
            ),
            argv_declared=tuple(document["argv_declared"]),
            argv_appended=tuple(document["argv_appended"]),
            argv_effective=tuple(document["argv_effective"]),
            env_declared=MappingProxyType(dict(document["env_declared"])),
            env_effective=MappingProxyType(dict(document["env_effective"])),
            env_passthrough=tuple(document["env_passthrough"]),
            env_effective_passthrough_sha256=MappingProxyType(
                dict(
                    document["env_effective_passthrough_sha256"]
                    if isinstance(document["env_effective_passthrough_sha256"], dict)
                    else {}
                )
            ),
            scope=document["scope"],
            enforcement=document["enforcement"],
        )
        if document.get("env_effective_incomplete"):
            lane_kwargs["env_effective_incomplete"] = True

    judgment_kwargs: dict[str, Any] = {}
    # B043 (schema v9): `cwd_declared` is registered OUTSIDE the
    # `lane_resolved` block above, because it is independently optional and
    # not a member of `LANE_RESOLVED_FIELDS` -- reading it inside that block
    # would silently drop it from any document the block does not run for,
    # and `_reject_unknown_keys` at the end of this function would then refuse
    # a document the packaged schema accepted. `Verdict._check_cwd_declared`
    # owns the rule that it still requires a resolved lane.
    if "cwd_declared" in document:
        judgment_kwargs["cwd_declared"] = document["cwd_declared"]
    # B018/A-327. REGISTERED here in the same commit that adds it to the
    # dataclass, the schema and the producer -- B031/A-323's lesson exactly:
    # `shard_index`/`shard_count` sat in the model and the schema for a whole
    # release while this layer rejected them, so assay's own schema-valid
    # output failed `assay verify`. `_reject_unknown_keys` below is what makes
    # that failure mode certain rather than possible.
    if "judge_provenance" in document:
        judgment_kwargs["judge_provenance"] = _reconstruct_judge_provenance(
            document["judge_provenance"]
        )
    if "judgment" in document:
        judgment_kwargs["judgment"] = _reconstruct_judgment(document["judgment"])
    if "helpers" in document:
        judgment_kwargs["helpers"] = tuple(
            _reconstruct_helper(item) for item in document["helpers"]
        )
    if "snapshot_policy" in document:
        judgment_kwargs["snapshot_policy"] = _reconstruct_snapshot_policy(
            document["snapshot_policy"]
        )
    if "worktree_integrity" in document:
        judgment_kwargs["worktree_integrity"] = _reconstruct_worktree_integrity(
            document["worktree_integrity"]
        )
    if "campaign" in document:
        campaign_raw = document["campaign"]
        campaign = CampaignBinding(**campaign_raw)
        _reject_unknown_keys(campaign_raw, campaign.to_dict(), "campaign")
        judgment_kwargs["campaign"] = campaign
    if "result_stdout_tail" in document:
        judgment_kwargs["result_stdout_tail"] = document["result_stdout_tail"]
        judgment_kwargs["result_stdout_dropped_bytes"] = document[
            "result_stdout_dropped_bytes"
        ]
    if "result_stderr_tail" in document:
        judgment_kwargs["result_stderr_tail"] = document["result_stderr_tail"]
        judgment_kwargs["result_stderr_dropped_bytes"] = document[
            "result_stderr_dropped_bytes"
        ]

    reason_code = document.get("reason_code")
    verdict = Verdict(
        lane=document["lane"],
        commit=document["commit"],
        outcome=Outcome(document["outcome"]),
        reason_code=ReasonCode(reason_code) if reason_code is not None else None,
        started=document["started"],
        ended=document["ended"],
        assay_version=document["assay_version"],
        claims=claims,
        evidence=evidence,
        schema_version=document["schema_version"],
        **lane_kwargs,
        **judgment_kwargs,
    )

    expected_exit = verdict.exit_code
    if document.get("exit_code") != expected_exit:
        raise ValueError(
            f"exit_code {document.get('exit_code')!r} does not match outcome "
            f"{verdict.outcome.value}'s exit code {expected_exit}"
        )
    if lane_resolved:
        expected_modified = verdict.argv_modified
        if document.get("argv_modified") != expected_modified:
            raise ValueError(
                f"argv_modified {document.get('argv_modified')!r} does not "
                f"match bool(argv_appended) = {expected_modified}"
            )
    elif "argv_modified" in document:
        raise ValueError("argv_modified present without a resolved lane")

    _reject_unknown_keys(document, verdict.to_dict(), "top-level")
    return verdict


#: Handed to :func:`assay.mutation.judge_mutation` on the branch where its
#: own early return proves it never reads the argument. Deliberately NOT a
#: plausible-looking baseline: if that proof ever stops holding, an
#: ``AttributeError`` here is a loud, immediate failure rather than a
#: silently wrong re-derivation against a fabricated outcome.
_BASELINE_NEVER_READ = object()

#: (P21 phase-2 review) The payload-free R2 terminals a producer reaches for
#: R2's OWN reason, independently of whether the baseline passed.
#:
#: ``judge_mutation``'s ``mutation is None`` branch propagates the baseline's
#: own ``(outcome, reason_code)`` verbatim, which is correct for exactly one
#: cause: mutation testing never began because the lane's command did not
#: PASS (A-116). But ``run_lane`` renders ELEVEN other payload-free R2 claims
#: from a caught :class:`~assay.errors.AssayError` while R0 passed, and each
#: must be distinguished from that passing baseline -- otherwise ``assay run``
#: emits artifacts its own ``assay verify`` refuses. The independent
#: terminals are:
#:
#: * ``MUTATION_DISCOVERY_FAILED`` -- ``run_mutation``'s discovery boundary
#:   (P21 work item 4 / A-171), reachable today for unparseable Python.
#: * ``DIRTY_TREE`` / ``HEAD_CHANGED`` -- the post-command refusal preserves
#:   the real R0 claim and marks each higher declared claim (A-175/A-178).
#: * ``DIRTY_TREE`` / ``BASE_IS_HEAD`` -- R2's own measurability guards.
#: * ``GIT_FAILED`` -- the diff R2 resolves its targets from.
#: * ``UNREADABLE_ARTIFACT`` -- the bounded source read during target
#:   resolution (P20 work item 5).
#: * ``EXEC_FAILED`` -- a cgroup resource-limit event aborts candidate or
#:   witness execution.
#: * ``CGROUP_OBSERVATION_UNAVAILABLE`` -- B148/A-494's complete observer is
#:   unavailable after R0/R1 and before native candidates start.
#: * ``FORMAT_MISMATCH`` -- (B646) the ingested report the lane's own command
#:   wrote does not match the declared format's signature (A-007), raised by
#:   ``mutation_parsers.load_mutation_report`` and
#:   ``load_mutation_directory`` and rendered as a payload-free R2 claim.
#: * ``BAD_LANE_CONFIG`` -- (B525) the ``strict_test_selection`` refusal,
#:   raised inside the ``result.outcome is Outcome.PASS`` arm.
#: * ``LANE_TIMEOUT`` -- (B649) the lane-wide deadline ending in an R2 step
#:   after a passing R0, before a mutation payload exists.
#:
#: This is NOT a licence to accept any pairing: the STATUS is re-derived from
#: the closed vocabulary below rather than taken from the artifact, so a
#: forged ``FAIL``/``DIRTY_TREE`` or ``PASS``/``BASE_IS_HEAD`` is still
#: rejected. ``PASS`` additionally cannot reach here at all -- a payload-free
#: R2 ``PASS`` is unconstructible (``Claim.
#: _check_a_judged_status_carries_its_own_payload``).
#:
#: ``refuse_lane``'s ``BAD_LANE_CONFIG`` is NOT a whole-lane-only name. One
#: producer renders it INSIDE the ``result.outcome is Outcome.PASS`` arm --
#: B525's ``strict_test_selection`` refusal -- so an R2-only
#: ``ERROR``/``BAD_LANE_CONFIG`` beside a PASSing R0 is a truthful artifact
#: (the producer refuses after its baseline passed) and must be accepted here.
#: The ordinary baseline comparison still re-derives the WHOLE-LANE spelling
#: correctly: ``refuse_lane`` renders the identical pair on every declared
#: level, R0 included, and ``_POST_BASELINE_R2_TERMINALS``'s equal-pair
#: escape below accepts exactly that verbatim propagation.
#:
#: (P33/A-228) ``ALL_MUTANTS_EQUIVALENT`` is deliberately absent, and for
#: the opposite reason: this set exists for PAYLOAD-FREE R2 terminals, and the
#: new one is the reverse -- it is read
#: off the ``equivalent``/``killed``/``survived`` buckets and cannot exist
#: without them (``_MUTATION_ONLY_REASON_CODES`` refuses the payload-free
#: form at construction, and the schema pins it to a ``mutation`` payload and
#: rigor R2). So it never reaches the ``claim.mutation is None`` branch this
#: set guards; it is re-derived by ``judge_mutation`` below like every other
#: bucket-borne status. Adding it here would advertise a payload-free
#: spelling that no layer accepts.
_INDEPENDENT_R2_TERMINALS: frozenset[ReasonCode] = frozenset(
    {
        ReasonCode.MUTATION_DISCOVERY_FAILED,
        ReasonCode.DIRTY_TREE,
        ReasonCode.HEAD_CHANGED,
        ReasonCode.BASE_IS_HEAD,
        ReasonCode.GIT_FAILED,
        ReasonCode.UNREADABLE_ARTIFACT,
        ReasonCode.EXEC_FAILED,
        ReasonCode.CGROUP_OBSERVATION_UNAVAILABLE,
        ReasonCode.FORMAT_MISMATCH,
        # (B525) `strict_test_selection`, refused inside the PASS arm.
        ReasonCode.BAD_LANE_CONFIG,
        # (B649) The lane deadline ending in an R2 step, before a mutation
        # payload exists.
        ReasonCode.LANE_TIMEOUT,
    }
)

#: (A-245, closing A-241) The subset of the above that is independent of the
#: baseline's REASON but not of whether the baseline PASSED at all.
#:
#: ``_INDEPENDENT_R2_TERMINALS`` stopped after re-deriving the OUTCOME, so a
#: payload-free R2 claim could name any of the eleven beside any baseline -- and
#: eight of them are producible only on a branch ``run_lane`` reaches after
#: the command PASSED, because target resolution and mutation discovery are
#: both inside ``if r2_declared and result.outcome is Outcome.PASS``
#: (``runner.py``); the not-PASS arm renders
#: ``build_mutation_claim(result, None)``, which propagates the baseline's own
#: pair verbatim (A-116). So one of these eight beside a non-passing baseline
#: is a misreported reason code, and that was accepted. B652 records ONE
#: ``LANE_TIMEOUT`` cleanup path where the producer does NOT propagate R0's
#: pair, and the shape stays refused here.
#:
#: The other three are deliberately NOT here, each with a producer path that
#: renders it beside a baseline that did NOT pass -- proven by driving
#: ``run_lane``, not by reading it (``tests/core/test_runner_p23_cleanup_and_
#: budget.py``, ``tests/core/test_verify_layer_independence.py``):
#:
#: * ``GIT_FAILED`` -- ``_replace_highest_higher_rigor_claim_with_git_failed``
#:   runs on outer-scratch/snapshot cleanup failure and leaves EVERY lower
#:   completed claim (including a failed R0) exactly as it was (A-193/A-194).
#: * ``DIRTY_TREE`` / ``HEAD_CHANGED`` -- the post-command refusal keeps the
#:   REAL R0 claim and marks every other declared level (A-195/A-178), so
#:   ``R0 = FAIL/COMMAND_FAILED`` beside ``R2 = NO_MEASUREMENT/DIRTY_TREE`` is
#:   a truthful artifact.
#:
#: ``CGROUP_OBSERVATION_UNAVAILABLE`` joins this subset under B148/A-494:
#: native R2 reaches its full observer check after R0/R1 and before candidate
#: execution, so this reason is only emitted after a passing R0. ``EXEC_FAILED``
#: remains valid here when a resource-limit event invalidates candidate or
#: witness execution. When R0 does not pass, the producer propagates its own
#: pair and never starts native R2.
#:
#: ``FORMAT_MISMATCH`` joins this subset under B646, and by the same shape:
#: the ingested report is read inside the ``result.outcome is Outcome.PASS``
#: arm only, so a lane whose command did not PASS never ingests a report and
#: never renders this terminal. Beside a non-passing R0 the propagated
#: baseline pair is the only honest claim, exactly as for the natives above.
#:
#: ``LANE_TIMEOUT`` joins this subset under B649: an R2-only timeout claim is
#: accepted after a passing R0. Beside a non-passing R0 only the identical
#: pair (a whole-lane refusal) is accepted. The cleanup replacement
#: (``_replace_highest_higher_rigor_claim_with_git_failed``) can also render
#: it beside a failed R0; that shape stays refused (B652).
#:
#: A-241's own headline example was ``ERROR``/``GIT_FAILED`` against an
#: ``ERROR``/``EXEC_FAILED`` baseline. That example is WRONG -- it is exactly
#: the cleanup path above and is legitimate; the gap is real for the
#: post-baseline-only terminals below. Recorded here because the wrong example
#: is the more memorable half.
_POST_BASELINE_R2_TERMINALS: frozenset[ReasonCode] = frozenset(
    {
        ReasonCode.MUTATION_DISCOVERY_FAILED,
        ReasonCode.BASE_IS_HEAD,
        ReasonCode.UNREADABLE_ARTIFACT,
        ReasonCode.EXEC_FAILED,
        ReasonCode.CGROUP_OBSERVATION_UNAVAILABLE,
        ReasonCode.FORMAT_MISMATCH,
        # (B525) `strict_test_selection` refuses inside the same PASS arm where
        # R2 resolves its targets, so an R2-ONLY refusal is reachable only
        # after a passing baseline. The whole-lane spelling is the exception,
        # and the equal-pair escape below keeps it accepted.
        ReasonCode.BAD_LANE_CONFIG,
        # (B649) See the paragraph above this set.
        ReasonCode.LANE_TIMEOUT,
    }
)


def _outcome_owning(reason_code: ReasonCode) -> Outcome | None:
    """The single :class:`Outcome` the closed vocabulary binds *reason_code*
    to, or ``None`` if it is claimed by none.

    DERIVED from ``REASON_CODES`` rather than transcribed: every reason code
    belongs to exactly one outcome (``tests/core/test_errors.py`` proves the
    partition), so re-deriving the status is a fact lookup, not a second
    hand-maintained table that could drift from the vocabulary it checks.
    """
    for outcome, codes in REASON_CODES.items():
        if reason_code in codes:
            return outcome
    return None


def _fmt(outcome: Outcome, reason_code: ReasonCode | None) -> str:
    return f"({outcome.value}, {reason_code.value if reason_code is not None else None})"


def _check_r1_rederivation(verdict: Verdict, failures: list[str]) -> None:
    """P16 (sol finding 2, O2's first reproduction): re-derive the R1
    claim's status from its ``coverage`` payload plus ``judgment.r1``'s
    policy — never merely trust that the producer-selected status agrees
    with its own evidence. Mirrors :mod:`assay.evaluate`'s own precedence
    (unclassified > disallowed-excluded > uncovered-floor > pass) restated
    directly, rather than importing that module — see the module docstring
    for why.

    A missing ``coverage`` payload means nothing to re-derive: a legitimate
    non-R1-judged claim (NO_MEASUREMENT, or no R1 declared at all --
    including the two new payload-free A-264 terminals, which carry no
    ``coverage`` to re-derive from either). When ``coverage`` IS present,
    ``verdict.judgment.r1`` is guaranteed present too -- :meth:`~assay.
    verdict.Verdict._check_judgment_matches_claims` already refuses to
    construct a ``Verdict`` (real OR reconstructed; both go through the
    same ``__init__``) where an R1 claim carries ``coverage`` but
    ``judgment.r1`` is absent, so a second None-check here would only guard
    an unreachable branch.

    wave-1 §4/A-258: the branch-aware precedence -- a floor missed PURELY
    because of branches (zero missing LINES, at least one uncovered arc) is
    ``UNCOVERED_BRANCHES``, never ``UNCOVERED_LINES``.
    """
    claim = _claim_of(verdict, "R1")
    if claim is None or claim.coverage is None:
        return
    policy = verdict.judgment.r1
    coverage = claim.coverage
    if coverage.unclassified_lines:
        expected: tuple[Outcome, ReasonCode | None] = (
            Outcome.FAIL,
            ReasonCode.UNCLASSIFIED_LINES,
        )
    elif coverage.excluded_lines and not policy.allow_excluded:
        expected = (Outcome.FAIL, ReasonCode.EXCLUDED_LINES)
    elif coverage.pct < policy.fail_under:
        if not coverage.missing_lines and coverage.branches_covered < coverage.branches_total:
            expected = (Outcome.FAIL, ReasonCode.UNCOVERED_BRANCHES)
        else:
            expected = (Outcome.FAIL, ReasonCode.UNCOVERED_LINES)
    else:
        expected = (Outcome.PASS, None)
    if (claim.status, claim.reason_code) != expected:
        failures.append(
            f"R1 claim status {_fmt(claim.status, claim.reason_code)} "
            f"disagrees with the re-derived judgment from coverage plus "
            f"policy {_fmt(*expected)}"
        )


def _check_r2_rederivation(verdict: Verdict, failures: list[str]) -> None:
    """Re-derive the R2 claim's status from its ``mutation`` payload,
    reusing :func:`assay.mutation.judge_mutation`'s own bucket precedence
    directly rather than copying its mapping.

    ``judge_mutation``'s ``baseline`` parameter is typed as a
    ``runner.CommandResult``, but its body reads ``.outcome``/
    ``.reason_code`` ONLY on the ``mutation is None`` branch (confirmed by
    reading its source: the very first statement is
    ``if mutation is None: return baseline.outcome, baseline.reason_code``,
    an early return — when ``mutation`` is not ``None``, ``baseline`` is
    never touched). A minimal stand-in exposing exactly those two
    attributes, built from the artifact's own R0 claim, is therefore
    behaviourally exact and avoids pulling ``runner.py``'s own
    subprocess-executing import chain into an artifact validator that never
    re-runs a lane.

    That stand-in is needed ONLY for the payload-less branch. A REAL
    ``mutation`` payload is re-judged whether or not the artifact carries an
    R0 claim at all — ``rigor = ["R2"]`` is a legal lane declaration
    (:mod:`assay.config` requires only a non-empty subset of R0-R3), so
    returning early on a missing R0 sibling would have let sol finding 2's
    second contradictory artifact — a ``PASS`` with a genuine surviving
    mutant — pass unexamined simply by not declaring R0 (P16 review).

    **B050/A-427/DA-R22: the mutation floor is READ FROM THE DOCUMENT.** Up
    to v9 this check assumed ``100.0``, and the assumption held only because
    :mod:`assay.config` refused to load any other value on an ingested lane.
    v10 puts the floor on the wire (``judgment.r2.fail_under``, REQUIRED
    under ``producer = "ingested"`` and FORBIDDEN under ``"native"``), so the
    re-derivation reads it here and hands it to the same
    :func:`assay.mutation.judge_mutation`, which computes the score with the
    same :func:`assay.mutation.mutation_pct`. **No second formula anywhere**:
    a score hand-transcribed here would be a copy of the producer's
    arithmetic free to drift from it silently, and A-182's independence
    requirement is about not importing the producer's DECISION — which this
    function has always satisfied by re-deriving the status from the payload
    instead of trusting the recorded one, and still does.

    An absent ``judgment.r2``, or an absent floor on it (which is the NATIVE
    shape), means ``100.0`` — the parameter's own default, and the value a
    native run is judged at. That is not a fallback papering over an unknown:
    a native document is FORBIDDEN from recording a floor precisely because a
    native R2 has none, so reading ``None`` here is reading a fact.
    """
    claim = _claim_of(verdict, "R2")
    if claim is None:
        return
    if claim.reason_code is ReasonCode.MUTATION_UNSUPPORTED:
        # P21/A-183: capability absence is not derivable from a baseline --
        # the producer reaches it from the adapter's own marker, so the
        # honest re-derivation feeds that marker through the SAME shared
        # mapping. This is not tautological: it binds the recorded STATUS to
        # the recorded reason, so a forged `FAIL`/`MUTATION_UNSUPPORTED` (or
        # any other pairing) is caught here rather than only by the model.
        expected = judge_mutation(_BASELINE_NEVER_READ, "UNSUPPORTED")
        if (claim.status, claim.reason_code) != expected:
            failures.append(
                f"R2 claim status {_fmt(claim.status, claim.reason_code)} "
                f"disagrees with the re-derived judgment for an adapter with "
                f"no mutation implementation {_fmt(*expected)}"
            )
        return
    if claim.mutation is None and claim.reason_code in _INDEPENDENT_R2_TERMINALS:
        # (P21 phase-2 review) R2 refused for its OWN reason while the lane's
        # command may well have passed, so the baseline is not what decided
        # this claim and comparing against it rejects a truthful artifact.
        # The status is still re-derived -- from the closed vocabulary, not
        # from the document -- so only the one pairing the product can
        # actually emit is accepted.
        expected_outcome = _outcome_owning(claim.reason_code)
        if claim.status is not expected_outcome:
            failures.append(
                f"R2 claim status {_fmt(claim.status, claim.reason_code)} "
                f"pairs a refusal reason with an outcome the closed "
                f"vocabulary does not bind it to; "
                f"{claim.reason_code.value} is "
                f"{'no outcome' if expected_outcome is None else expected_outcome.value}"
            )
        # (A-245, closing A-241; B145) "Independent of the baseline's REASON"
        # is not "independent of whether the baseline ran". A non-passing R0
        # sibling cannot accompany these eight post-baseline-only terminals,
        # the producer would have propagated ITS pair verbatim instead
        # (A-116) -- so the recorded reason code is a misreport, and only the
        # OUTCOME agreeing was hiding it. B652 records ONE ``LANE_TIMEOUT``
        # cleanup path where that propagation does not happen; the shape stays
        # refused below.
        #
        # The equal-pair escape is not redundant: a whole-lane refusal
        # (`_refuse_lane_with_plan`) renders the IDENTICAL pair on every
        # declared level, R0 included, which is verbatim propagation by
        # construction. Accepting it keeps this check fail-safe against any
        # refusal path whose reason lands in this set.
        if claim.reason_code in _POST_BASELINE_R2_TERMINALS:
            r0_sibling = _claim_of(verdict, "R0")
            if (
                r0_sibling is not None
                and r0_sibling.status is not Outcome.PASS
                and (r0_sibling.status, r0_sibling.reason_code)
                != (claim.status, claim.reason_code)
            ):
                failures.append(
                    f"R2 claim status {_fmt(claim.status, claim.reason_code)} "
                    f"names a refusal reachable only after a PASSING "
                    f"baseline, but the R0 claim is "
                    f"{_fmt(r0_sibling.status, r0_sibling.reason_code)}: a "
                    f"payload-free R2 claim beside a baseline that did not "
                    f"pass must reuse the baseline's own pair verbatim"
                )
        return
    if claim.mutation is None:
        r0_claim = _claim_of(verdict, "R0")
        if r0_claim is None:
            # Nothing in the artifact records the baseline this claim reused,
            # so there is no honest comparison to make. The one status that
            # would be a contradiction regardless -- PASS -- is already
            # impossible to construct
            # (:meth:`assay.verdict.Claim._check_a_judged_status_carries_its_own_payload`).
            return
        baseline: Any = SimpleNamespace(
            outcome=r0_claim.status, reason_code=r0_claim.reason_code
        )
    else:
        # Never read on this branch; named so, rather than fabricated from a
        # claim that has nothing to do with it.
        baseline = _BASELINE_NEVER_READ
    # B050/A-427/DA-R22: the floor comes from the artifact, never from a
    # constant here. `judgment.r2` is absent on a payload-free R2 claim (those
    # branches have all returned above) and its `fail_under` is absent on
    # every NATIVE document, which the schema forbids from carrying one.
    judgment_r2 = verdict.judgment.r2 if verdict.judgment is not None else None
    recorded_floor = getattr(judgment_r2, "fail_under", None)
    fail_under = 100.0 if recorded_floor is None else float(recorded_floor)
    # B070/v11: the fifth disposition, read from the artifact for the floor's
    # own reason. It matters on exactly one branch -- a payload with zero
    # attempted and a positive `candidate_count` -- where subtracting it is
    # what tells a NATIVE pre-submission limit refusal from an INGESTED report
    # whose in-scope mutants were all invalid. `None` on every native
    # document, whose producer fork forbids the field.
    recorded_discarded = getattr(judgment_r2, "discarded", None)
    expected = judge_mutation(
        baseline,
        claim.mutation,
        fail_under=fail_under,
        discarded=0 if recorded_discarded is None else len(recorded_discarded),
    )
    if (claim.status, claim.reason_code) != expected:
        failures.append(
            f"R2 claim status {_fmt(claim.status, claim.reason_code)} "
            f"disagrees with the re-derived judgment from mutation buckets "
            f"{_fmt(*expected)} at the floor the document itself records "
            f"(judgment.r2.fail_under {fail_under})"
        )


def _judge_one_attempt(attempt: Any) -> tuple[Outcome, ReasonCode | None]:
    """A-109's per-target mapping, HAND-TRANSCRIBED (A-182).

    Up to v9 this module imported ``assay.canary.judge_canary`` directly, on
    the recorded ground that it was already pure over a reconstructed
    payload. B007/A-432 ends that: the v10 judgement is an AGGREGATION over
    an ordered array with its own bookkeeping, which is exactly the kind of
    rule A-182 says the verifier must state for itself — importing the
    producer's aggregation would make the check agree with the producer by
    construction rather than by argument.
    """
    if attempt.control_outcome is not Outcome.PASS:
        return Outcome.INCONCLUSIVE, ReasonCode.CANARY_INCONCLUSIVE
    if attempt.transformed_outcome is None:
        return Outcome.INCONCLUSIVE, ReasonCode.CANARY_INCONCLUSIVE
    if attempt.transformed_outcome in {
        Outcome.ERROR,
        Outcome.NO_MEASUREMENT,
        Outcome.BUDGET_EXCEEDED,
        Outcome.INCONCLUSIVE,
    }:
        return Outcome.INCONCLUSIVE, ReasonCode.CANARY_INCONCLUSIVE
    if attempt.transformed_outcome is Outcome.PASS:
        return Outcome.FAIL, ReasonCode.CANARY_SURVIVED
    if (
        attempt.expected_reason_code is ReasonCode.COMMAND_FAILED
        and attempt.observed_reason_code is attempt.expected_reason_code
        and attempt.cause != "receipt"
    ):
        return Outcome.INCONCLUSIVE, ReasonCode.CANARY_INCONCLUSIVE
    if attempt.observed_reason_code != attempt.expected_reason_code:
        return Outcome.FAIL, ReasonCode.CANARY_SURVIVED
    return Outcome.PASS, None


#: (B007/A-432) the R3 statuses that ARE a judgement of a canary result, and
#: are therefore re-derivable from the attempts. `BUDGET_EXCEEDED` is the one
#: non-judged status that may still carry the payload -- it is the mechanism
#: running out of budget, recorded so the untried targets stay visible.
_JUDGED_R3_STATUSES: frozenset[Outcome] = frozenset(
    {Outcome.PASS, Outcome.FAIL, Outcome.INCONCLUSIVE}
)


def _check_r3_rederivation(verdict: Verdict, failures: list[str]) -> None:
    """Re-derive the R3 claim's status from its ``canary`` payload, and check
    the aggregation BOOKKEEPING the payload asserts about itself.

    Two independent statements, both hand-transcribed (A-182, B007/A-432):

    1. **The status.** Attempts are judged in DECLARED order, and the FIRST
       decisive one wins. An ``INCONCLUSIVE`` attempt is terminal in both
       modes. Under ``any`` the first ``PASS`` decides the claim; under
       ``all`` any ``FAIL`` does; if every attempt ran under ``any`` without
       a ``PASS``, the claim is ``FAIL``/``CANARY_SURVIVED``. A
       ``BUDGET_EXCEEDED``/``LANE_TIMEOUT`` claim is exempt from the
       equality and only from it: its status comes from the mechanism, not
       from the aggregation (A-432).
    2. **The bookkeeping**, which is what makes a multi-target payload
       checkable rather than merely present: under ``any``, exactly the
       attempts up to and including the first ``PASS`` are ``attempted`` and
       every later one is ``not_attempted``/``short_circuited``; under
       ``all``, no attempt is ``short_circuited``; after a TERMINAL attempt
       every later one is ``not_attempted``. A document whose bookkeeping
       contradicts its own aggregation is refused. **The same holds for
       ``budget_exhausted`` (R-2/SF-1):** it may appear only on a
       ``BUDGET_EXCEEDED``/``LANE_TIMEOUT`` claim -- a judged status is
       unreachable once the deadline cuts a probe short -- and only as a
       trailing run: no ``attempted`` entry may follow the first
       ``budget_exhausted`` one, which is exactly where the mechanism
       stopped.

    **A FAIL under ``all`` is not terminal** (DA-R19). It decides the status
    and stops nothing: the 2N materialisation bound is deliberate, because
    naming EVERY surviving probe is the whole reason a lane declares
    several. Only ``any``'s first ``PASS`` and an ``INCONCLUSIVE`` attempt
    end the run.
    """
    claim = _claim_of(verdict, "R3")
    if claim is None or claim.canary is None:
        return
    judgment_r3 = None if verdict.judgment is None else verdict.judgment.r3
    aggregation = None if judgment_r3 is None else judgment_r3.aggregation

    status: Outcome | None = None
    reason_code: ReasonCode | None = None
    #: What ENDED the run, as opposed to what merely decided the STATUS. Only
    #: an INCONCLUSIVE attempt (terminal in both modes) and `any`'s first
    #: PASS (the short circuit) end it. A FAIL under `all` decides the claim
    #: and stops NOTHING -- DA-R19 affirms the deliberate 2N bound, because
    #: naming EVERY surviving probe is the whole reason a lane declares
    #: several -- so a later `attempted` entry after one is correct, not a
    #: contradiction.
    terminal_at: int | None = None
    first_pass_at: int | None = None
    saw_pass = False
    for index, attempt in enumerate(claim.canary.attempts):
        if attempt.disposition == "not_attempted":
            continue
        if terminal_at is not None:
            failures.append(
                f"R3 canary attempt {index} ({attempt.target}) is recorded "
                f"'attempted' after attempt {terminal_at} ended the claim -- "
                f"every target after a terminal attempt is not_attempted"
            )
            break
        attempt_status, attempt_reason = _judge_one_attempt(attempt)
        if attempt_status is Outcome.INCONCLUSIVE:
            if status is None:
                status, reason_code = attempt_status, attempt_reason
            terminal_at = index
            continue
        if attempt_status is Outcome.PASS:
            saw_pass = True
            if first_pass_at is None:
                first_pass_at = index
            if aggregation != "all":
                if status is None:
                    status, reason_code = Outcome.PASS, None
                terminal_at = index
        else:
            if aggregation != "any" and status is None:
                status, reason_code = Outcome.FAIL, ReasonCode.CANARY_SURVIVED
    if status is None:
        status, reason_code = (
            (Outcome.PASS, None) if saw_pass
            else (Outcome.FAIL, ReasonCode.CANARY_SURVIVED)
        )
    # A-432: budget exhaustion stays its OWN terminal -- `BUDGET_EXCEEDED`/
    # `LANE_TIMEOUT`, never folded into the aggregation -- and it carries the
    # payload precisely so the untried targets stay visible. Its status comes
    # from the MECHANISM, not from the attempts, so re-deriving one from them
    # and demanding equality would refuse the very document the ruling asks
    # the producer to write. The BOOKKEEPING below still applies to it in
    # full: what may not be checked is the status, not the record.
    if claim.status in _JUDGED_R3_STATUSES:
        if (claim.status, claim.reason_code) != (status, reason_code):
            failures.append(
                f"R3 claim status {_fmt(claim.status, claim.reason_code)} "
                f"disagrees with the re-derived judgment from the canary "
                f"result {_fmt(status, reason_code)}"
            )
    elif (claim.status, claim.reason_code) != (
        Outcome.BUDGET_EXCEEDED,
        ReasonCode.LANE_TIMEOUT,
    ):
        failures.append(
            f"R3 claim status {_fmt(claim.status, claim.reason_code)} "
            f"carries a canary payload, but the only non-judged status that "
            f"may is BUDGET_EXCEEDED/LANE_TIMEOUT (A-432) -- every other "
            f"refusal means no probe produced a record to report"
        )

    # R-2/SF-1: the index of the FIRST `budget_exhausted` entry, or `None` if
    # there is none. By construction (`canary.run_isolated_canaries`) every
    # `budget_exhausted` entry is a TRAILING run starting exactly where the
    # deadline cut a probe short -- nothing `attempted` can follow it.
    budget_at = min(
        (
            i
            for i, a in enumerate(claim.canary.attempts)
            if a.not_attempted_reason == "budget_exhausted"
        ),
        default=None,
    )
    for index, attempt in enumerate(claim.canary.attempts):
        if attempt.disposition == "attempted":
            if budget_at is not None and index >= budget_at:
                failures.append(
                    f"R3 canary attempt {index} ({attempt.target}) is "
                    f"recorded 'attempted' at or after attempt {budget_at}, "
                    f"where the budget ran out -- every target from there "
                    f"on is not_attempted"
                )
            continue
        why = attempt.not_attempted_reason
        if why == "short_circuited":
            if aggregation != "any":
                failures.append(
                    f"R3 canary attempt {index} ({attempt.target}) records "
                    f"not_attempted_reason 'short_circuited' under "
                    f"aggregation {aggregation!r} -- only 'any' short-circuits"
                )
            elif first_pass_at is None or index < first_pass_at:
                failures.append(
                    f"R3 canary attempt {index} ({attempt.target}) records "
                    f"'short_circuited' but no earlier attempt PASSed -- "
                    f"nothing had answered the question yet"
                )
        elif why == "earlier_target_terminal":
            if terminal_at is None or index < terminal_at:
                failures.append(
                    f"R3 canary attempt {index} ({attempt.target}) records "
                    f"'earlier_target_terminal' but no earlier attempt was "
                    f"terminal"
                )
        elif why == "budget_exhausted":
            if (claim.status, claim.reason_code) != (
                Outcome.BUDGET_EXCEEDED,
                ReasonCode.LANE_TIMEOUT,
            ):
                failures.append(
                    f"R3 canary attempt {index} ({attempt.target}) records "
                    f"not_attempted_reason 'budget_exhausted', which only "
                    f"the mechanism's own BUDGET_EXCEEDED/LANE_TIMEOUT "
                    f"terminal can produce -- a judged status is "
                    f"unreachable once the deadline cuts a probe short; "
                    f"got {_fmt(claim.status, claim.reason_code)}"
                )


def _check_r4_rederivation(verdict: Verdict, failures: list[str]) -> None:
    """Re-derive the R4 claim's status from the two recorded outcomes
    (F015/A-433, as amended by A-434 under DA-R18), hand-transcribed:

        ``PASS`` **iff** ``before_outcome != PASS`` and
        ``after_outcome == PASS``.

    Anything else is a judged ``FAIL``/``RED_FIRST_UNPROVEN`` -- both runs
    completed, so assay measured something (that the declared test does not
    discriminate the fix), which is ``CANARY_SURVIVED`` one rung down.
    Failures of the MECHANISM never reach this payload at all; they carry the
    outcome and code their own substrate raised, and a claim with no
    ``red_first`` payload is not re-derived here.
    """
    claim = _claim_of(verdict, "R4")
    if claim is None or claim.red_first is None:
        return
    payload = claim.red_first
    if payload.before_outcome is not Outcome.PASS and payload.after_outcome is Outcome.PASS:
        expected = (Outcome.PASS, None)
    else:
        expected = (Outcome.FAIL, ReasonCode.RED_FIRST_UNPROVEN)
    if (claim.status, claim.reason_code) != expected:
        failures.append(
            f"R4 claim status {_fmt(claim.status, claim.reason_code)} "
            f"disagrees with the re-derived judgment from the recorded "
            f"before/after outcomes {_fmt(*expected)}"
        )


def _check_claim_detail(verdict: Verdict, failures: list[str]) -> None:
    """(B053/DA-D2(c), A-428) ``detail``'s PRESENCE rule and its exact BYTE
    bound -- never its content.

    Stated here independently of the model and of the JSON Schema, because
    the two say different things on purpose: ``maxLength`` counts CHARACTERS
    and the ruling counts BYTES, so the document's bound is satisfied by
    every legal artifact and this is where the real one is enforced.
    """
    for claim in verdict.claims:
        if claim.detail is None:
            if claim.detail_dropped_bytes is not None:
                failures.append(
                    f"{claim.rigor} claim records detail_dropped_bytes with "
                    f"no detail -- the count describes a truncation of text "
                    f"that is not in the document"
                )
            continue
        if claim.status is Outcome.PASS:
            failures.append(
                f"{claim.rigor} claim is a PASS and carries a detail -- "
                f"detail is the refusing sentence, and a pass refused nothing"
            )
        size = len(claim.detail.encode("utf-8"))
        if size > CLAIM_DETAIL_BYTES:
            failures.append(
                f"{claim.rigor} claim detail is {size} UTF-8 bytes, over the "
                f"{CLAIM_DETAIL_BYTES}-byte bound"
            )
        if claim.detail_dropped_bytes is None:
            failures.append(
                f"{claim.rigor} claim carries a detail with no "
                f"detail_dropped_bytes -- a silently truncated sentence is "
                f"worse than no sentence"
            )


def verify_document(document: Any) -> list[str]:
    """Every reason *document* is not a valid, internally self-consistent
    verdict artifact. Empty means valid — the only condition under which
    :func:`cmd_verify` exits 0.
    """
    if not isinstance(document, dict):
        return [f"artifact must be a JSON object, got {type(document).__name__}"]

    failures: list[str] = []

    # P21/A-182: the version is checked FIRST, immediately after the
    # top-level object check and BEFORE required-field or foreign-shape
    # inspection. A sparse v2 artifact otherwise reports its missing v4
    # fields alongside the version, burying the one actionable sentence
    # under a pile of consequences of it.
    version = document.get("schema_version")
    if "schema_version" in document and version != VERDICT_SCHEMA_VERSION:
        # P16 work item 7: a foreign version is reported AS a version
        # problem and nothing else. Every later check reads a shape this
        # verifier was never written against, so continuing would bury the
        # one actionable sentence under a pile of consequences of it -- a
        # real v2 artifact otherwise reports `schema: 'excluded_lines'`,
        # a bare KeyError naming a field its producer had never heard of.
        # The artifact is REJECTED, never coerced or upgraded in place:
        # re-produce it with a matching assay (docs/DESIGN-GUIDE.md §6).
        return failures + [
            f"schema_version {version!r} is not this verifier's version "
            f"{VERDICT_SCHEMA_VERSION}: a verdict artifact is rejected, "
            f"never upgraded in place -- re-produce it with an assay whose "
            f"VERDICT_SCHEMA_VERSION is {VERDICT_SCHEMA_VERSION}"
        ]

    required = (
        "schema_version",
        "assay_version",
        "lane",
        "commit",
        "outcome",
        "exit_code",
        "started",
        "ended",
        "claims",
        "evidence",
    )
    missing_required = [key for key in required if key not in document]
    if missing_required:
        failures.append(f"missing required field(s): {missing_required}")

    outcome = _check_outcome_and_reason_code(document, failures)
    _check_exit_code(document, outcome, failures)
    _check_interval_is_ordered(document, failures)
    _check_lane_resolved_group(document, failures)
    _check_claims_cover_declared_rigor(document, failures)
    _check_evidence_covers_declared_evidence(document, failures)
    _check_outcome_agrees_with_rollup(document, outcome, failures)
    _check_judgment_matches_claims(document, failures)
    _check_snapshot_policy(document, failures)
    _check_worktree_integrity(document, failures)
    _check_r2_producer_vocabulary(document, failures)
    _check_mutation_payload_shapes(document, failures)
    _check_b106_mutation_provenance(document, failures)
    _check_v15_r2_command(document, failures)
    _check_v15_campaign(document, failures)
    _check_ingested_r2_agrees_with_its_payload(document, failures)
    _check_v20_r2_fields(document, failures)
    _check_a_judged_status_carries_its_own_payload(document, failures)
    _check_helpers_have_a_judged_claim(document, failures)

    try:
        verdict = _reconstruct_verdict(document)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        failures.append(f"schema: {exc}")
    else:
        # Stage 3 (P16): only meaningful once reconstruction produced a
        # real Verdict — re-deriving status from garbage/partial data would
        # only add a confusing second failure alongside the schema one.
        _check_r1_rederivation(verdict, failures)
        _check_r2_rederivation(verdict, failures)
        _check_r3_rederivation(verdict, failures)
        _check_r4_rederivation(verdict, failures)
        _check_claim_detail(verdict, failures)

    return failures


def verify_text(text: str) -> list[str]:
    """:func:`verify_document`, from raw JSON text — the shape both stdin
    and a file path resolve to before validation begins.

    (B075) The ``except`` tuple is the SAME three names ``attestation.py``'s
    ``parse_attestation`` and ``adjudication.py``'s ``evaluate_provenance``
    carry, and deliberately so: this is the third site of one gap, and a
    reader comparing them should find one shape rather than three variants.
    ``RecursionError`` is a ``RuntimeError`` subclass, NOT a ``ValueError``,
    and CPython raises it from ``json.loads``' recursive descent on a deeply
    nested document at the real C-stack boundary. ``ValueError`` is the
    superclass ``JSONDecodeError`` already belongs to, kept explicit for that
    same cross-site symmetry.

    This site matters most of the three. ``assay verify`` exists to read a
    verdict artifact **produced somewhere else** — "independently of how it
    was produced" is its own ``--help`` — from a path or from stdin, so its
    input is untrusted by definition, and it is the one command a consumer
    points at an artifact whose producer they are trying to check. Its
    contract for an unreadable document is already this returned failure
    list (``cmd_verify`` prints each line and exits 1); before B075 a deeply
    nested one instead crashed the process with a traceback, which a CI
    caller reads as a tooling fault rather than as a bad artifact.
    """
    try:
        document = json.loads(text)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        return [f"not valid JSON: {exc}"]
    return verify_document(document)


def build_verify_parser(subparsers: "argparse._SubParsersAction[Any]") -> None:
    verify = subparsers.add_parser(
        "verify",
        help="validate a verdict-JSON artifact independently of how it was produced",
        description=(
            "Read a verdict-JSON artifact and check it is schema-conformant "
            "and internally self-consistent. Never re-runs a lane; never the "
            "sole witness to a producer's correctness (DESIGN-GUIDE §9)."
        ),
    )
    verify.add_argument(
        "path",
        help="path to a verdict-JSON artifact, or '-' for stdin",
    )


def cmd_verify(path: str, *, stdin: TextIO, stderr: TextIO) -> int:
    text = stdin.read() if path == "-" else _read_file(path)
    if text is None:
        print(f"assay verify: cannot read {path!r}", file=stderr)
        return 1
    failures = verify_text(text)
    if not failures:
        # P3/B102: structural verification accepts a valid artifact, but it
        # must not hide that the producer overrode unignored dirt. Release
        # and attestation consumers make their own stricter refusal; this
        # command reports the fact without turning a valid JSON document into
        # a malformed one.
        try:
            document = json.loads(text)
        except (json.JSONDecodeError, ValueError, RecursionError):
            document = None
        integrity = document.get("worktree_integrity") if isinstance(document, dict) else None
        overridden = (
            integrity.get("overridden_dirty_paths")
            if isinstance(integrity, dict)
            else ()
        )
        if overridden:
            print(
                "assay verify: valid verdict overrides dirty paths; release "
                f"consumers must refuse by default: {', '.join(overridden)}",
                file=stderr,
            )
        return 0
    for failure in failures:
        print(f"assay verify: {failure}", file=stderr)
    return 1


def _read_file(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None
