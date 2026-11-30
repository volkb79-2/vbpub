"""The ``assay.toml`` loader — the config contract that refuses to invent.

The whole point of this module is stated in AGENTS.md §4.2a and applied in
DESIGN-GUIDE §5: *a default is legitimate only when it is a policy choice that
is correct in the absence of information; it is a hazard the moment it
substitutes for a fact that exists somewhere else.* All four `coverage_gate.py`
copies in the estate ship anti-pattern #1 — `default="src/nyxloom"`,
`default="topos/src/topos"`, `DEFAULT_SOURCE = "libs/common/src,…"`,
`-source internal` — and when one of those literals is wrong the gate measures
the wrong tree and **passes**.

So: this loader has **no implicit lane defaults**. Every lane value came out
of the file, except that an omitted lane ``env_passthrough`` may resolve from
an explicitly declared project ``[defaults]`` table. There are no built-in
names; :meth:`Lane.as_declared` keeps the lane table faithful to what that lane
actually declared.

The complete rejection surface, so it can be reviewed in one place:

============================  ==========================================  =======
Rule                          Rejects                                     Source
============================  ==========================================  =======
schema version                missing / non-int / not ``1``               §12
lane table                    file with no ``[lanes]``, or an empty one   §12
required lane fields          any of the eight missing                    P01a O1
closed vocabularies           ``scope`` ∉ S0-S4, ``rigor`` ∉ R0-R3,       A-053
                              ``enforcement`` ∉ {gate, advisory}
duration                      ``budget`` that does not parse              A-052
declared rigor is enforced    R1 without the five judge fields, R2        A-017,
                              without ``mutation``, R3 without            A-048
                              ``canary``
source roots                  absolute, missing, or outside the project   B141,
                              root; existing directories and files load   A-049
unknown keys                  a key assay does not understand, in a       §12
                              lane table or in ``[…judge]``
coverage format                ``judge.coverage.format`` not a key the    A-068
                              parser registry knows
============================  ==========================================  =======

One thing this loader deliberately does **not** reject, because rejecting it
would be inventing policy rather than refusing to invent values:

* a ``[…where]`` table's contents. §7: WHERE is "data assay parses and never
  interprets", permanently. It is carried through verbatim.

It *does* reject ``judge`` config for a rigor level the lane does not declare
(A-062) — ``mutation`` on a lane without ``R2``, ``fail_under`` on an R0 lane.
Inert configuration cannot fail loudly when it is wrong, and it reads to a
human exactly like the capability it is not providing.

`judge.coverage.format` is checked against :data:`assay.coverage.FORMAT_REGISTRY`
(A-068): the closed vocabulary for it is *"a key the parser registry knows"*
(§12), and that registry is imported here rather than duplicated — the same
defence against a second, driftable copy of the key list that this loader
already applies to `scope`/`rigor`/`enforcement` via their own `frozenset`s.
"""

from __future__ import annotations

import os
import math
import re
import tomllib
from dataclasses import field as dataclass_field
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from .coverage import FORMAT_REGISTRY
from .errors import LaneConfigError
# (B046) The ingested-mutation format registry, imported at module level for
# `FORMAT_REGISTRY`'s own reason (A-068): `judge.mutation.format` is closed
# against the registry's own keys, never a second hardcoded list. The package
# imports only `assay.errors` and `assay.vocabulary`, both leaves, so this
# does not open the `config -> mutation -> config` cycle that would exist if
# the registry lived in `assay.mutation`.
from .liveness import LIVENESS_AUTO, LIVENESS_FALSE, LIVENESS_TRUE, argv_invokes_pytest
from .mutation_parsers import MUTATION_FORMAT_REGISTRY
from .guards import is_nonempty_str, is_percentage, is_real, is_strict_int
from .r2_command import UnrecognizedCoverageOption, transform_argv
from .records import positional_record
# (B078) The result-report reader registry, imported at module level for
# `FORMAT_REGISTRY`'s own reason (A-068): `result_report.format` is closed
# against the registry's own keys, never a second hardcoded list that could
# let a format be declarable before its reader exists. The package imports
# nothing from assay at all, so it opens no cycle.
from .result_reports import RESULT_REPORT_FORMATS
from .vocabulary import (
    ADJUDICATED_EVIDENCE_KEYS,
    ARGV_PLACEHOLDER_CHANGED_DIFF,
    COVERAGE_PRODUCERS_BY_FORMAT,
    COVERAGE_PRODUCER_REQUIRED_FORMATS,
    MUTATION_OPERATORS,
    MUTATION_OPERATORS_BY_LANGUAGE,
    REFUSED_COVERAGE_PRODUCERS,
    STATEMENT_ATTRIBUTABLE_FORMATS_BY_LANGUAGE,
    WITHDRAWN_MUTATION_OPERATORS,
    operator_language,
)

if TYPE_CHECKING:  # pragma: no cover -- annotation-only import; importing at runtime creates a cycle
    from .isolation import SnapshotLimits

__all__ = [
    "CanaryConfig",
    "CoverageConfig",
    "ENFORCEMENTS",
    "EvidenceConfig",
    "IsolationConfig",
    "JUDGE_BASE_SOURCES",
    "JUDGE_FIELDS_BY_RIGOR",
    "JUDGE_MODES",
    "JudgeConfig",
    "LANE_FILE_NAME",
    "LANE_SCHEMA_VERSION",
    "Lane",
    "LaneFile",
    "MutationConfig",
    "REQUIRED_LANE_FIELDS",
    "RESULT_REPORT_FORMATS",
    "RIGOR_LEVELS",
    "ResultReportConfig",
    "SCOPES",
    "SNAPSHOT_HISTORIES",
    "SNAPSHOT_SELECTIONS",
    "VERIFY_CLONE_MODES",
    "MATERIALIZE_MODES",
    "find_lane_file",
    "lane_validation_warnings",
    "load_lane_file",
    "parse_duration",
]

#: P26/A-209-A-210. Duplicated verbatim from :mod:`assay.attestation` (which
#: repeats it at its own public boundary) rather than imported: config.py and
#: attestation.py stay independent readers of the same closed grammar, and
#: neither trusts the other to have already validated it. B004/A-430 reuses
#: the identical bounds for `judge.adjudication_dir` -- one grammar, shared by
#: BOTH `judge.*_dir` fields within this module (see
#: :func:`_validate_evidence_dir`), duplicated a third time only across the
#: MODULE boundary into :mod:`assay.attestation`/:mod:`assay.adjudication`.
MAX_ATTESTATION_DIR_BYTES = 4096
MAX_ATTESTATION_DIR_COMPONENTS = 128
MIN_EVIDENCE_DECLARATIONS = 1
MAX_EVIDENCE_DECLARATIONS = 64
_EVIDENCE_FIELDS: tuple[str, ...] = ("source", "key")
#: B004/A-430: widened from `{"attested"}` to include `"adjudicated"`.
#: Exported PUBLICLY (no leading underscore) so `tests/
#: test_docs_examples_and_vocabulary.py` (W7) can derive a documentation
#: vocabulary from it, the same shape A-270 check 2 already uses for
#: `SNAPSHOT_SELECTIONS`/`JUDGE_MODES`/`RIGOR_LEVELS`/`FORMAT_REGISTRY`.
EVIDENCE_SOURCES: frozenset[str] = frozenset({"attested", "adjudicated"})
_EVIDENCE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ATTESTATION_DIR_CONTROL: frozenset[str] = frozenset(
    chr(c) for c in range(0x20)
) | {chr(0x7F)}

#: A-014. The lane file is `assay.toml`, at the project root.
LANE_FILE_NAME = "assay.toml"

#: The lane-file schema this build understands. Distinct from the *verdict*
#: artifact's `schema_version` (§6), which is P01b's.
#:
#: A-269/B006(a) WI-1: bumped 1 -> 2 for `[lanes.X.isolation]`, the declared
#: repository snapshot policy. The bump is a hard cut, not additive: an old
#: missing `[isolation]` table cannot be interpreted as repository mode
#: without inventing the exact shadowing default this loader exists to
#: refuse (`config.py`'s own docstring, "a default is legitimate only when it
#: is a policy choice that is correct in the absence of information"), and an
#: old binary cannot parse the new table either. Only Assay-owned literals
#: this build itself loads and executes migrate in WI-1; `cmru/assay.toml` is
#: evaluated by a pinned v1-only binary and stays v1 until WI-6's atomic
#: consumer adoption commit.
LANE_SCHEMA_VERSION = 2

#: A-053. TESTING-METHODOLOGY §Axis 1 / §Axis 2, and §12's table.
SCOPES: frozenset[str] = frozenset({"S0", "S1", "S2", "S3", "S4"})
#: (F015/M7, A-433 under DA-R16, schema v10) ``"R4"`` — red-first
#: (fail-before/pass-after) — is the next rung of the ORDERED ladder, not a
#: new keying model: claims are keyed by ``rigor``, this tuple is what
#: canonicalises a lane's declaration (an R0-led ordered SUBSEQUENCE, so
#: ``["R0","R4"]`` is legal and declaration stays non-contiguous), and
#: ``_replace_highest_higher_rigor_claim_with_git_failed`` replaces the
#: highest declared higher-rigor claim. Red-first asserts a strictly more
#: specific property than R3's canary and needs TWO materialisations, so it
#: genuinely is the claim most dependent on cleanup.
#:
#: **The PRODUCER lands in phase 3.** Until it does, a lane that declares
#: ``"R4"`` is refused at load with a clean ``LaneConfigError`` rather than
#: accepted into a silence: :data:`JUDGE_FIELDS_BY_RIGOR` requires
#: ``red_first``, which is not yet a member of :data:`_KNOWN_JUDGE_FIELDS`,
#: so the declaration cannot be satisfied in either direction. That is
#: deliberate and is the only shape AGENTS.md §4.2a permits for a level whose
#: judge does not exist yet — an accepted-but-inert rigor level would render
#: no claim and trip A-024's coverage rule as an unhandled ValueError.
RIGOR_LEVELS: tuple[str, ...] = ("R0", "R1", "R2", "R3", "R4")
ENFORCEMENTS: frozenset[str] = frozenset({"gate", "advisory"})

#: The eight fields every lane declares at its top level, whatever its rigor.
REQUIRED_LANE_FIELDS: tuple[str, ...] = (
    "scope",
    "rigor",
    "enforcement",
    "argv",
    "env",
    "env_passthrough",
    "budget",
    "allow_argv_append",
)

_OPTIONAL_LANE_FIELDS: tuple[str, ...] = (
    "judge",
    "where",
    "isolation",
    "env_required",
    "environment_command",
    "infrastructure",
    # (B043, schema v9) the lane command's declared working directory.
    "cwd",
    # (B078) the lane's opt-in structured test-report declaration.
    "result_report",
)

INFRASTRUCTURE_SOURCES: frozenset[str] = frozenset({"required-env", "derived"})
MAX_INFRASTRUCTURE_FACTS = 64

#: (B022 item 4) bounds a single RESOLVED infrastructure value at runtime, not
#: the declared fact count above -- `resolve_command_plan` enforces this one,
#: since the value is only known once `required-env`/`derived` resolves. Keeps
#: a malformed or oversized source (e.g. a `derived:` path landing on a whole
#: file's content instead of one field) from failing late and opaquely at
#: `E2BIG` on exec; comfortably above any real fact (ports, hosts, tokens,
#: small JSON blobs) and comfortably below typical Linux `ARG_MAX`.
MAX_INFRASTRUCTURE_VALUE_BYTES = 65536

#: (B006a/A-269, §3.2) The closed `isolation.snapshot_selection` vocabulary.
#: `"repository"` materialises the whole commit; `"repository-minus-unsafe-
#: symlinks"` additionally omits exactly the declared, commit-validated
#: unsafe symlink leaves. There is no third value and no default -- an R1+
#: lane must pick one, an R0-only lane must pick none.
SNAPSHOT_SELECTIONS: frozenset[str] = frozenset(
    {"repository", "repository-minus-unsafe-symlinks"}
)

# B101: the seed is deliberately shallow unless the lane's command walks
# ancestry.  This is a lane policy, not a source-repository property; source
# shallow/promisor/alternate refusals remain owned by the Git boundary.
SNAPSHOT_HISTORIES: frozenset[str] = frozenset({"shallow", "full"})

# B222: how much of the clone proof runs for every candidate of a cheap
# (copy-on-write) workspace.  ``full`` repeats the whole template proof per
# clone and walks the complete object closure per replacement (the pre-B222
# behaviour); ``tiered`` proves the sealed template once, re-proves the clone in
# full every ``VERIFY_CLONE_FULL_EVERY`` candidates, and otherwise checks only
# the replacement's identity and the objects it adds.  The post-command dirt
# check is identical in both modes.
VERIFY_CLONE_MODES: frozenset[str] = frozenset({"tiered", "full"})

# B223: how a candidate's tree is materialized.  ``cow`` (default) is the
# per-candidate copy-on-write clone; ``tmpfs-worker`` gives each mutation
# worker one memory-backed tree that is populated once and restored in place
# after every candidate, falling back to ``cow`` whenever the tmpfs is
# unavailable or too small.  Verdict inputs are identical in both.
MATERIALIZE_MODES: frozenset[str] = frozenset({"cow", "tmpfs-worker"})
DEFAULT_TMPFS_ROOT = "/dev/shm"
DEFAULT_TMPFS_MAX_MIB = 1024

_ISOLATION_FIELDS: tuple[str, ...] = (
    "snapshot_selection",
    "snapshot_history",
    "verify_clone",
    "materialize",
    "tmpfs_root",
    "tmpfs_max_mib",
    "unsafe_symlink_omissions",
    # (B041(b), schema v9) paths symlinked IN from the invoking checkout.
    "link_paths",
)

#: (B041(b)) The bound on a declared `link_paths` list, deliberately equal to
#: `MAX_UNSAFE_SYMLINK_OMISSIONS` and deliberately declared separately. The
#: two lists mean OPPOSITE things -- one names what the snapshot left out,
#: the other what was linked in -- and a shared constant would make one bound
#: change silently move the other (A-366's own transcription reasoning, one
#: constant over).
MAX_LINK_PATHS = 64

#: (§3.2) "contains 1 through 64 strings. Empty omission mode is refused; use
#: `\"repository\"` instead." A cap, never derived from a measured repository
#: -- the same "no runtime consumer may invent a missing cap" reasoning
#: `MAX_MAX_MUTANTS` already gives one policy over.
MIN_UNSAFE_SYMLINK_OMISSIONS = 1
MAX_UNSAFE_SYMLINK_OMISSIONS = 64

#: (§3.2) The byte ceiling on one declared omission pathname, the same bound
#: `MAX_ATTESTATION_DIR_BYTES` already applies to a different declared path
#: one field over -- both exist so a pathological string cannot make the
#: loader itself the resource the config file attacks.
MAX_OMISSION_PATH_BYTES = 4096

#: A-017/A-048: declared rigor is ENFORCED, and the `judge` fields are
#: CONDITIONALLY required — an R0-only lane has no `[judge]` table at all.
#: Requirements are per DECLARED level, not per highest level, because `rigor`
#: is a *list* of independently declared methods (§6: a lane declaring
#: ["R0","R1","R2"] can pass R0, pass R1 and be INCONCLUSIVE on R2). R2 and R3
#: pull in `language` and `source_roots` because mutation and canary cannot act
#: at all without knowing the adapter and the tree they act on — A-017's own
#: rule, that a lane may not claim a level it cannot exercise.
JUDGE_FIELDS_BY_RIGOR: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "R0": (),
        "R1": (
            "language",
            "source_roots",
            "fail_under",
            "allow_excluded",
            "coverage",
            "base",
        ),
        "R2": ("language", "source_roots", "mutation", "base"),
        "R3": ("language", "source_roots", "canary"),
        # F015/A-433: the declaration red-first needs. `red_first` is NOT yet
        # in `_KNOWN_JUDGE_FIELDS` (phase 3 adds it with its producer), so an
        # R4 lane is refused at load in both directions -- omit it and the
        # required field is missing, supply it and the field is unknown. A
        # clean `LaneConfigError` either way, which is what a level whose
        # judge does not exist yet must give (AGENTS.md §4.2a).
        "R4": ("red_first",),
    }
)

_KNOWN_JUDGE_FIELDS: tuple[str, ...] = (
    "language",
    "source_roots",
    "fail_under",
    "allow_excluded",
    "coverage",
    "mutation",
    "canary",
    "base",
    "base_source",
    "mode",
    "targets",
    "require_branch",
    "allow_test_path_targets",
)

#: (B019/A-328) who owns the comparison commit a changed-line lane judges
#: against. ``"declared"`` -- the default, and the only behaviour that existed
#: before this key -- means ``judge.base`` is a fact of the lane file.
#: ``"request"`` means the lane requires changed-line judging but DELEGATES the
#: base identity to whatever gate request invokes it (``assay run
#: --request-base``), so one static lane declaration stays correct across every
#: branch and worktree while the orchestrator owns branch awareness. The two
#: are mutually exclusive: a lane declaring ``"request"`` may not also declare
#: ``judge.base``, and a run may not supply ``--request-base`` to a lane that
#: did not delegate.
JUDGE_BASE_SOURCES: frozenset[str] = frozenset({"declared", "request"})

#: (wave-1 §5, A-260) the closed `judge.mode` vocabulary. Absent means
#: `"changed_lines"` -- the only mode that existed before this wave -- so
#: `JudgeConfig.mode` stores the DECLARED value or `None`, never a filled-in
#: default: `as_declared()` stays a faithful reproduction of the file, and
#: the *effective* mode is resolved at exactly one named place
#: (:mod:`assay.runner`'s `evaluate_r1`).
JUDGE_MODES: frozenset[str] = frozenset({"changed_lines", "whole_target"})

#: The two fields every `[judge.coverage]` table must declare.
_COVERAGE_FIELDS: tuple[str, ...] = ("format", "artifact")

#: (B045, schema v9) `producer` -- the toolchain that WRITES the artifact --
#: is a THIRD key, listed separately because it is required for some formats
#: and refused for others, so it cannot join the flat required tuple above.
#: See :data:`assay.vocabulary.COVERAGE_PRODUCERS_BY_FORMAT`.
_COVERAGE_OPTIONAL_FIELDS: tuple[str, ...] = ("producer",)

# A duration is one or more <number><unit> segments in descending order, e.g.
# "5m", "90s", "1h30m". A bare number is REFUSED: unit-less is ambiguous, and
# guessing the unit is exactly the invention this loader exists to prevent.
_DURATION_RE = re.compile(
    r"^(?:(?P<h>\d+(?:\.\d+)?)h)?(?:(?P<m>\d+(?:\.\d+)?)m)?(?:(?P<s>\d+(?:\.\d+)?)s)?$"
)
_DURATION_HINT = "expected a duration such as '90s', '5m' or '1h30m'"

#: (B067) The ONE non-duration spelling ``budget`` accepts: "there is no
#: lane-wide bound; every unit of this lane's work carries its own, and
#: liveness is judged by the CALLER from the progress stream". It is a
#: closed literal, not a family (no ``"none"``, no ``""``, no ``0``), and
#: :func:`parse_duration` is never asked to interpret it -- the lane loader
#: branches on it BEFORE parsing, so the duration grammar stays exactly what
#: it was.
#:
#: **Admissible only where every unit is bounded** (see
#: :func:`_refuse_unbounded_without_unit_bounds`): an R0/R1 lane is ONE
#: command whose only bound IS ``budget``, so it is refused there by name.
#: A native R2 lane's pre-sweep baseline intentionally remains ``timeout=None``
#: under A-457; stall detection for that command belongs to the caller.
#: Stall detection is NOT assay's -- assay's job stops at emitting a rich
#: enough progress stream (B064/B065) for an external watcher (run-gate
#: RG-36) to compute staleness. assay gains no stall threshold of its own.
UNBOUNDED_BUDGET = "unbounded"

#: (B091/D-23) `judge.mutation.budget_per_candidate`'s two closed
#: non-duration spellings. "auto" derives D-17's layer-3 ceiling --
#: ``max(3 x measured baseline, baseline + 60s)`` (:func:`assay.mutation.
#: auto_budget_per_candidate_seconds`), computed once the baseline has
#: actually run, never guessed ahead of a measurement -- and is also what an
#: OMITTED key now means (B090: an r2 lane that declared none of this ran a
#: hung candidate for 37 minutes with nobody enforcing anything). "none"
#: keeps today's genuinely-unbounded candidate, as an explicit opt-out
#: rather than a silent omission, and gets a WARN at run time.
MUTATION_BUDGET_PER_CANDIDATE_AUTO = "auto"
MUTATION_BUDGET_PER_CANDIDATE_NONE = "none"


def parse_duration(text: str) -> float:
    """Parse a duration string to seconds (A-052 — at LOAD, not at run time).

    Raises :class:`ValueError` for anything that is not a positive duration.
    Callers in this module convert that into a :class:`LaneConfigError`; the
    function itself stays reusable by P07's runner.
    """
    if not isinstance(text, str):
        raise ValueError(f"duration must be a string, got {type(text).__name__}")
    match = _DURATION_RE.fullmatch(text.strip())
    if match is None or not any(match.group(g) for g in ("h", "m", "s")):
        raise ValueError(f"{text!r} is not a duration ({_DURATION_HINT})")
    seconds = (
        float(match.group("h") or 0) * 3600.0
        + float(match.group("m") or 0) * 60.0
        + float(match.group("s") or 0)
    )
    if seconds <= 0:
        raise ValueError(f"{text!r} is not a positive duration ({_DURATION_HINT})")
    return seconds


@positional_record
class CoverageConfig:
    """``[lanes.X.judge.coverage]`` — the declared format, artifact path and
    (B045, schema v9) the declared PRODUCER.

    ``producer`` is ``None`` exactly when the file omitted it, never a
    filled-in default: for ``coverage-istanbul-json`` the loader REFUSES the
    omission outright (its producers disagree, so no implied value is correct
    -- DESIGN-GUIDE §5), and for every other format ``None`` is a real,
    meaningful "not declared" that the verdict records by ABSENCE.
    """

    format: str
    artifact: str
    producer: str | None = None

    def as_declared(self) -> dict[str, Any]:
        declared: dict[str, Any] = {
            "format": self.format,
            "artifact": self.artifact,
        }
        # Omitted, never null (A-051) -- `as_declared` must compare equal to
        # tomllib's own parse of the table.
        if self.producer is not None:
            declared["producer"] = self.producer
        return declared


#: The fields a NATIVE R2 lane must declare -- assay's own execution policy.
#: Required on a native lane and REFUSED on an ingested one (B046/A-360):
#: assay chose none of them for a run it did not orchestrate.
_MUTATION_FIELDS: tuple[str, ...] = ("max_mutants", "operators")
_MUTATION_OPTIONAL_FIELDS: tuple[str, ...] = (
    "jobs_max",
    "jobs",
    "budget_per_candidate",
    "shard_index",
    "shard_count",
    # (B092) Explicit native-R2 opt-in for filtering only the frozen
    # tree-content half of `judge_sha256`.
    "identity_exclude",
    # (B091/RW-36) native-only, like the three above -- refused on an
    # ingested lane by `_load_ingested_mutation`'s own `orchestration_only`
    # set, on `budget_per_candidate`'s own footing (assay orchestrates no
    # execution at all for that producer).
    "liveness",
    "liveness_cpu_window",
    "liveness_idle_floor",
    # (B207) Candidate scheduling for parallel native R2: class factors and
    # the operator medians used as the last prediction source.
    "schedule_high_factor",
    "schedule_low_factor",
    "prediction_wall_seconds",
    "prediction_rss_bytes",
    # (WP1) Explicit native-R2 opt-in: candidate commands (never the baseline)
    # stop at the first failing test and skip coverage collection.
    "candidate_fail_fast",
    # (B525) Explicit native-R2 opt-in: an explicit test-FILE selection that
    # omits tests of the mutated code is refused instead of warned about.
    "strict_test_selection",
)

#: (B046) The fields an INGESTED R2 lane declares: which report FORMAT the
#: lane's own argv will write, WHERE it writes it, and the score floor assay
#: judges it against. `format`'s PRESENCE is the discriminator -- the runner
#: selects native vs ingested by exactly this, never by the lane's language
#: and never by sniffing the artifact.
_MUTATION_INGESTED_FIELDS: tuple[str, ...] = ("format", "artifact", "fail_under")

#: (P33/A-227/A-230b, narrowed P34/W4) the two v6 artifact fields, legal
#: ONLY on a ``judge.language = "sql"`` lane. Named separately from
#: `_MUTATION_FIELDS` so the refusal can name the specific reason (language
#: mismatch) rather than reporting an UNKNOWN key: both are refused either
#: way for a non-SQL lane, and only the message tells a reader whether the
#: field is a typo or a capability this lane's own language cannot use.
#: Through P33 both names were reserved for EVERY language (no adapter
#: shipped a producer at all); P34 lifts the refusal for `"sql"` only --
#: A-227's "the refusal for every other language must survive" stays a
#: test, never a note.
_MUTATION_SQL_ONLY_FIELDS: tuple[str, ...] = (
    "kill_signal_artifact",
    "equivalence_artifact",
)

#: (P21/A-163) the declared candidate ceiling's inclusive bounds. Required,
#: never defaulted: "no runtime consumer may invent a missing cap" is the
#: whole point -- a default cap would be a policy assay chose while looking
#: like one the lane declared, and if it were wrong nothing would fail
#: loudly (AGENTS.md 4.2a's own test).
MIN_MAX_MUTANTS = 1
MAX_MAX_MUTANTS = 10_000

#: (B026 N-5 round-3 note) `judge.mutation.shard_count`'s own bound below used
#: to reuse `MAX_MAX_MUTANTS` -- a DIFFERENT ceiling that happens to equal the
#: same 10,000 today, for its own unrelated reason (the discovery-limit
#: sentinel, `MAX_CANDIDATE_CEILING`, is `max_mutants + 1`). A shard count has
#: no relationship to a mutant-count ceiling; this constant is the one a
#: shard count should actually be checked against. Deliberately duplicated
#: from `verdict.py`'s identically-named, identically-valued constant rather
#: than imported (`verdict.py` already imports FROM this module, so the
#: reverse import would be circular) -- the same tradeoff `COMMAND_TAIL_BYTES`
#: already makes between these two modules, for the same reason.
MAX_SHARD_COUNT = 10_000


@positional_record
class MutationConfig:
    """``[lanes.X.judge.mutation]`` (P18) -- the closed R2 execution policy:
    a declared ``jobs_max`` concurrency ceiling (alias ``jobs``). The
    effective worker count defaults to one and is selected only by the CLI;
    it is never derived from the host. Ingested reports take their separate
    early-return path. The policy also requires a non-empty,
    duplicate-free, ORDER-
    preserving ``operators`` list, cross-checked at LOAD time against
    :data:`assay.mutation.MUTATION_OPERATORS` -- the same "vocabulary
    imported from its own owner, never duplicated" discipline
    :data:`assay.coverage.FORMAT_REGISTRY` already gets one field over
    (A-068). Before P18 this table was an opaque, unvalidated passthrough
    (P11/P12 owned construction/execution, not the declared policy); this
    loader is the first reader of its actual shape.
    """

    #: Runtime worker count, selected by the run path. `None` means no runtime
    #: count has been selected yet.
    jobs: int | None = None
    #: Native lane's declared concurrency ceiling, or `None` when omitted.
    jobs_max: int | None = None
    #: **Required on a NATIVE lane, `None` on an ingested one** (B046). These
    #: fields are assay's own execution policy; an ingested lane
    #: declared none of it, because Stryker's own configuration chose the
    #: mutators, concurrency, and ceiling. They are refused at LOAD
    #: with their own message, and independently forbidden on the WIRE by
    #: `JudgmentR2` -- two layers, two diagnostics, because a verdict-layer
    #: refusal is not a thing a consumer editing `assay.toml` ever sees.
    #: (P21/A-163) the declared candidate ceiling, in ``1..10_000``.
    #: ``jobs`` bounds CONCURRENCY; this bounds total work and memory, which
    #: concurrency never did (A-160's own "jobs bounds workers, not total
    #: executions"). `None` on an ingested lane -- see :attr:`jobs`.
    max_mutants: int | None = None
    operators: tuple[str, ...] | None = None
    #: (B046) The ingested report FORMAT, a
    #: :data:`assay.mutation_parsers.MUTATION_FORMAT_REGISTRY` key, or `None`
    #: on a native lane. **This field's PRESENCE is the discriminator**: the
    #: runner selects the ingested path by `format is not None` and by
    #: nothing else -- never by the lane's language (any language whose tool
    #: emits a registered format may use it) and never by sniffing the
    #: artifact (A-007).
    format: str | None = None
    #: (B046) Where the lane's own argv writes that report, project-relative
    #: like every other declared artifact path. Required with
    #: :attr:`format`, `None` without it. **Project-root-relative even on a
    #: lane declaring `cwd`** (A-369/A-271: one path grammar).
    artifact: str | None = None
    #: (B046) The mutation-score floor an ingested lane is judged against:
    #: `killed / (killed + survived)`, in percent. Required with
    #: :attr:`format` and never defaulted -- a floor assay invented would be
    #: a policy assay chose while looking like one the lane declared
    #: (DESIGN-GUIDE §5). Native R2 has no such field and needs none: it
    #: fails on any survivor at all.
    fail_under: float | None = None
    #: (B012, reshaped B091/D-23) Per-candidate wall-clock bound, as the
    #: consumer declared it -- ``None`` when the key is OMITTED, which is no
    #: longer "no bound": it now means the same as declaring
    #: :data:`MUTATION_BUDGET_PER_CANDIDATE_AUTO` explicitly, and callers
    #: that need the resolved number derive it from the measured baseline
    #: (:func:`assay.mutation.auto_budget_per_candidate_seconds`) -- this
    #: field alone can never carry it, since it is unknown until a baseline
    #: has actually run. :data:`MUTATION_BUDGET_PER_CANDIDATE_NONE` is the
    #: explicit, written-down opt-out (genuinely unbounded, WARNed at run
    #: time); any other string is a duration and bounds that one mutant's
    #: command independently, without changing the lane deadline.
    budget_per_candidate: str | None = None
    #: (B091/RW-36) ``judge.mutation.liveness``'s resolved, normalized
    #: spelling -- one of :data:`~assay.liveness.LIVENESS_AUTO`,
    #: :data:`~assay.liveness.LIVENESS_TRUE`,
    #: :data:`~assay.liveness.LIVENESS_FALSE`, or ``None`` when the key was
    #: OMITTED (which behaves identically to the explicit ``"auto"`` spelling
    #: at run time -- the same "omission is a real, meaningful default"
    #: idiom :attr:`budget_per_candidate` already established for B091). A
    #: TOML ``true``/``false`` is normalized to the matching string here, so
    #: exactly one representation of this tri-state ever exists past the
    #: loader boundary -- `assay.liveness.inject_liveness_plugin` and this
    #: field's own :meth:`as_declared` echo both read the string form only.
    liveness: str | None = None
    #: (B110-P3c) Optional declared durations. Parsed seconds remain None
    #: when the lane omits a key; the liveness module owns effective defaults.
    liveness_cpu_window: str | None = None
    liveness_idle_floor: str | None = None
    #: (B092) The explicitly declared, normalized POSIX path-glob list used
    #: only for the native-R2 tree-content identity. ``None`` means the key
    #: was omitted and preserves B088's legacy whole-tree encoding; ``()`` is
    #: an explicit empty policy and therefore uses the new filtered-domain
    #: encoding even though it excludes no paths.
    identity_exclude: tuple[str, ...] | None = None
    #: (P34/W4) SQL-only. ``None`` for every other language -- `_load_mutation`
    #: refuses either key at load for a non-``"sql"`` lane, so a non-``None``
    #: value here is only ever possible on a ``judge.language = "sql"`` lane.
    #: Optional even there: A-223b derives `kill_attribution` from this
    #: field's own presence, so "declared" is a real, meaningful choice.
    kill_signal_artifact: str | None = None
    #: (P34/W4) SQL-only, and REQUIRED once ``judge.language == "sql"``
    #: (`_load_mutation` refuses a SQL lane that omits it): without it, a
    #: mutant that never actually mutated is recorded ``survived`` rather
    #: than ``equivalent`` -- a false statement about the consumer's tests
    #: (§4.3 of the P34 carve). ``None`` for every other language.
    equivalence_artifact: str | None = None
    #: (B012) The declared zero-based shard position. ``None`` means the
    #: whole declared workload.
    #:
    #: (B026 N-5, decided 2026-08-25) **Reserved for future use -- read by
    #: nothing in `runner.py`/`mutation.py` today.** The lane declaration is
    #: validated and echoed back by `as_declared()` (round-tripping what a
    #: consumer wrote), but the shard actually EXECUTED and recorded in
    #: `judgment.r2.shard_index`/`shard_count` always comes from the `--shard`
    #: CLI flag alone, never from here. Declaring these two fields with no
    #: `--shard` flag on the invocation runs the WHOLE workload, silently --
    #: this is not a bug to fix by wiring them as a `--shard` default (that
    #: would be a real behavior change, decided against here) so much as a
    #: capability this build has not built yet; kept declared/validated
    #: rather than removed so a future package can wire them without a lane
    #: schema migration.
    shard_index: int | None = None
    #: (B012) The declared shard cardinality; required with ``shard_index``.
    #: See the B026 N-5 note on ``shard_index`` above -- identically inert.
    shard_count: int | None = None
    #: (B207) Class factors for two-ended-matching dispatch: a candidate is
    #: high above ``schedule_high_factor * p95(mode)`` of predicted RSS and low
    #: below ``schedule_low_factor * median(mode)``. ``None`` means the default
    #: (1.5 and 0.5). They only order work; they never change a result.
    schedule_high_factor: float | None = None
    schedule_low_factor: float | None = None
    #: (B207) Operator-declared medians, the last prediction source before
    #: canonical order: wall seconds and peak RSS bytes of a typical candidate.
    prediction_wall_seconds: float | None = None
    prediction_rss_bytes: int | None = None
    #: (WP1) Opt-in, native pytest lanes only. When ``True`` every CANDIDATE
    #: command runs the declared argv minus its pytest-cov options plus
    #: ``-x -p no:pytest_cov``, so a mutant stops at its first failing test
    #: and pays no coverage cost. The baseline (R0/R1) is untouched. Part of
    #: the judge identity, so flipping it invalidates resume records.
    candidate_fail_fast: bool = False
    #: (B525) Opt-in, native pytest lanes only. The default (`False`) WARNS
    #: before any mutant runs when the lane's explicit test-file selection
    #: omits a test file of the judged commit that imports a mutated target;
    #: `True` refuses `ERROR`/`BAD_LANE_CONFIG` with the same text instead.
    #: A directory selection has nothing to omit, so the loader accepts the
    #: key there and it has nothing to check; on an argv with no positional
    #: test file it is accepted too and has nothing to check. It refuses it
    #: where the check cannot run at all, so the key is never silently
    #: ineffective.
    strict_test_selection: bool = False
    #: (B207) Runtime admission budget in bytes, selected by the run path
    #: (``--memory-budget-bytes``), never declared in a lane file.
    memory_budget_bytes: int | None = None

    @property
    def liveness_cpu_window_s(self) -> float | None:
        return (
            None
            if self.liveness_cpu_window is None
            else parse_duration(self.liveness_cpu_window)
        )

    @property
    def liveness_idle_floor_s(self) -> float | None:
        return (
            None
            if self.liveness_idle_floor is None
            else parse_duration(self.liveness_idle_floor)
        )

    @property
    def is_ingested(self) -> bool:
        """(B046) Whether this lane's R2 evidence is INGESTED rather than
        computed by assay's own engine.

        Derived from :attr:`format`'s presence -- the one discriminator --
        rather than stored, so no artifact can exist in which the flag and the
        fields disagree (A-036's own deriving-removes-the-disagreement rule).
        """
        return self.format is not None

    def as_declared(self) -> dict[str, Any]:
        if self.is_ingested:
            payload = {
                "format": self.format,
                "artifact": self.artifact,
                "fail_under": self.fail_under,
            }
            if self.kill_signal_artifact is not None:
                payload["kill_signal_artifact"] = self.kill_signal_artifact
            return payload
        payload: dict[str, Any] = {
            "jobs_max": self.jobs_max,
            "max_mutants": self.max_mutants,
            "operators": list(self.operators or ()),
        }
        if self.jobs_max is None:
            del payload["jobs_max"]
        if self.candidate_fail_fast:
            payload["candidate_fail_fast"] = True
        if self.strict_test_selection:
            payload["strict_test_selection"] = True
        # (P34/W4) Declared value or omitted, never null (A-051) -- present
        # only for the SQL lane that actually named it.
        if self.kill_signal_artifact is not None:
            payload["kill_signal_artifact"] = self.kill_signal_artifact
        if self.equivalence_artifact is not None:
            payload["equivalence_artifact"] = self.equivalence_artifact
        if self.budget_per_candidate is not None:
            payload["budget_per_candidate"] = self.budget_per_candidate
        if self.liveness is not None:
            payload["liveness"] = self.liveness
        if self.liveness_cpu_window is not None:
            payload["liveness_cpu_window"] = self.liveness_cpu_window
        if self.liveness_idle_floor is not None:
            payload["liveness_idle_floor"] = self.liveness_idle_floor
        if self.identity_exclude is not None:
            payload["identity_exclude"] = list(self.identity_exclude)
        if self.shard_index is not None and self.shard_count is not None:
            payload["shard_index"] = self.shard_index
            payload["shard_count"] = self.shard_count
        for key in (
            "schedule_high_factor",
            "schedule_low_factor",
            "prediction_wall_seconds",
            "prediction_rss_bytes",
        ):
            if getattr(self, key) is not None:
                payload[key] = getattr(self, key)
        return payload


_CANARY_FIELDS: tuple[str, ...] = (
    "mechanism",
    "target",
    "targets",
    "aggregation",
    "budget_per_attempt",
)


@positional_record
class CanaryConfig:
    """``[lanes.X.judge.canary]`` (P19, B007/A-432) -- the closed R3
    declaration: which :mod:`assay.canary` mechanism to attempt, and which
    source file(s) to attempt it against.

    Before P19 this table was opaque and unvalidated (A-106: P09 built the
    mechanism, not the config reader for it); this loader is the first
    reader of its actual shape. ``target`` is the DECLARED string, verbatim
    and PROJECT-relative -- the same spelling :attr:`CoverageConfig.artifact`
    already uses, and the one :func:`~assay.canary.run_python_canary` already
    expects (A-145: repo-relative and project-relative are two spellings of
    the same file, and this loader speaks the project-relative one).

    **B007/A-432 adds the PLURAL spelling, additively:
    ``LANE_SCHEMA_VERSION`` stays 2.** ``targets`` is an ORDERED list of the
    same project-relative spelling, 1..:data:`~assay.verdict.
    MAX_CANARY_TARGETS`, duplicates refused; ``aggregation`` is the CLOSED
    ``"any"``/``"all"`` policy over it. **Exactly one of ``target`` /
    ``targets`` is declared**, never both and never neither, so every
    existing single-target R3 lane keeps loading BYTE-unchanged;
    ``aggregation`` is REQUIRED with ``targets`` and FORBIDDEN with
    ``target`` -- with one declared target ``any`` and ``all`` denote the
    same function, and writing one anyway would record a policy the lane
    never stated (DESIGN-GUIDE §5).

    :meth:`as_declared` reproduces exactly what was WRITTEN, so a
    single-target lane's rendered declaration is byte-unchanged from v9;
    :attr:`declared_targets` is the one place the two spellings become the
    single ordered list every producer downstream consumes.
    """

    mechanism: str
    target: str | None = None
    #: (B007/A-432) the ordered plural spelling, or ``None`` when the lane
    #: declared the singular one. Never both.
    targets: tuple[str, ...] | None = None
    #: (B007/A-432) ``"any"`` or ``"all"``, present iff :attr:`targets` is.
    aggregation: str | None = None
    #: (B067) The declared per-ATTEMPT wall-clock bound: one attempt is one
    #: declared target's whole probe -- its control materialisation, its
    #: control run, and its transformed run -- which is the unit
    #: :func:`assay.canary.run_isolated_canary` owns end to end and the unit
    #: :class:`~assay.verdict.CanaryAttempt` records. ``None`` preserves the
    #: pre-B067 behaviour exactly (every attempt bounded only by the lane
    #: deadline); a declared value tightens the deadline in force FOR THAT
    #: ATTEMPT to whichever of the two is nearer, so a numeric ``budget``
    #: still wins when it is the smaller. **Required when the lane declares
    #: ``budget = "unbounded"`` and R3** -- that is the whole point of the
    #: field: ``unbounded`` is admissible only where every unit carries its
    #: own bound.
    budget_per_attempt: str | None = None

    def __post_init__(self) -> None:
        # A structural invariant, not a config diagnostic: the LOADER states
        # the message a lane author reads. This is the guard that keeps a
        # hand-built `CanaryConfig` (every test that builds one, and every
        # future caller) from constructing the shape the loader refuses.
        if (self.target is None) == (self.targets is None):
            raise ValueError(
                f"CanaryConfig declares exactly one of target/targets, got "
                f"target={self.target!r}, targets={self.targets!r}"
            )
        if self.targets is not None and not self.targets:
            raise ValueError("CanaryConfig's targets list is empty")
        if (len(self.declared_targets) > 1) != (self.aggregation is not None):
            raise ValueError(
                f"CanaryConfig's aggregation is present iff more than one "
                f"target is declared, got targets={self.declared_targets!r}, "
                f"aggregation={self.aggregation!r}"
            )

    @property
    def declared_targets(self) -> tuple[str, ...]:
        """The ORDERED target list either spelling denotes (B007/A-432).

        The singular declaration normalises to a one-element list -- a
        spelling normalisation of the kind ``wire_path`` already performs,
        not a value assay chose -- so no producer downstream ever branches
        on which spelling the lane used.
        """
        if self.targets is not None:
            return self.targets
        assert self.target is not None  # __post_init__'s own invariant
        return (self.target,)

    def as_declared(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"mechanism": self.mechanism}
        if self.target is not None:
            payload["target"] = self.target
        else:
            payload["targets"] = list(self.targets or ())
            payload["aggregation"] = self.aggregation
        # (B067) Declared value or omitted, never null (A-051) -- so an R3
        # lane written before this field existed still round-trips
        # BYTE-unchanged through `as_declared`.
        if self.budget_per_attempt is not None:
            payload["budget_per_attempt"] = self.budget_per_attempt
        return payload

    @property
    def budget_per_attempt_seconds(self) -> float | None:
        """(B067) :attr:`budget_per_attempt` in seconds, or ``None``.

        Parsed on demand rather than stored beside the declaration: the
        loader has already proven the string parses (it refuses the lane
        otherwise), and keeping ONE field means a declaration and its
        derived number can never disagree the way ``budget``/
        ``budget_seconds`` deliberately can (A-052 keeps that pair only
        because the verbatim declaration is itself recorded).
        """
        if self.budget_per_attempt is None:
            return None
        return parse_duration(self.budget_per_attempt)


@positional_record
class EvidenceConfig:
    """``judge.evidence[]`` (P26/A-209, widened B004/A-430) -- one declared
    Tier-3 (``"attested"``) or Tier-2 (``"adjudicated"``) identity.

    Exactly ``source``/``key``; ``source`` is one of :data:`EVIDENCE_SOURCES`.
    Up to v9 the only declarable value was ``"attested"`` (the adjudicated
    sibling had no loader, A-085) -- B004 gives it one
    (:func:`assay.adjudication.load_adjudicated_evidence`). Reproduces the
    parsed TOML entry exactly via :meth:`as_declared`, the same mechanical
    no-invented-default proof :meth:`Lane.as_declared` already gives the rest
    of the file.
    """

    source: str
    key: str

    def as_declared(self) -> dict[str, str]:
        return {"source": self.source, "key": self.key}


@positional_record
class JudgeConfig:
    """``[lanes.X.judge]`` — HOW to judge (D7's second question, A-015).

    Every field is ``None`` when the lane did not declare it. ``None`` here
    means *absent from the file*, never *assay chose this*.
    """

    language: str | None
    #: exactly the strings the file declared, in file order
    source_roots: tuple[str, ...] | None
    #: those strings resolved against the project root (A-049), each verified
    #: to be an existing directory or file (A-016/B141)
    source_root_paths: tuple[Path, ...] | None
    fail_under: float | None
    allow_excluded: bool | None
    coverage: CoverageConfig | None
    #: the closed R2 execution policy (P18) -- ``None`` when the lane does
    #: not declare R2 at all.
    mutation: MutationConfig | None
    #: the closed R3 declaration (P19) -- ``None`` when the lane does not
    #: declare R3 at all.
    canary: CanaryConfig | None
    #: (P17) the declared comparison ref R1/R2 diff against -- a git
    #: revision expression (branch name, tag, SHA...), resolved at RUN time
    #: (:func:`assay.git.resolve_base`/:func:`assay.measurability.
    #: check_base_is_head`), never guessed here. Required, never defaulted
    #: to "main" or another assumed ref (A-018's own "no invented values").
    base: str | None
    #: (P26/A-209, widened B004/A-430 to a PER-SOURCE rule) Tier-3
    #: ``attestation_dir`` is present iff `evidence` declares at least one
    #: `source="attested"` entry; Tier-2 `adjudication_dir` is present iff it
    #: declares at least one `source="adjudicated"` entry. A lane may declare
    #: both dirs, one, or neither. Separate from computed rigor (§3):
    #: declaring these never satisfies nor requires a computed ``judge``
    #: field.
    attestation_dir: str | None = None
    #: (B004/A-430) Tier-2's directory, the `adjudication_dir` half of the
    #: pair above.
    adjudication_dir: str | None = None
    evidence: tuple[EvidenceConfig, ...] | None = None
    #: (wave-1 §5, A-260) the declared R1 mode, verbatim -- `None` when the
    #: file omits `judge.mode`, which means `"changed_lines"`. Never
    #: defaulted here: the loader stores exactly what the file said, and
    #: `evaluate_r1` resolves the effective mode at exactly one named place.
    mode: str | None = None
    #: (wave-1 §5) the declared `judge.targets`, canonical project-relative
    #: spellings in file order -- `None` iff the lane is not `whole_target`
    #: mode (`targets` is refused at load otherwise).
    targets: tuple[str, ...] | None = None
    #: (wave-1 §4, A-259) the declared `judge.require_branch` -- `None` when
    #: the file omits it, which means `false`. Legal only on a lane
    #: declaring R1.
    require_branch: bool | None = None
    #: (B074) the declared `judge.allow_test_path_targets` -- `None` when the
    #: file omits it, which means `false`. Legal only on an R1 lane in
    #: `whole_target` mode. It relaxes the test-path gate applied to an
    #: EXPLICITLY DECLARED target at BOTH whole-target tiers -- `evaluate.
    #: _resolve_whole_target` (R1 coverage) and `runner.
    #: _mutation_targets_whole` (R2 mutation) -- which resolve the same
    #: `judge.targets` list, so one declaration governs both and they cannot
    #: disagree about it. Nothing else reads it; the SWEEP-side test-path
    #: exclusions are not overridable. Stored as declared, never defaulted
    #: here.
    allow_test_path_targets: bool | None = None
    #: (B019/A-328) the declared `judge.base_source`, verbatim -- `None` when
    #: the file omits it, which means `"declared"`. Stored as declared, never
    #: defaulted here, exactly as `mode` is: the loader records what the file
    #: said and `runner.resolve_base_declaration` resolves the effective
    #: policy at exactly one named place.
    base_source: str | None = None

    def as_declared(self) -> dict[str, Any]:
        declared: dict[str, Any] = {}
        if self.language is not None:
            declared["language"] = self.language
        if self.source_roots is not None:
            declared["source_roots"] = list(self.source_roots)
        if self.fail_under is not None:
            declared["fail_under"] = self.fail_under
        if self.allow_excluded is not None:
            declared["allow_excluded"] = self.allow_excluded
        if self.coverage is not None:
            declared["coverage"] = self.coverage.as_declared()
        if self.mutation is not None:
            declared["mutation"] = self.mutation.as_declared()
        if self.canary is not None:
            declared["canary"] = self.canary.as_declared()
        if self.base is not None:
            declared["base"] = self.base
        if self.base_source is not None:
            declared["base_source"] = self.base_source
        if self.mode is not None:
            declared["mode"] = self.mode
        if self.targets is not None:
            declared["targets"] = list(self.targets)
        if self.require_branch is not None:
            declared["require_branch"] = self.require_branch
        if self.allow_test_path_targets is not None:
            declared["allow_test_path_targets"] = self.allow_test_path_targets
        if self.attestation_dir is not None:
            declared["attestation_dir"] = self.attestation_dir
        if self.adjudication_dir is not None:
            declared["adjudication_dir"] = self.adjudication_dir
        if self.evidence is not None:
            declared["evidence"] = [item.as_declared() for item in self.evidence]
        return declared


def _validate_omission_path(value: Any, *, where: str, field: str) -> str:
    """One declared ``unsafe_symlink_omissions`` entry (§3.2's own order):
    require a ``str``; require it non-empty; refuse a leading ``/``; require
    strict UTF-8 encoding of at most :data:`MAX_OMISSION_PATH_BYTES` bytes;
    split the raw value on ``/``; and refuse if any component is ``''``,
    ``.``, ``..``, or ``.git``, or contains a backslash or NUL.

    There is deliberately no second ``PurePosixPath(value).as_posix() ==
    value`` branch: every spelling this rejects (``./x``, ``x//y``, ``x/``)
    is already refused by its OWN component landing in the forbidden set
    above (a leading ``.`` component, an empty component from a doubled or
    trailing slash), so equality to that round-trip is a THEOREM of the
    accepted grammar, not a separate check -- proved for every accepted path
    by the accept-side matrix in ``tests/core/test_config_snapshot_selection.py``,
    never by an unreachable extra refusal branch here.
    """
    if not isinstance(value, str):
        raise LaneConfigError(f"{where}: {field} must be a string, got {_type_name(value)}")
    if not value:
        raise LaneConfigError(f"{where}: {field} must not be empty")
    if value.startswith("/"):
        raise LaneConfigError(f"{where}: {field} {value!r} must not be absolute")
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise LaneConfigError(
            f"{where}: {field} {value!r} cannot be encoded as strict UTF-8: {exc}"
        ) from exc
    if len(encoded) > MAX_OMISSION_PATH_BYTES:
        raise LaneConfigError(
            f"{where}: {field} {value!r} is {len(encoded)} UTF-8 bytes, exceeding "
            f"the {MAX_OMISSION_PATH_BYTES}-byte ceiling"
        )
    for component in value.split("/"):
        if (
            component in ("", ".", "..", ".git")
            or "\\" in component
            or "\x00" in component
        ):
            raise LaneConfigError(
                f"{where}: {field} {value!r} has an invalid path component "
                f"{component!r}; a component must not be empty, '.', '..', "
                f"'.git', or contain a backslash or NUL"
            )
    return value


#: (B078) The keys ``[lanes.X.result_report]`` accepts -- both REQUIRED. A
#: format with no path names nothing to read and a path with no format cannot
#: be parsed, so neither has a meaning on its own and there is no defaulting
#: that would be "correct in the absence of information" (this module's own
#: rule for when a default is legitimate).
_RESULT_REPORT_FIELDS: tuple[str, ...] = ("format", "path")


@positional_record
class ResultReportConfig:
    """``[lanes.X.result_report]`` (B078) -- the lane's opt-in declaration of
    a structured test report R0 may consult INSTEAD of the wrapped command's
    raw exit code.

    Opt-in per lane, and never assay's default (SR-1): a lane that omits this
    table is governed by A-073's exit-code rule exactly as it always was.
    That is the safety property the whole design rests on -- A-073 exists
    because "an ordinary non-zero exit is a judged R0 FAIL, never a universal
    PASS" closes a whole class of silently-waved-away failures, and reversing
    it as a DEFAULT would reopen precisely that hazard.

    The nesting mirrors ``[lanes.X.isolation]``/``[lanes.X.judge.coverage]``
    one field over rather than inventing a second convention.
    """

    #: closed against :data:`assay.result_reports.RESULT_REPORT_FORMATS`
    #: (A-007: declared, never sniffed -- the same rule
    #: ``judge.coverage.format`` follows).
    format: str
    #: forward-slash, relative to the directory the lane's command RUNS in
    #: (the lane's ``cwd`` when it declares one, the project root otherwise),
    #: because that is the directory the test runner's own ``--outputFile``
    #: resolves against. Grammar-checked at load
    #: (:func:`_validate_omission_path`); the live filesystem is never touched
    #: here, because this path is an OUTPUT the lane's own command writes and
    #: need not exist when ``assay.toml`` loads -- exactly
    #: :func:`_validate_artifact_path`'s own timing argument (A-048).
    path: str

    def as_declared(self) -> dict[str, Any]:
        return {"format": self.format, "path": self.path}


def _load_result_report(value: Any, where: str) -> ResultReportConfig | None:
    """``[lanes.X.result_report]`` (B078), or ``None`` when the lane omitted
    it -- which is the overwhelmingly common case and must stay free.

    Validated the way every other lane sub-table is: a table, no unknown
    keys, every required key present, and each value checked against the
    closed vocabulary or path grammar it belongs to. Containment is a
    property of the accepted SPELLING here (no absolute path, no ``..``,
    ``.``, ``.git`` or empty component), not of a resolve-and-compare against
    a root: the root this path is relative to is the lane's RUN directory,
    which for a snapshot lane does not exist until the run, so there is
    nothing to resolve against at load time. The runtime read goes through
    :func:`assay.safeio.reserve_output`, whose descriptor-relative,
    ``O_NOFOLLOW`` walk is what refuses a symlinked component -- the half a
    lexical grammar structurally cannot see.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: 'result_report' must be a table, got {_type_name(value)}"
        )
    unknown = sorted(set(value) - set(_RESULT_REPORT_FIELDS))
    if unknown:
        raise LaneConfigError(
            f"{where}: 'result_report' has unknown key(s): {', '.join(unknown)}; "
            f"expected only: {', '.join(_RESULT_REPORT_FIELDS)}"
        )
    for field in _RESULT_REPORT_FIELDS:
        if field not in value:
            raise LaneConfigError(
                f"{where}: 'result_report' is missing required field {field!r}; "
                f"a report declaration needs both the format to parse and the "
                f"path to read"
            )
    report_format = _as_str(value["format"], where, "result_report.format")
    if report_format not in RESULT_REPORT_FORMATS:
        raise LaneConfigError(
            f"{where}: 'result_report.format' must be one of "
            f"{sorted(RESULT_REPORT_FORMATS)}, got {report_format!r}"
        )
    # A directory-artifact format (`cargo-mutants-outcomes`) is declarable since
    # U5a, but only on a lane whose `judge.mutation` ingests the same format:
    # the runner reserves `<out>` once for both R0 and R2 and the freshness
    # window needs that reservation. That pairing is a CROSS-FIELD rule and is
    # checked in `_check_cargo_mutants_lane`, where both tables are in scope.
    path = _validate_omission_path(
        value["path"], where=where, field="result_report.path"
    )
    return ResultReportConfig(format=report_format, path=path)


@positional_record
class IsolationConfig:
    """``[lanes.X.isolation]`` (B006a/A-269, §3.2) -- the declared repository
    snapshot materialisation policy for an R1/R2/R3 lane. A POLICY object,
    never a Git fact: it says what Assay was TOLD to omit, not that a commit
    was inspected (that is P22/WI-2's job, in :mod:`assay.isolation`).

    Both constructor arguments are REQUIRED, on the loaded and the directly
    constructed path alike -- ``__post_init__`` runs the identical closed
    grammar either way, so a direct caller cannot construct a shape the
    loader would have refused. Under ``"repository"`` the caller supplies the
    derived internal empty tuple explicitly; there is no default that would
    let one meaning of "no omissions" and one meaning of "not declared"
    collapse into the same absent value.
    """

    snapshot_selection: str
    unsafe_symlink_omissions: tuple[str, ...]
    #: B101: default seed history policy.  ``shallow`` carries only the
    #: judged commit and the already-resolved comparison base; ``full`` is an
    #: explicit opt-in for commands that walk ancestry.
    snapshot_history: str = "shallow"
    #: Preserve whether TOML explicitly wrote the native default so
    #: ``as_declared`` remains an exact projection of the lane table.
    snapshot_history_declared: bool = dataclass_field(
        default=False, repr=False, compare=False
    )
    #: (B041(b), schema v9) Repo-top-relative directories symlinked from the
    #: INVOKING CHECKOUT into every snapshot this lane creates, immediately
    #: after ``read-tree`` and before any command runs. Empty -- the only
    #: value that existed before v9 -- means the snapshot is purely committed
    #: objects.
    #:
    #: Defaulted, unlike this class's other two fields, and for a reason that
    #: does not apply to them: ``unsafe_symlink_omissions`` has two meanings
    #: for "empty" (``repository`` mode's *derived* empty and an omission
    #: mode's *refused* empty), which is why it may not default. ``link_paths``
    #: has exactly one -- nothing was linked -- so a default cannot collapse
    #: two states here.
    #:
    #: **Independent of ``snapshot_selection``** (A-366): linking content IN
    #: is orthogonal to the unsafe-symlink omission policy, and a lane may
    #: declare this under either selection.
    link_paths: tuple[str, ...] = ()
    #: (B222) ``tiered`` (default) or ``full``; see :data:`VERIFY_CLONE_MODES`.
    #: Declared by the lane only when it is not the default, so a lane that
    #: never mentions it keeps an unchanged declaration.
    verify_clone: str = "tiered"
    #: (B223) ``cow`` (default) or ``tmpfs-worker``; see
    #: :data:`MATERIALIZE_MODES`.  ``tmpfs_root`` is the memory-backed
    #: directory worker trees live under and ``tmpfs_max_mib`` bounds one
    #: tree; both are declared only when not the default.
    materialize: str = "cow"
    tmpfs_root: str = DEFAULT_TMPFS_ROOT
    tmpfs_max_mib: int = DEFAULT_TMPFS_MAX_MIB

    def __post_init__(self) -> None:
        where = "IsolationConfig"
        if (
            not isinstance(self.materialize, str)
            or self.materialize not in MATERIALIZE_MODES
        ):
            raise LaneConfigError(
                f"{where}: 'materialize' must be one of "
                f"{sorted(MATERIALIZE_MODES)}, got {self.materialize!r}"
            )
        if (
            not isinstance(self.tmpfs_root, str)
            or not self.tmpfs_root.startswith("/")
            or ".." in self.tmpfs_root.split("/")
        ):
            raise LaneConfigError(
                f"{where}: 'tmpfs_root' must be an absolute path without "
                f"'..', got {self.tmpfs_root!r}"
            )
        if (
            isinstance(self.tmpfs_max_mib, bool)
            or not isinstance(self.tmpfs_max_mib, int)
            or self.tmpfs_max_mib < 1
        ):
            raise LaneConfigError(
                f"{where}: 'tmpfs_max_mib' must be a positive integer, got "
                f"{self.tmpfs_max_mib!r}"
            )
        if (
            not isinstance(self.verify_clone, str)
            or self.verify_clone not in VERIFY_CLONE_MODES
        ):
            raise LaneConfigError(
                f"{where}: 'verify_clone' must be one of "
                f"{sorted(VERIFY_CLONE_MODES)}, got {self.verify_clone!r}"
            )
        if (
            not isinstance(self.snapshot_history, str)
            or self.snapshot_history not in SNAPSHOT_HISTORIES
        ):
            raise LaneConfigError(
                f"{where}: 'snapshot_history' must be one of "
                f"{sorted(SNAPSHOT_HISTORIES)}, got {self.snapshot_history!r}"
            )
        self._check_link_paths(where)
        if (
            not isinstance(self.snapshot_selection, str)
            or self.snapshot_selection not in SNAPSHOT_SELECTIONS
        ):
            raise LaneConfigError(
                f"{where}: 'snapshot_selection' must be one of "
                f"{sorted(SNAPSHOT_SELECTIONS)}, got {self.snapshot_selection!r}"
            )
        if self.snapshot_selection == "repository":
            if self.unsafe_symlink_omissions != ():
                raise LaneConfigError(
                    f"{where}: 'unsafe_symlink_omissions' is forbidden under "
                    f"snapshot_selection = 'repository'; declare "
                    f"'repository-minus-unsafe-symlinks' to name omissions"
                )
            return

        # snapshot_selection == "repository-minus-unsafe-symlinks"
        count = len(self.unsafe_symlink_omissions)
        if not (MIN_UNSAFE_SYMLINK_OMISSIONS <= count <= MAX_UNSAFE_SYMLINK_OMISSIONS):
            raise LaneConfigError(
                f"{where}: 'unsafe_symlink_omissions' must declare "
                f"{MIN_UNSAFE_SYMLINK_OMISSIONS}..{MAX_UNSAFE_SYMLINK_OMISSIONS} "
                f"entries under snapshot_selection = "
                f"'repository-minus-unsafe-symlinks', got {count}; empty omission "
                f"mode is refused -- use 'repository' instead"
            )
        encoded: list[bytes] = []
        for index, item in enumerate(self.unsafe_symlink_omissions):
            validated = _validate_omission_path(
                item, where=where, field=f"unsafe_symlink_omissions[{index}]"
            )
            encoded.append(validated.encode("utf-8"))
        for previous, current in zip(encoded, encoded[1:]):
            if not previous < current:
                raise LaneConfigError(
                    f"{where}: 'unsafe_symlink_omissions' must be strictly "
                    f"ascending by the UTF-8 bytes of the canonical spelling, "
                    f"got {list(self.unsafe_symlink_omissions)}; the loader does "
                    f"not silently sort a declared list"
                )

    def _check_link_paths(self, where: str) -> None:
        """(B041(b) rule 1, the SPELLING half) -- the grammar, the bound and
        the strict ascending order.

        EXISTENCE is deliberately not checked here, and that is the one place
        this key departs from `cwd` beside it. B041(b)'s own contract makes an
        absent link path ``NO_MEASUREMENT``/``MISSING_EXTERNAL_TOOL`` -- "a
        declared prerequisite the environment did not provide" -- not
        ``BAD_LANE_CONFIG``, because the whole point of the key is that the
        directory is built by the ENVIRONMENT (an image-baked ``npm ci``, a
        mounted cache) rather than committed. The same lane file is correct on
        a machine that has run the install and incorrect on one that has not,
        so the lane file is not what is wrong, and refusing it at load would
        misname the fault. :mod:`assay.isolation` checks existence at
        materialisation, where the environment is actually in view.
        """
        if not isinstance(self.link_paths, tuple):
            raise LaneConfigError(
                f"{where}: 'link_paths' must be a tuple, got {self.link_paths!r}"
            )
        if len(self.link_paths) > MAX_LINK_PATHS:
            raise LaneConfigError(
                f"{where}: 'link_paths' declares {len(self.link_paths)} "
                f"entries, exceeding the ceiling of {MAX_LINK_PATHS}"
            )
        encoded: list[bytes] = []
        for index, item in enumerate(self.link_paths):
            validated = _validate_omission_path(
                item, where=where, field=f"link_paths[{index}]"
            )
            encoded.append(validated.encode("utf-8"))
        for previous, current in zip(encoded, encoded[1:]):
            if not previous < current:
                raise LaneConfigError(
                    f"{where}: 'link_paths' must be strictly ascending by the "
                    f"UTF-8 bytes of the canonical spelling, got "
                    f"{list(self.link_paths)}; the loader does not silently "
                    f"sort a declared list"
                )

    def as_declared(self) -> dict[str, Any]:
        declared: dict[str, Any] = {"snapshot_selection": self.snapshot_selection}
        if self.snapshot_history_declared or self.snapshot_history != "shallow":
            declared["snapshot_history"] = self.snapshot_history
        if self.unsafe_symlink_omissions:
            declared["unsafe_symlink_omissions"] = list(self.unsafe_symlink_omissions)
        if self.link_paths:
            declared["link_paths"] = list(self.link_paths)
        if self.verify_clone != "tiered":
            declared["verify_clone"] = self.verify_clone
        if self.materialize != "cow":
            declared["materialize"] = self.materialize
        if self.tmpfs_root != DEFAULT_TMPFS_ROOT:
            declared["tmpfs_root"] = self.tmpfs_root
        if self.tmpfs_max_mib != DEFAULT_TMPFS_MAX_MIB:
            declared["tmpfs_max_mib"] = self.tmpfs_max_mib
        return declared


@positional_record
class Lane:
    """One declared lane. Every attribute came out of the file."""

    name: str
    scope: str
    rigor: tuple[str, ...]
    enforcement: str
    argv: tuple[str, ...]
    env: Mapping[str, str]
    env_passthrough: tuple[str, ...] | None
    #: the declared duration string, verbatim -- or (B067) the closed literal
    #: :data:`UNBOUNDED_BUDGET`
    budget: str
    #: ...and its parsed value, which is ADDITIONAL to the declaration, not a
    #: replacement for it (A-052). (B067) ``None`` -- and ONLY ``None`` --
    #: means the lane declared :data:`UNBOUNDED_BUDGET`: there is no
    #: lane-wide deadline, and every unit of the lane's work carries its own
    #: bound (the loader refuses the declaration otherwise). It is never a
    #: "not yet computed" or "defaulted" value.
    budget_seconds: float | None
    allow_argv_append: bool
    judge: JudgeConfig | None
    #: §7: WHERE is data assay parses and never interprets.
    where: Mapping[str, Any] | None
    #: (B006a/A-269) The declared repository snapshot materialisation policy
    #: -- REQUIRED, never defaulted: `None` on an R0-only lane, and the real
    #: `IsolationConfig` object on any lane declaring R1, R2, or R3. Every
    #: direct `Lane(...)` constructor must say one or the other explicitly;
    #: there is no third, inferred value. Keep the explicit project-default
    #: tuple appended at the end so established positional fields stay put.
    isolation: IsolationConfig | None
    #: (A-254) The subset of `env_passthrough` whose ABSENCE refuses the lane
    #: before its command runs. Defaults to empty, so every lane written before
    #: this field existed is unchanged.
    env_required: tuple[str, ...] = ()
    #: (B010) Optional gate-environment probe. ``None`` means the lane is
    #: meaningful wherever it is invoked; a declared argv is executed in the
    #: invoking context before the lane command and must exit zero.
    environment_command: tuple[str, ...] | None = None
    #: (B013) Declared infrastructure facts, resolved in the invoking context
    #: before snapshot execution and injected into the isolated command.
    infrastructure: Mapping[str, str] | None = None
    #: B617 per-fact opt-outs, separate from source declarations.
    infrastructure_identity_opt_outs: Mapping[str, str] = dataclass_field(
        default_factory=lambda: MappingProxyType({})
    )
    #: (B043, schema v9) The lane command's declared working directory,
    #: repository-top-relative, forward-slash. ``None`` -- the only value that
    #: existed before v9 -- means every command of this lane runs at the
    #: snapshot's project root, and the verdict then records NO
    #: ``cwd_declared`` at all (absent, never ``"."``).
    #:
    #: **Nothing else re-roots** (A-271, one path grammar):
    #: ``judge.coverage.artifact``, ``judge.mutation.equivalence_artifact``/
    #: ``kill_signal_artifact``/``artifact``, ``source_roots``, ``targets``
    #: and every ``infrastructure`` fact stay project-root-relative whatever
    #: this says. ``environment_command`` is likewise unaffected: it is a
    #: probe of the INVOKING environment (B010/DESIGN-GUIDE §4), not the lane
    #: command, and keeps running in the invoking cwd.
    cwd: str | None = None
    #: (B078) The opt-in structured test-report declaration, or ``None`` --
    #: which is what every lane written before this field existed carries, and
    #: what keeps A-073's exit-code rule the unchanged default for it.
    result_report: ResultReportConfig | None = None
    #: (B140) Explicit project-level defaults from ``[defaults]``. Retained
    #: separately from the lane declaration so ``as_declared`` remains an
    #: exact reconstruction, while runtime consumers use
    #: :attr:`effective_env_passthrough`.
    env_passthrough_defaults: tuple[str, ...] = ()

    @property
    def effective_env_passthrough(self) -> tuple[str, ...]:
        """Stable, deduplicated union of explicit project and lane lists."""
        return tuple(
            dict.fromkeys(
                (*self.env_passthrough_defaults, *(self.env_passthrough or ()))
            )
        )

    def as_declared(self) -> dict[str, Any]:
        """Reconstruct the TOML table this lane was loaded from.

        This is the mechanical form of *"no key present that the file did not
        declare"*: the result compares equal to ``tomllib``'s own parse of the
        lane table, so an invented default or a dropped field shows up as an
        inequality rather than as something a reviewer has to notice.
        """
        declared: dict[str, Any] = {
            "scope": self.scope,
            "rigor": list(self.rigor),
            "enforcement": self.enforcement,
            "argv": list(self.argv),
            "env": dict(self.env),
            "budget": self.budget,
            "allow_argv_append": self.allow_argv_append,
        }
        if self.env_passthrough is not None:
            declared["env_passthrough"] = list(self.env_passthrough)
        if self.env_required:
            declared["env_required"] = list(self.env_required)
        if self.environment_command is not None:
            declared["environment_command"] = list(self.environment_command)
        if self.infrastructure is not None:
            declared["infrastructure"] = dict(self.infrastructure)
        if self.cwd is not None:
            declared["cwd"] = self.cwd
        if self.result_report is not None:
            declared["result_report"] = self.result_report.as_declared()
        if self.judge is not None:
            declared["judge"] = self.judge.as_declared()
        if self.where is not None:
            declared["where"] = dict(self.where)
        if self.isolation is not None:
            declared["isolation"] = self.isolation.as_declared()
        return declared


@positional_record
class LaneFile:
    """A parsed ``assay.toml``."""

    #: the file itself, resolved
    path: Path
    #: the directory containing it — the PROJECT root, which is what
    #: `source_roots` resolve against (A-049), and not the repo root. A root
    #: may name either an existing directory or one regular file.
    project_root: Path
    schema_version: int
    lanes: Mapping[str, Lane]
    #: Project-level P22 ceilings.  IsolationConfig and SnapshotLimits live in
    #: different modules to keep the config boundary acyclic; the loader
    #: constructs this type lazily after TOML parsing.
    snapshot_limits: "SnapshotLimits"
    #: Project-top-relative POSIX globs whose pre-existing dirt may be
    #: recorded rather than rejected by snapshot lanes when the operator
    #: explicitly opts in.  This is deliberately separate from the lane's
    #: own isolation table: it is project policy, not a per-lane escape hatch.
    dirty_ignore: tuple[str, ...] = ()

    def lane(self, name: str) -> Lane:
        try:
            return self.lanes[name]
        except KeyError:
            known = ", ".join(sorted(self.lanes)) or "(none)"
            raise LaneConfigError(
                f"{self.path}: no lane named {name!r}; declared lanes: {known}"
            ) from None


def lane_validation_warnings(lane: Lane) -> tuple[str, ...]:
    """Return advisory issues that do not make a declared lane invalid.

    A pytest fail-fast option can leave a coverage artifact incomplete after
    the first failures. Preserve the lane as declared, but surface that risk
    anywhere the CLI validates or runs the lane.
    """
    if lane.judge is None or lane.judge.coverage is None:
        return ()
    # Kept lazy: the lane loader does not need the mutation witness machinery
    # unless this particular lane declares both pytest and coverage.
    from .mutation_witness import pytest_fail_fast_option

    option = pytest_fail_fast_option(lane.argv)
    if option is None:
        return ()
    return (
        f"pytest {option} can stop the suite after failures and leave the declared "
        "coverage artifact incomplete; remove the fail-fast option from a "
        "coverage lane when complete coverage is required",
    )


def find_lane_file(start: Path | None = None) -> Path:
    """Search upward from *start* for ``assay.toml``.

    DERIVE, then FAIL (§4.2a). The project root is *discovered* from the file's
    own location rather than guessed, and when there is no file the caller is
    told exactly where the search ran instead of getting a default path.
    """
    origin = (Path.cwd() if start is None else Path(start)).resolve()
    for directory in (origin, *origin.parents):
        candidate = directory / LANE_FILE_NAME
        if candidate.is_file():
            return candidate
    raise LaneConfigError(
        f"no {LANE_FILE_NAME} found in {origin} or any parent directory; "
        f"pass --file to name one explicitly"
    )


def _load_project_snapshot_limits(
    value: Any, file_path: Path
) -> tuple["SnapshotLimits", tuple[str, ...]]:
    """Load optional project-level ``[isolation]`` policy.

    The isolation module owns the bounds and its ``__post_init__`` is the
    single validation authority.  This function only closes the TOML grammar,
    supplies the explicit policy defaults when a field is absent, and
    translates the dataclass's ValueError into the loader's stable
    ``BAD_LANE_CONFIG`` terminal.
    """
    from .isolation import DEFAULT_SNAPSHOT_LIMITS, SnapshotLimits

    if value is None:
        return DEFAULT_SNAPSHOT_LIMITS, ()
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{file_path}: top-level 'isolation' must be a table containing "
            f"dirty_ignore and/or [isolation.limits], got {_type_name(value)}"
        )
    unknown = sorted(set(value) - {"limits", "dirty_ignore"})
    if unknown:
        raise LaneConfigError(
            f"{file_path}: unknown top-level isolation key(s): {', '.join(unknown)}; "
            f"expected only: dirty_ignore, limits"
        )
    dirty_ignore: tuple[str, ...] = ()
    if "dirty_ignore" in value:
        dirty_ignore = _load_posix_glob_list(
            value["dirty_ignore"], str(file_path), "isolation.dirty_ignore"
        )

    if "limits" not in value:
        return DEFAULT_SNAPSHOT_LIMITS, dirty_ignore
    limits = value["limits"]
    if not isinstance(limits, dict):
        raise LaneConfigError(
            f"{file_path}: [isolation.limits] must be a table, got "
            f"{_type_name(limits)}"
        )
    known = set(DEFAULT_SNAPSHOT_LIMITS.__dataclass_fields__)
    unknown = sorted(set(limits) - known)
    if unknown:
        raise LaneConfigError(
            f"{file_path}: unknown [isolation.limits] key(s): {', '.join(unknown)}; "
            f"expected only: {', '.join(sorted(known))}"
        )
    fields = {
        name: getattr(DEFAULT_SNAPSHOT_LIMITS, name)
        for name in DEFAULT_SNAPSHOT_LIMITS.__dataclass_fields__
    }
    fields.update(limits)
    try:
        return SnapshotLimits(**fields), dirty_ignore
    except ValueError as exc:
        raise LaneConfigError(
            f"{file_path}: invalid [isolation.limits] value: {exc}"
        ) from exc


def load_lane_file(path: Path) -> LaneFile:
    """Load and fully validate an ``assay.toml``.

    Raises :class:`LaneConfigError` (``ERROR`` / ``BAD_LANE_CONFIG``) on any
    defect, always naming the file, the lane and the field.
    """
    file_path = Path(path).resolve()
    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        raise LaneConfigError(f"{file_path}: cannot be read: {exc}") from exc
    try:
        document = tomllib.loads(raw_bytes.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise LaneConfigError(f"{file_path}: is not valid TOML: {exc}") from exc

    project_root = file_path.parent
    schema_version = _load_schema_version(document, file_path)

    unknown = sorted(
        set(document) - {"schema_version", "lanes", "isolation", "defaults"}
    )
    if unknown:
        raise LaneConfigError(
            f"{file_path}: unknown top-level key(s): {', '.join(unknown)}; "
            f"expected only: schema_version, lanes, isolation, defaults"
        )

    defaults_declared = "defaults" in document
    env_passthrough_defaults: tuple[str, ...] = ()
    if defaults_declared:
        defaults = document["defaults"]
        if not isinstance(defaults, dict):
            raise LaneConfigError(
                f"{file_path}: 'defaults' must be a table, got {_type_name(defaults)}"
            )
        unknown_defaults = sorted(set(defaults) - {"env_passthrough"})
        if unknown_defaults:
            raise LaneConfigError(
                f"{file_path}: unknown [defaults] key(s): "
                f"{', '.join(unknown_defaults)}; expected only: env_passthrough"
            )
        if "env_passthrough" not in defaults:
            raise LaneConfigError(
                f"{file_path}: [defaults] is present but missing required key "
                f"'env_passthrough'"
            )
        env_passthrough_defaults = tuple(
            _as_env_name_list(
                defaults["env_passthrough"], str(file_path), "defaults.env_passthrough"
            )
        )

    snapshot_limits, dirty_ignore = _load_project_snapshot_limits(
        document.get("isolation"), file_path
    )

    if "lanes" not in document:
        raise LaneConfigError(
            f"{file_path}: declares no [lanes] table; a lane file with no lanes "
            f"declares nothing to judge"
        )
    lanes_table = document["lanes"]
    if not isinstance(lanes_table, dict):
        raise LaneConfigError(
            f"{file_path}: 'lanes' must be a table of lanes, got "
            f"{_type_name(lanes_table)}"
        )
    if not lanes_table:
        raise LaneConfigError(
            f"{file_path}: declares no lanes; a lane file with no lanes declares "
            f"nothing to judge"
        )

    lanes = {
        name: _load_lane(
            name,
            table,
            file_path,
            project_root,
            env_passthrough_defaults=env_passthrough_defaults,
            defaults_declared=defaults_declared,
        )
        for name, table in lanes_table.items()
    }
    return LaneFile(
        path=file_path,
        project_root=project_root,
        schema_version=schema_version,
        lanes=MappingProxyType(lanes),
        snapshot_limits=snapshot_limits,
        dirty_ignore=dirty_ignore,
    )


# --- internals ---------------------------------------------------------------


def _type_name(value: Any) -> str:
    return type(value).__name__


def _load_schema_version(document: Mapping[str, Any], file_path: Path) -> int:
    if "schema_version" not in document:
        raise LaneConfigError(
            f"{file_path}: missing required field 'schema_version' "
            f"(this assay understands schema_version = {LANE_SCHEMA_VERSION})"
        )
    value = document["schema_version"]
    if not is_strict_int(value):
        raise LaneConfigError(
            f"{file_path}: 'schema_version' must be an integer, got {_type_name(value)}"
        )
    if value != LANE_SCHEMA_VERSION:
        raise LaneConfigError(
            f"{file_path}: declares schema_version = {value}; this assay "
            f"understands schema_version = {LANE_SCHEMA_VERSION}"
        )
    return value


def _load_lane(
    name: str,
    table: Any,
    file_path: Path,
    project_root: Path,
    *,
    env_passthrough_defaults: tuple[str, ...] = (),
    defaults_declared: bool = False,
) -> Lane:
    where = f"{file_path}: lane {name!r}"
    if not isinstance(table, dict):
        raise LaneConfigError(f"{where}: must be a table, got {_type_name(table)}")

    for field in REQUIRED_LANE_FIELDS:
        if field not in table:
            if field == "env_passthrough" and defaults_declared:
                continue
            raise LaneConfigError(f"{where}: missing required field {field!r}")

    unknown = sorted(
        set(table) - set(REQUIRED_LANE_FIELDS) - set(_OPTIONAL_LANE_FIELDS)
    )
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown key(s): {', '.join(unknown)}; expected only: "
            f"{', '.join((*REQUIRED_LANE_FIELDS, *_OPTIONAL_LANE_FIELDS))}"
        )

    scope = _as_str(table["scope"], where, "scope")
    if scope not in SCOPES:
        raise LaneConfigError(
            f"{where}: 'scope' must be one of {sorted(SCOPES)}, got {scope!r}"
        )

    rigor = _as_str_list(table["rigor"], where, "rigor")
    if not rigor:
        raise LaneConfigError(
            f"{where}: 'rigor' declares no level; a lane that declares no rigor "
            f"level can render no claim"
        )
    for level in rigor:
        if level not in RIGOR_LEVELS:
            raise LaneConfigError(
                f"{where}: 'rigor' must contain only {list(RIGOR_LEVELS)}, got "
                f"{level!r}"
            )
    if len(set(rigor)) != len(rigor):
        raise LaneConfigError(
            f"{where}: 'rigor' contains a duplicate level: {list(rigor)}; assay "
            f"records one claim per declared level"
        )

    canonical = tuple(level for level in RIGOR_LEVELS if level in rigor)
    if tuple(rigor) != canonical or rigor[0] != "R0":
        raise LaneConfigError(
            f"{where}: 'rigor' must be an R0-led ordered subsequence of "
            f"{list(RIGOR_LEVELS)}, got {list(rigor)}"
        )

    enforcement = _as_str(table["enforcement"], where, "enforcement")
    if enforcement not in ENFORCEMENTS:
        raise LaneConfigError(
            f"{where}: 'enforcement' must be one of {sorted(ENFORCEMENTS)}, got "
            f"{enforcement!r}"
        )

    argv = _as_str_list(table["argv"], where, "argv")
    if not argv:
        raise LaneConfigError(
            f"{where}: 'argv' is empty; a lane must declare the command it runs"
        )

    env = _as_str_table(table["env"], where, "env")
    env_passthrough = (
        _as_env_name_list(table["env_passthrough"], where, "env_passthrough")
        if "env_passthrough" in table
        else None
    )
    effective_env_passthrough = tuple(
        dict.fromkeys((*env_passthrough_defaults, *(env_passthrough or ())))
    )
    # P15 (A-067 finding 9): a name declared in BOTH tables let the ambient
    # process environment silently override a value the lane declared as
    # FIXED (assay.runner.resolve_command_plan builds env_declared then
    # overwrites it with whatever env_passthrough finds present) -- a "fixed"
    # value that changes with whoever runs the lane is not fixed. Refusing
    # the collision here, at load time, makes that overwrite structurally
    # unreachable without touching runner.py at all: it can never see a lane
    # whose two tables disagree about a name's ownership.
    env_required = _as_str_list(
        table.get("env_required", []), where, "env_required"
    )
    environment_command = None
    if "environment_command" in table:
        environment_command = _as_str_list(
            table["environment_command"], where, "environment_command"
        )
        if not environment_command:
            raise LaneConfigError(
                f"{where}: 'environment_command' is empty; omit the field when "
                f"the lane is meaningful in any invoking environment"
            )
    infrastructure = None
    if "infrastructure" in table:
        raw_infrastructure = table["infrastructure"]
        if not isinstance(raw_infrastructure, dict):
            raise LaneConfigError(
                f"{where}: 'infrastructure' must be a table, got "
                f"{_type_name(raw_infrastructure)}"
            )
        if not raw_infrastructure:
            raise LaneConfigError(
                f"{where}: 'infrastructure' declares no facts; omit the table"
            )
        if len(raw_infrastructure) > MAX_INFRASTRUCTURE_FACTS:
            raise LaneConfigError(
                f"{where}: 'infrastructure' declares {len(raw_infrastructure)} "
                f"facts; the bound is {MAX_INFRASTRUCTURE_FACTS}"
            )
        parsed_facts: dict[str, str] = {}
        infrastructure_identity_opt_outs: dict[str, str] = {}
        for key, declaration in raw_infrastructure.items():
            if not is_nonempty_str(key):
                raise LaneConfigError(
                    f"{where}: infrastructure names must be non-empty strings"
                )
            identity = True
            reason = None
            if isinstance(declaration, dict):
                if set(declaration) != {"source", "identity", "reason"}:
                    raise LaneConfigError(
                        f"{where}: 'infrastructure.{key}' table must contain exactly source, identity, and reason"
                    )
                if declaration.get("identity") is not False:
                    raise LaneConfigError(
                        f"{where}: 'infrastructure.{key}'.identity must be false"
                    )
                identity = False
                reason = declaration.get("reason")
                if (
                    not is_nonempty_str(reason)
                    or len(reason) > 200
                    or any(ord(character) < 32 or 127 <= ord(character) <= 159 for character in reason)
                ):
                    raise LaneConfigError(
                        f"{where}: 'infrastructure.{key}'.reason must be a non-empty single line of at most 200 characters without control characters"
                    )
                declaration = declaration["source"]
            if not is_nonempty_str(declaration):
                raise LaneConfigError(
                    f"{where}: 'infrastructure.{key}' must be a non-empty string, "
                    f"got {_type_name(declaration)}"
                )
            source, separator, expression = declaration.partition(":")
            if not separator or source not in INFRASTRUCTURE_SOURCES or not expression:
                raise LaneConfigError(
                    f"{where}: 'infrastructure.{key}' must use "
                    f"{sorted(INFRASTRUCTURE_SOURCES)} with a non-empty value, got "
                    f"{declaration!r}"
                )
            if any(character.isspace() for character in expression):
                raise LaneConfigError(
                    f"{where}: 'infrastructure.{key}' expression contains whitespace"
                )
            if source == "derived" and any(part == "" for part in expression.split(".")):
                raise LaneConfigError(
                    f"{where}: 'infrastructure.{key}' derived path is not dotted: "
                    f"{expression!r}"
                )
            parsed_facts[key] = declaration
            if not identity:
                infrastructure_identity_opt_outs[key] = reason
        infrastructure = MappingProxyType(dict(parsed_facts))
    else:
        infrastructure_identity_opt_outs = {}
    # (A-254) `env_required` must be a SUBSET of `env_passthrough`, because a
    # name outside it is unreachable by construction -- `resolve_command_plan`
    # only ever copies declared passthrough names, so requiring a name the lane
    # never asked for would refuse every run for a reason no environment could
    # satisfy. Caught at load, where a typo is cheap, rather than at run time.
    unreachable = sorted(set(env_required) - set(effective_env_passthrough))
    if unreachable:
        raise LaneConfigError(
            f"{where}: 'env_required' names {unreachable} which "
            f"'env_passthrough' does not declare. A required name that is not "
            f"passed through can never be satisfied -- add it to "
            f"'env_passthrough' or drop it from 'env_required'."
        )

    collisions = sorted(set(env) & set(effective_env_passthrough))
    if collisions:
        raise LaneConfigError(
            f"{where}: {', '.join(collisions)} declared in both 'env' (a "
            f"fixed value) and 'env_passthrough' (an ambient name) -- pick "
            f"exactly one. A name in both means the ambient process "
            f"environment silently overrides the fixed value, which makes "
            f"'fixed' a lie."
        )
    if infrastructure is not None:
        collisions = sorted(set(infrastructure) & set(env))
        if collisions:
            raise LaneConfigError(
                f"{where}: {', '.join(collisions)} declared in both "
                f"'infrastructure' and fixed 'env'; an injected fact must own its "
                f"name exclusively"
            )
        collisions = sorted(set(infrastructure) & set(effective_env_passthrough))
        if collisions:
            raise LaneConfigError(
                f"{where}: {', '.join(collisions)} declared in both "
                f"'infrastructure' and 'env_passthrough'; an injected fact must "
                f"own its name exclusively"
            )
    if (
        "/" not in argv[0]
        and "PATH" not in env
        and "PATH" not in effective_env_passthrough
    ):
        raise LaneConfigError(
            f"{where}: argv[0] {argv[0]!r} is a bare executable name but PATH "
            f"is declared by neither 'env' nor 'env_passthrough'. Without an "
            f"explicit PATH, process launch may search an implementation default "
            f"that the lane never declared. Declare PATH or use an executable path."
        )

    budget = _as_str(table["budget"], where, "budget")
    budget_seconds: float | None
    if budget == UNBOUNDED_BUDGET:
        # (B067) The declaration stays VERBATIM on `Lane.budget` (A-052's own
        # rule: the parsed value is additional to the declaration, never a
        # replacement for it), and the parsed side becomes `None` -- the one
        # value that cannot be confused with a duration. The admissibility
        # check needs `judge`, which is loaded below, so it runs there.
        budget_seconds = None
    else:
        try:
            budget_seconds = parse_duration(budget)
        except ValueError as exc:
            raise LaneConfigError(f"{where}: 'budget' {exc}") from exc

    allow_argv_append = _as_bool(
        table["allow_argv_append"], where, "allow_argv_append"
    )

    judge = _load_judge(table.get("judge"), rigor, where, project_root, tuple(argv))

    if budget_seconds is None:
        _refuse_unbounded_without_unit_bounds(rigor, judge, where)

    if (
        judge is not None
        and judge.canary is not None
        and judge.canary.mechanism == "uncovered-line"
        and "R1" not in rigor
    ):
        raise LaneConfigError(f"{where}: uncovered-line R3 requires declared R1")

    # wave-1 §5: `uncovered-line` proves "a changed-line coverage floor
    # rejects an uncovered line" -- a premise whole-target mode replaces.
    # Outside the declared targets it would prove nothing about the floor
    # actually enforced and would produce an accidental CANARY_SURVIVED
    # that looks like a real finding, so it is refused at load unless the
    # canary target is itself one of `targets`.
    #
    # B007/A-432 generalises it to EVERY declared canary target, naming the
    # offending one: the argument is per-probe, and a multi-target lane whose
    # third probe sits outside the judged targets manufactures exactly the
    # same accidental CANARY_SURVIVED as a single-target one would.
    if (
        judge is not None
        and judge.canary is not None
        and judge.canary.mechanism == "uncovered-line"
        and judge.mode == "whole_target"
    ):
        for canary_target in judge.canary.declared_targets:
            if canary_target in (judge.targets or ()):
                continue
            field = "target" if judge.canary.target is not None else "targets"
            raise LaneConfigError(
                f"{where}: judge.canary.{field} names {canary_target!r}, "
                f"which is not one of judge.targets "
                f"{list(judge.targets or ())} under mode = 'whole_target'; "
                f"outside the declared targets the uncovered-line canary "
                f"proves nothing about the whole-target floor"
            )

    where_table = table.get("where")
    if where_table is not None and not isinstance(where_table, dict):
        raise LaneConfigError(
            f"{where}: 'where' must be a table, got {_type_name(where_table)}"
        )

    isolation = _load_isolation_for_lane(table.get("isolation"), rigor, where)

    cwd = _load_lane_cwd(table.get("cwd"), where, project_root)
    # (B043 x B041(b), fix round 1) The two keys are individually valid and
    # were individually checked; this is the check on the PAIR, and it needs
    # neither a resolved commit nor snapshot machinery -- both facts are on
    # the same `Lane` the moment they are read.
    _check_cwd_is_not_under_a_link_path(cwd, isolation, where)

    result_report = _load_result_report(table.get("result_report"), where)
    _check_cargo_mutants_lane(
        where,
        rigor=rigor,
        argv=argv,
        env=env,
        env_passthrough=env_passthrough,
        environment_command=environment_command,
        cwd=cwd,
        judge=judge,
        result_report=result_report,
    )

    return Lane(
        name=name,
        scope=scope,
        rigor=tuple(rigor),
        enforcement=enforcement,
        argv=tuple(argv),
        environment_command=None if environment_command is None else tuple(environment_command),
        env=MappingProxyType(dict(env)),
        env_passthrough=None if env_passthrough is None else tuple(env_passthrough),
        env_passthrough_defaults=tuple(env_passthrough_defaults),
        env_required=tuple(env_required),
        infrastructure=infrastructure,
        infrastructure_identity_opt_outs=MappingProxyType(infrastructure_identity_opt_outs),
        budget=budget,
        budget_seconds=budget_seconds,
        allow_argv_append=allow_argv_append,
        judge=judge,
        where=None if where_table is None else MappingProxyType(dict(where_table)),
        isolation=isolation,
        cwd=cwd,
        result_report=result_report,
    )


#: The one directory-kind mutation format and the one directory-artifact
#: result-report format; they name the same tool output and are declared
#: together or not at all (design 1.5).
_CARGO_MUTANTS_FORMAT = "cargo-mutants-outcomes"

#: The reserved argv namespace of the ``{assay.changed_diff}`` placeholder
#: (design 2.1): there is no template engine, so the one known token is
#: spelled whole or not at all.
_ASSAY_PLACEHOLDER_NAMESPACE = "{assay."

#: The environment spelling of ``--output``; a second spelling of the same
#: setting could disagree with the argv one assay validates.
_CARGO_MUTANTS_OUTPUT_ENV = "CARGO_MUTANTS_OUTPUT"


def _cargo_mutants_output_value(argv: Sequence[str], where: str) -> str:
    """The ``--output`` value of *argv*: exactly one ``--output <dir>`` or
    ``--output=<dir>`` spelling, or a refusal.

    The short spelling ``-o`` (alone or with its value attached) is NOT
    recognised, and a second spelling that assay does not read could name a
    different directory than the one it reserves, so it is refused. So is
    ``--output`` after a ``--`` separator: there it belongs to the arguments
    cargo-mutants forwards to the test command, not to cargo-mutants."""
    values: list[str] = []
    separator_seen = False
    for index, token in enumerate(argv):
        if token == "--":
            separator_seen = True
            continue
        if token.startswith("-o") and not token.startswith("--"):
            raise LaneConfigError(
                f"{where}: argv contains {token!r}, the short spelling of "
                f"'--output', which assay does not recognise; spell the output "
                f"directory '--output <dir>' or '--output=<dir>'"
            )
        if separator_seen and (token == "--output" or token.startswith("--output=")):
            raise LaneConfigError(
                f"{where}: argv names '--output' after a '--' separator, where "
                f"it is an argument of the forwarded test command and not "
                f"cargo-mutants' output directory; put it before the '--'"
            )
        if token == "--output":
            if index + 1 >= len(argv):
                raise LaneConfigError(
                    f"{where}: argv ends with '--output' and names no directory"
                )
            values.append(argv[index + 1])
        elif token.startswith("--output="):
            values.append(token[len("--output="):])
    if len(values) != 1:
        raise LaneConfigError(
            f"{where}: a 'cargo-mutants-outcomes' lane's argv must name its "
            f"output directory exactly once, as '--output <dir>' or "
            f"'--output=<dir>' (found {len(values)}); assay reserves that "
            f"directory before the command runs, so the lane must say where it is"
        )
    return values[0]


def _check_changed_diff_placeholder(
    where: str,
    *,
    rigor: Sequence[str],
    argv: Sequence[str],
    env: Mapping[str, str],
    environment_command: Sequence[str] | None,
    judge: Any,
    ingested_format: str | None,
) -> None:
    """Lane-load validation of the ``{assay.changed_diff}`` placeholder (B245
    D7, design 2.2).

    ``{assay.`` is a reserved namespace with ONE known token, matched as a
    WHOLE argv token (``--in-diff={assay.changed_diff}`` is refused). It is
    refused in ``env`` values and ``environment_command`` always, and in
    ``argv`` unless every condition holds: R2 declared, the ingested format
    accepts the placeholder (only ``cargo-mutants-outcomes``) and the lane
    judges ``changed_lines``. A base is always declared on such a lane (R2
    requires ``judge.base`` unless ``judge.base_source = "request"``, and the
    mode that needs no base is exactly ``whole_target``), so no separate base
    check can fire here. The placeholder must then appear exactly once, and a
    changed-lines cargo-mutants lane must carry it: without it the tool
    mutates the whole crate while assay judges the changed lines only.

    A token appended at run time (``allow_argv_append``) is not substituted
    and is refused by the runner: only ``argv_declared`` is.
    """
    for label, tokens in (
        ("env", tuple(env.values())),
        ("environment_command", tuple(environment_command or ())),
    ):
        if any(_ASSAY_PLACEHOLDER_NAMESPACE in token for token in tokens):
            raise LaneConfigError(
                f"{where}: '{label}' contains {_ASSAY_PLACEHOLDER_NAMESPACE!r}, "
                f"the reserved placeholder namespace; "
                f"'{ARGV_PLACEHOLDER_CHANGED_DIFF}' is legal only as a whole "
                f"'argv' token"
            )
    for token in argv:
        if _ASSAY_PLACEHOLDER_NAMESPACE in token and token != ARGV_PLACEHOLDER_CHANGED_DIFF:
            raise LaneConfigError(
                f"{where}: argv token {token!r} contains "
                f"{_ASSAY_PLACEHOLDER_NAMESPACE!r}, the reserved placeholder "
                f"namespace. The only known placeholder is "
                f"'{ARGV_PLACEHOLDER_CHANGED_DIFF}', written as its own whole "
                f"argv token (for example '\"--in-diff\", "
                f"\"{ARGV_PLACEHOLDER_CHANGED_DIFF}\"'); an embedded or "
                f"misspelled form is refused"
            )
    count = sum(1 for token in argv if token == ARGV_PLACEHOLDER_CHANGED_DIFF)
    spec = None if ingested_format is None else MUTATION_FORMAT_REGISTRY[ingested_format]
    accepts = spec is not None and spec.accepts_changed_diff
    mode = None if judge is None else judge.mode
    changed_lines = accepts and "R2" in rigor and (mode or "changed_lines") == "changed_lines"
    if count and not changed_lines:
        if accepts and mode == "whole_target":
            why = (
                "the lane judges judge.mode = 'whole_target', which names no "
                "changed lines to restrict the tool to"
            )
        else:
            why = (
                "it is legal only on a lane that declares R2 and ingests the "
                f"{_CARGO_MUTANTS_FORMAT!r} mutation format in "
                "judge.mode = 'changed_lines'"
            )
        raise LaneConfigError(
            f"{where}: argv holds '{ARGV_PLACEHOLDER_CHANGED_DIFF}' but {why}"
        )
    if count and "R3" in rigor:
        raise LaneConfigError(
            f"{where}: argv holds '{ARGV_PLACEHOLDER_CHANGED_DIFF}' and the "
            f"lane declares R3: the diff is handed to the baseline command "
            f"only, so a canary half-run of this command would receive the "
            f"literal placeholder; declare R3 on a separate lane"
        )
    if count > 1:
        raise LaneConfigError(
            f"{where}: argv holds '{ARGV_PLACEHOLDER_CHANGED_DIFF}' {count} "
            f"times; it must appear exactly once"
        )
    if changed_lines and not count:
        raise LaneConfigError(
            f"{where}: a {_CARGO_MUTANTS_FORMAT!r} lane judging "
            f"'changed_lines' must carry '\"--in-diff\", "
            f"\"{ARGV_PLACEHOLDER_CHANGED_DIFF}\"' in its argv: without it "
            f"cargo-mutants mutates the whole crate while assay judges only "
            f"the changed lines"
        )


def _check_cargo_mutants_lane(
    where: str,
    *,
    rigor: Sequence[str],
    argv: Sequence[str],
    env: Mapping[str, str],
    env_passthrough: Sequence[str] | None,
    environment_command: Sequence[str] | None,
    cwd: str | None,
    judge: Any,
    result_report: ResultReportConfig | None,
) -> None:
    """The cross-field rules of a ``cargo-mutants-outcomes`` lane (B245 U5a,
    design 1.5 and 2.2), where ``argv``, ``env``, ``cwd``, ``judge.mutation``
    and ``result_report`` are all in scope.

    The lane's ``<out>`` directory is spelled three times, and the three
    spellings must name ONE directory: ``--output <dir>`` (relative to the
    lane's cwd, where the command runs), ``result_report.path`` (relative to
    the same directory) and ``judge.mutation.artifact`` (relative to the
    project root). assay reserves ``<out>`` -- empty, untracked and absent of
    ``mutants.out`` -- before the command and reads it once afterwards, so a
    lane whose spellings disagree would reserve one directory and read another.

    Left to the runtime, which needs a snapshot to look at: ``<out>`` being
    untracked at the commit (``BAD_LANE_CONFIG`` before the command runs), a
    committed ``.gitignore`` covering ``<out>`` (without one every honest run
    ends ``DIRTY_TREE``) and ``<out>`` being EMPTY (the tool copies a
    non-empty in-tree ``<out>`` into the tree under test).

    ``judge.mutation.artifact`` may not equal, or lie inside, any
    ``judge.source_roots`` entry: the artifact directory is reserved empty
    and written by the tool, so a source root covering it would put the
    tool's own output into the code under measurement.

    **Appended argv is left as is.** ``allow_argv_append`` is a lane-level
    switch that this check does not look through: a lane that allows appended
    argv accepts that a caller's extra tokens are not seen here (the runtime
    derives the output directory from the declared lane, not from the append).

    **The ``{assay.`` placeholder** is validated by
    :func:`_check_changed_diff_placeholder` on every lane: it is refused in
    ``env`` values and ``environment_command`` always, and in ``argv`` unless
    the lane declares R2, ingests ``cargo-mutants-outcomes`` and judges
    ``changed_lines`` (where it is required exactly once, as a whole token,
    and R3 may not be declared beside it).

    **``--test-tool nextest`` is documented, not enforced.** The U3
    normaliser reads ``Failure(100)`` as a kill, which is nextest's own test
    failure exit; design D8 lists the flag in the lane template (U6
    CONSUMERS), and no design section makes it a load-time refusal.
    """
    mutation_config = None if judge is None else judge.mutation
    ingested_format = (
        mutation_config.format
        if mutation_config is not None and mutation_config.is_ingested
        else None
    )
    _check_changed_diff_placeholder(
        where,
        rigor=rigor,
        argv=argv,
        env=env,
        environment_command=environment_command,
        judge=judge,
        ingested_format=ingested_format,
    )
    declared_report_format = None if result_report is None else result_report.format
    if declared_report_format == _CARGO_MUTANTS_FORMAT and ingested_format != _CARGO_MUTANTS_FORMAT:
        raise LaneConfigError(
            f"{where}: 'result_report.format' {_CARGO_MUTANTS_FORMAT!r} is "
            f"declarable only on a lane whose 'judge.mutation.format' is the "
            f"same {_CARGO_MUTANTS_FORMAT!r}: the runner reserves the tool's "
            f"output directory once and reads it for both R0 and R2, so an "
            f"R0-only lane (or one ingesting another format) has nothing to "
            f"hold the directory for"
        )
    if ingested_format != _CARGO_MUTANTS_FORMAT:
        return
    assert mutation_config is not None
    if declared_report_format != _CARGO_MUTANTS_FORMAT:
        raise LaneConfigError(
            f"{where}: a lane ingesting {_CARGO_MUTANTS_FORMAT!r} must also "
            f"declare [lanes.X.result_report] with the same format: the "
            f"baseline's own test run is part of that report, and without it "
            f"cargo-mutants' exit codes 2 and 3 (surviving mutants, timeouts) "
            f"would decide R0 instead of the report"
        )
    assert result_report is not None
    artifact = PurePosixPath(mutation_config.artifact)
    if PurePosixPath(cwd or ".") / result_report.path != artifact:
        raise LaneConfigError(
            f"{where}: 'result_report.path' {result_report.path!r} is relative "
            f"to the lane's cwd ({cwd or '.'!r}) and must name the same "
            f"directory as 'judge.mutation.artifact' "
            f"{mutation_config.artifact!r}, which is relative to the project root"
        )
    if artifact.name == "mutants.out":
        raise LaneConfigError(
            f"{where}: 'judge.mutation.artifact' {mutation_config.artifact!r} "
            f"names the directory cargo-mutants itself creates. Name the "
            f"output directory the lane passes as '--output' instead (for "
            f"example 'target/assay-mutants'): cargo-mutants rotates an "
            f"existing 'mutants.out' to 'mutants.out.old', so assay reserves "
            f"the PARENT, empty, and reads 'mutants.out' inside it"
        )
    for source_root in judge.source_roots or ():
        if artifact.is_relative_to(PurePosixPath(source_root)):
            raise LaneConfigError(
                f"{where}: 'judge.mutation.artifact' {mutation_config.artifact!r} "
                f"equals or lies inside 'judge.source_roots' entry "
                f"{source_root!r}; the tool's output directory would become "
                f"part of the source under measurement"
            )
    output = _cargo_mutants_output_value(argv, where)
    if output != result_report.path:
        raise LaneConfigError(
            f"{where}: argv's '--output' value {output!r} must equal "
            f"'result_report.path' {result_report.path!r}: assay would reserve "
            f"one directory and the command would write another"
        )
    if _CARGO_MUTANTS_OUTPUT_ENV in env or _CARGO_MUTANTS_OUTPUT_ENV in (env_passthrough or ()):
        raise LaneConfigError(
            f"{where}: {_CARGO_MUTANTS_OUTPUT_ENV} is refused in 'env' and "
            f"'env_passthrough': it is a second spelling of '--output' that "
            f"could disagree with the directory assay reserves"
        )


def _load_lane_cwd(value: Any, where: str, project_root: Path) -> str | None:
    """``cwd`` (B043) -- the lane command's declared working directory, or
    ``None`` when the file omitted the key.

    Three checks, each refusing a genuinely different thing:

    1. the SPELLING -- :func:`_validate_omission_path`'s own grammar, shared
       verbatim with ``unsafe_symlink_omissions`` rather than re-derived
       (repo-relative, forward-slash, no empty/``.``/``..``/``.git``
       component, no backslash or NUL, never absolute). ``..`` is what makes
       this more than cosmetic: a lane whose cwd escapes the project would
       run its command outside the snapshot the verdict names;
    2. CONTAINMENT after symlink collapse -- exactly
       :func:`_validate_artifact_path`'s check one field over. The grammar
       above cannot see a symlink, so the two are complementary, not
       redundant;
    3. that it names a real DIRECTORY in the INVOKING checkout. This is the
       load-time half of the contract's "must resolve to a tracked directory
       at the resolved commit": at load there is no resolved commit yet
       (base resolution happens per-run, well after ``assay.toml`` is read),
       so the commit-bound half is checked by :mod:`assay.runner` against the
       materialised snapshot, where the commit IS known and can be named in
       the message. A typo is caught here, at the earliest moment the fact
       exists; a path that is present-but-untracked is caught there, at the
       earliest moment ITS fact exists. Neither check can stand in for the
       other, and a lane file that passes this one and fails that one is a
       real, reportable state (an ignored build directory, say).
    """
    if value is None:
        return None
    cwd = _validate_omission_path(value, where=where, field="cwd")
    resolved = (project_root / cwd).resolve()
    if not resolved.is_relative_to(project_root.resolve()):
        raise LaneConfigError(
            f"{where}: 'cwd' {cwd!r} resolves to {resolved}, which is not "
            f"contained beneath the project root {project_root} (via a "
            f"symlink) -- a lane must not be able to run its command outside "
            f"the project it declares"
        )
    if not resolved.is_dir():
        raise LaneConfigError(
            f"{where}: 'cwd' {cwd!r} is not a directory in the checkout at "
            f"{project_root}; the lane command's working directory must "
            f"exist, and (because every command runs inside a snapshot built "
            f"from committed objects) must be tracked at the commit the run "
            f"resolves -- which assay.runner re-checks against the "
            f"materialised snapshot, where the commit is known"
        )
    return cwd


def _check_cwd_is_not_under_a_link_path(
    cwd: str | None, isolation: IsolationConfig | None, where: str
) -> None:
    """(B043 x B041(b), fix round 1) Refuse a lane whose ``cwd`` IS, or lies
    beneath, one of its own ``isolation.link_paths`` entries.

    **This combination is never satisfiable, so refusing it is exact rather
    than merely cautious.** A ``link_paths`` entry must be UNTRACKED at the
    resolved commit -- :meth:`assay.isolation.SnapshotRepository._plant_link_paths`
    rule 2 refuses to link a tracked path, because doing so would replace
    committed content with whatever the invoking checkout holds. A ``cwd``
    must be a TRACKED DIRECTORY at that same commit. A tracked directory's
    ancestors are themselves tracked directories, so no lane can satisfy both
    rules about the same path: whichever way the run goes, one of the two
    keys is wrong, and it is better to say so while a human is editing the
    file than to discover it per-run.

    **What it actually prevented.** Shipped, the two keys COMPOSED into a
    snapshot escape. ``_plant_link_paths`` plants its symlinks after
    ``_verify`` (A-370), and the runner's commit-bound ``cwd`` check was a
    filesystem test -- which followed the freshly planted link back into the
    invoking checkout and accepted an untracked directory as committed. The
    lane's command then ran in the consumer's REAL working tree and wrote
    there for real. :func:`assay.runner._execute_snapshot_unit` now decides
    that question from the commit's own manifest and is the authoritative,
    commit-bound refusal; this one is the cheap, early, better-diagnosed
    half, in the layer that can name the file being edited.

    The comparison is between the two DECLARED SPELLINGS. ``link_paths`` is
    repo-top-relative and ``cwd`` is project-relative (A-145), which coincide
    for the ordinary single-project repository and can differ under a
    ``project_prefix``. That makes this check deliberately approximate in
    exactly one direction -- it can refuse a same-named pair that a prefix
    would have kept apart -- and never the other: the runner's manifest check
    is prefix-exact and catches everything this one lets past. An approximate
    refusal that names both keys is the right trade for a defense-in-depth
    layer; it would be the wrong trade for the only layer.
    """
    if cwd is None or isolation is None or not isolation.link_paths:
        return
    linked = set(isolation.link_paths)
    parts = cwd.split("/")
    for index in range(1, len(parts) + 1):
        ancestor = "/".join(parts[:index])
        if ancestor in linked:
            raise LaneConfigError(
                f"{where}: 'cwd' {cwd!r} is at or beneath "
                f"'isolation.link_paths' entry {ancestor!r}. A linked path is "
                f"by rule NOT tracked at the resolved commit, and a lane's "
                f"working directory by rule IS -- so no commit can satisfy "
                f"both, and a run that appeared to would be running the "
                f"command through the link, in the invoking checkout rather "
                f"than in the snapshot. Point 'cwd' at a committed directory, "
                f"or stop linking the one it names"
            )


def _load_isolation_for_lane(
    value: Any, rigor: Iterable[str], where: str
) -> IsolationConfig | None:
    """The R0/R1+ conditional (§3.2): `[isolation]` is required the moment
    `rigor` declares R1, R2, or R3, and forbidden on an R0-only lane. There
    is no default and no inference from the file's own location -- an R1+
    lane that omits the table is exactly as wrong as an R0-only lane that
    declares one.
    """
    higher_rigor = any(level != "R0" for level in rigor)
    if value is None:
        if higher_rigor:
            raise LaneConfigError(
                f"{where}: declares rigor {list(rigor)} but has no [isolation] "
                f"table; R1/R2/R3 requires an explicit isolation.snapshot_selection"
            )
        return None
    if not higher_rigor:
        raise LaneConfigError(
            f"{where}: declares an [isolation] table but rigor {list(rigor)} is "
            f"R0-only; isolation selects a snapshot policy for a higher-rigor "
            f"unit, which an R0-only lane never runs"
        )
    return _load_isolation(value, where)


def _load_isolation(value: Any, where: str) -> IsolationConfig:
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: 'isolation' must be a table, got {_type_name(value)}"
        )
    unknown = sorted(set(value) - set(_ISOLATION_FIELDS))
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown isolation key(s): {', '.join(unknown)}; expected "
            f"only: {', '.join(_ISOLATION_FIELDS)}"
        )
    if "snapshot_selection" not in value:
        raise LaneConfigError(
            f"{where}: missing required field 'isolation.snapshot_selection'"
        )
    selection = _as_str(value["snapshot_selection"], where, "isolation.snapshot_selection")
    if selection not in SNAPSHOT_SELECTIONS:
        raise LaneConfigError(
            f"{where}: 'isolation.snapshot_selection' must be one of "
            f"{sorted(SNAPSHOT_SELECTIONS)}, got {selection!r}"
        )
    snapshot_history = "shallow"
    snapshot_history_declared = "snapshot_history" in value
    if "snapshot_history" in value:
        snapshot_history = _as_str(value["snapshot_history"], where, "isolation.snapshot_history")
        if snapshot_history not in SNAPSHOT_HISTORIES:
            raise LaneConfigError(
                f"{where}: 'isolation.snapshot_history' must be one of "
                f"{sorted(SNAPSHOT_HISTORIES)}, got {snapshot_history!r}"
            )
    verify_clone = "tiered"
    if "verify_clone" in value:
        verify_clone = _as_str(value["verify_clone"], where, "isolation.verify_clone")
        if verify_clone not in VERIFY_CLONE_MODES:
            raise LaneConfigError(
                f"{where}: 'isolation.verify_clone' must be one of "
                f"{sorted(VERIFY_CLONE_MODES)}, got {verify_clone!r}"
            )
    materialize = "cow"
    if "materialize" in value:
        materialize = _as_str(value["materialize"], where, "isolation.materialize")
        if materialize not in MATERIALIZE_MODES:
            raise LaneConfigError(
                f"{where}: 'isolation.materialize' must be one of "
                f"{sorted(MATERIALIZE_MODES)}, got {materialize!r}"
            )
    tmpfs_root = DEFAULT_TMPFS_ROOT
    if "tmpfs_root" in value:
        tmpfs_root = _as_str(value["tmpfs_root"], where, "isolation.tmpfs_root")
    tmpfs_max_mib = DEFAULT_TMPFS_MAX_MIB
    if "tmpfs_max_mib" in value:
        tmpfs_max_mib = value["tmpfs_max_mib"]
    # (B041(b)/A-366) Read BEFORE the selection fork and passed to both
    # branches: `link_paths` is independent of `snapshot_selection`, and
    # reading it inside one branch is how a key silently becomes legal under
    # only one selection.
    link_paths: tuple[str, ...] = ()
    if "link_paths" in value:
        link_paths = tuple(
            _as_str_list(value["link_paths"], where, "isolation.link_paths")
        )
        if not link_paths:
            raise LaneConfigError(
                f"{where}: 'isolation.link_paths' is declared but empty; omit "
                f"the key instead -- an empty list and an absent one would "
                f"otherwise be two spellings of the same fact, and the verdict "
                f"records this by ABSENCE (A-051)"
            )
    has_omissions = "unsafe_symlink_omissions" in value
    if selection == "repository":
        if has_omissions:
            raise LaneConfigError(
                f"{where}: 'isolation.unsafe_symlink_omissions' is forbidden "
                f"under snapshot_selection = 'repository'"
            )
        return IsolationConfig(
            snapshot_selection=selection,
            unsafe_symlink_omissions=(),
            snapshot_history=snapshot_history,
            snapshot_history_declared=snapshot_history_declared,
            link_paths=link_paths,
            verify_clone=verify_clone,
            materialize=materialize,
            tmpfs_root=tmpfs_root,
            tmpfs_max_mib=tmpfs_max_mib,
        )
    if not has_omissions:
        raise LaneConfigError(
            f"{where}: missing required field "
            f"'isolation.unsafe_symlink_omissions' (required under "
            f"snapshot_selection = 'repository-minus-unsafe-symlinks')"
        )
    omissions = _as_str_list(
        value["unsafe_symlink_omissions"], where, "isolation.unsafe_symlink_omissions"
    )
    return IsolationConfig(
        snapshot_selection=selection,
        unsafe_symlink_omissions=tuple(omissions),
        snapshot_history=snapshot_history,
        snapshot_history_declared=snapshot_history_declared,
        link_paths=link_paths,
        verify_clone=verify_clone,
        materialize=materialize,
        tmpfs_root=tmpfs_root,
        tmpfs_max_mib=tmpfs_max_mib,
    )


def _load_targets(value: Any, where: str) -> tuple[str, ...]:
    """``judge.targets`` (wave-1 §5) -- required and non-empty iff
    ``mode = "whole_target"``. Project-relative file paths, the same
    spelling ``judge.coverage.artifact``/``judge.canary.target`` use
    (A-145). Load-time refusal for: non-list, non-string, empty, absolute,
    any ``.``/``..``/empty path component, backslash, or duplicate.

    Existence is deliberately NOT checked here (unlike
    :func:`_load_canary`'s target): a whole-target lane must be judgeable
    from ANY commit, including a post-merge ``main`` (A-260), and a
    target's existence is a fact of the commit being judged, not of the
    declaration. Filesystem kind/containment is
    :func:`assay.evaluate._resolve_whole_target`'s job, at judge time,
    against the real snapshot.

    The component-by-component check below is EXHAUSTIVE for canonical
    POSIX spelling, not merely a first pass: every way
    :class:`~pathlib.PurePosixPath` normalises a string during its own
    ``as_posix()`` round-trip -- collapsing a doubled or trailing slash,
    dropping a leading/embedded ``.`` component -- reduces to producing an
    empty or ``"."`` component somewhere in ``raw.split("/")``, which the
    loop below already refuses; a ``PurePosixPath(raw).as_posix() != raw``
    check run AFTER this loop can therefore never fire on any input that
    reaches it (proven by exhaustive search over every string of length <=
    6 built from ``{"a", "/", "."}—the alphabet spanning every
    normalisation ``PurePosixPath`` performs), and a check that can never
    be false is not a check: it would be unreachable code and an
    unreachable branch, not defence in depth. It is intentionally NOT
    duplicated here.
    """
    declared = _as_str_list(value, where, "judge.targets")
    if not declared:
        raise LaneConfigError(
            f"{where}: 'judge.targets' is empty; whole-target mode requires "
            f"at least one target"
        )
    seen: set[str] = set()
    validated: list[str] = []
    for index, raw in enumerate(declared):
        field = f"judge.targets[{index}]"
        if not raw:
            raise LaneConfigError(f"{where}: {field} must not be empty")
        if raw.startswith("/"):
            raise LaneConfigError(f"{where}: {field} {raw!r} must not be absolute")
        if "\\" in raw:
            raise LaneConfigError(
                f"{where}: {field} {raw!r} contains a backslash; declare it "
                f"with forward slashes regardless of platform"
            )
        for component in raw.split("/"):
            if component in ("", ".", ".."):
                raise LaneConfigError(
                    f"{where}: {field} {raw!r} has an invalid path component "
                    f"{component!r}; a target must not contain an empty, "
                    f"'.', or '..' component"
                )
        if raw in seen:
            raise LaneConfigError(
                f"{where}: 'judge.targets' declares {raw!r} more than once"
            )
        seen.add(raw)
        validated.append(raw)
    return tuple(validated)


def _refuse_unbounded_without_unit_bounds(
    rigor: Iterable[str], judge: "JudgeConfig | None", where: str
) -> None:
    """(B067) ``budget = "unbounded"`` is admissible ONLY when every unit of
    the lane's work carries its own bound. Refuse at LOAD otherwise, naming
    the unit that has none.

    **(P4) ``unbounded`` is still refused, and its meaning is now stated
    per-run rather than per-unit.** A native R2 candidate with an armed watch
    has a CPU-without-progress bound (`max(3 x baseline, baseline + 60 s)` of
    process-tree CPU), a per-test CPU bound, and a no-progress stop after four
    times that CPU bound. The no-progress stop uses plain wall time until the
    resource comparator has classified an interval as `clear` or `stalled`;
    after that it uses the idle rule's `liveness_clock`, where only `clear`
    intervals advance and both `stalled` and `unknown` intervals are
    ineligible. Later unreadable pressure data does not restore the wall-time
    fallback, so sustained pressure can delay or prevent this stop. The
    fallback can stop a candidate starved by host load when pressure data is
    never comparable: readable CPU and no completed event can reach four
    times the bound without distinguishing host starvation from a candidate
    stall. This ends the sweep as an unclassified attempt. The per-candidate
    budget is advisory only after the candidate's CPU reads are available.
    Arming is a RUNTIME fact -- it needs liveness injection and baseline plugin
    records -- and a config file is read before either is known. So this rule
    keeps refusing `"none"` by name and admitting the omitted / `"auto"` key, but it
    does not promise a total wall bound for every stalled candidate on an
    armed run. The binding budget still ends runs where the watch is not armed,
    CPU never becomes readable, or the event stream breaks. An event stream
    breaks after at least one record has been read if the file is replaced
    (device/inode change), truncated, vanishes, or cannot be read; its first
    appearance is not a break. From the detecting poll, the CPU-without-progress
    `hung` bound, the per-test bound, and the no-progress wall stop are
    disarmed for the rest of that candidate run, even if the file returns. The
    candidate budget then binds through the same path used when candidate CPU
    is unreadable. With `budget_per_candidate = "none"`, only the lane deadline
    remains. The idle rule keeps its origin/main current-file counting: a
    vanished file reads as zero and an empty return is not progress. Detection
    uses device/inode and length, not content comparison; a same-inode rewrite
    that is not shorter than the reader's offset between polls looks like an
    append, so candidate code can forge progress (B585). An intact stream that
    keeps completing events can renew the watch; an `unbounded` lane gives that
    progressing command no total wall cap by design.

    **(B091/D-23) An omitted ``judge.mutation.budget_per_candidate`` is no
    longer such a unit with no bound.** It now means ``"auto"`` -- see
    :data:`MUTATION_BUDGET_PER_CANDIDATE_AUTO` -- so a native R2 lane
    declaring ``budget = "unbounded"`` and simply not mentioning
    ``budget_per_candidate`` at all now LOADS, where it used to be refused;
    only the explicit ``"none"`` opt-out still trips this function, because
    that is the one spelling that actually asks for an unbounded mutant
    command.

    **The predicate is about the lane's own TOP-LEVEL COMMAND, and is
    orthogonal to which other tiers are declared** (round-1 blocker B1).
    Every lane runs its own ``argv`` once, and ``budget`` is the only thing
    that ever bounds it. So the question is not "does this lane have some
    per-unit bound somewhere" but "is the work this lane's own command
    represents the whole of its evidence".

    The ONE admissible shape is a **native R2 sweep**: its work is N
    independent mutant commands, each boundable by
    ``judge.mutation.budget_per_candidate``, so the unguessable bulk -- the
    part whose length genuinely cannot be predicted, which is the reason
    ``unbounded`` exists at all -- is bounded per unit. The single command
    that shape still leaves unbounded is the pre-sweep baseline. B076's A-457
    ruling intentionally leaves it at ``timeout=None`` for the caller to
    watch; ``--progress``'s ``command_running`` heartbeat is the signal.

    **An R3 canary does not make a lane admissible.** This was the shipped
    bug: both refusal arms were conditioned on the ABSENCE of R3
    (``if (not r2 and not r3) or (ingested_r2 and not r3)``), so declaring a
    canary switched the refusal off entirely. But
    ``judge.canary.budget_per_attempt`` bounds one canary PROBE and nothing
    else -- it never bounds the lane's own top-level command, which is what
    produces the R0 status and the R1 coverage artifact. An unbounded
    R0/R1+R3 lane therefore ran its own evidence-producing command with
    ``timeout=None`` while its canary halves were properly bounded, which is
    precisely the state this function's own message calls impossible.
    ``budget_per_attempt`` is still REQUIRED of an unbounded R3 lane (below)
    -- it is necessary, and it is not sufficient.

    Everything else is refused BY NAME:

    * an R0/R1 lane is ONE command. Its only liveness bound IS ``budget``,
      there is no sub-unit to require a bound of, and ``unbounded`` would
      leave the lane with no bound at all rather than with per-unit ones.
    * an INGESTED R2 lane (``judge.mutation.format``) is likewise ONE
      command -- the lane's own argv runs the foreign mutation tool and
      assay ingests its report -- and ``budget_per_candidate`` is refused
      there already (assay chose none of that run's execution policy). So it
      falls under the same one-command reason, said in its own words rather
      than as a confusing "declare a key you are not allowed to declare".

    **What this does NOT claim.** An unbounded native-R2 lane's own BASELINE
    run -- the single pre-sweep command every R2 lane executes once to prove
    the suite is green before any mutant -- is not covered by
    ``budget_per_candidate`` and is deliberately NOT bounded by it here:
    a baseline runs the whole suite while a mutant runs it once under a
    per-mutant bound. The first baseline can also pay cold-cache,
    fixture-setup and first-run compilation costs that later mutant
    invocations do not, so reusing the per-candidate value can refuse healthy
    lanes. On an unbounded lane that one command is
    therefore bounded only by the caller's own stall detection, for which
    B064's ``command_running`` heartbeat is the signal when ``--progress``
    is enabled. B076 is ruled by A-457: no baseline key is added, and this
    function's admission rule does not claim that the baseline itself is
    bounded.
    """
    rigor = tuple(rigor)
    r2 = "R2" in rigor
    r3 = "R3" in rigor
    ingested_r2 = (
        r2
        and judge is not None
        and judge.mutation is not None
        and judge.mutation.is_ingested
    )
    native_r2 = r2 and not ingested_r2
    if not native_r2:
        which = "an ingested R2" if ingested_r2 else "an R0/R1"
        # Said explicitly whenever R3 is in play, because an author who just
        # declared `budget_per_attempt` reads a bare "no per-unit bound to
        # require" as a contradiction of the lane in front of them.
        canary_note = (
            " Declaring R3 does not change this: "
            "'judge.canary.budget_per_attempt' bounds one canary probe, "
            "never this lane's own command, which is what produces the R0 "
            "status and the R1 coverage artifact."
            if r3
            else ""
        )
        raise LaneConfigError(
            f"{where}: budget = {UNBOUNDED_BUDGET!r} is refused on this lane: "
            f"{which} lane is ONE command, so it has no per-unit bound to "
            f"require and 'budget' is its only liveness bound; declaring "
            f"{UNBOUNDED_BUDGET!r} would leave it with none at all."
            f"{canary_note} Declare a duration "
            f"(rigor declared here: {list(rigor)})"
        )
    missing: list[str] = []
    # (B091/D-23) An OMITTED `budget_per_candidate` no longer leaves a
    # candidate unbounded -- it now means "auto" (see
    # `MUTATION_BUDGET_PER_CANDIDATE_AUTO`'s own docstring), so it no longer
    # violates this function's own invariant ("every unit of the lane's work
    # carries its own bound") and is no longer refused here. Only the
    # EXPLICIT `"none"` opt-out still does: it is the one spelling that asks
    # for a genuinely unbounded mutant command on a lane that just declared
    # every unit of its work must be bounded.
    if (
        r2
        and not ingested_r2
        and (
            judge is None
            or judge.mutation is None
            or judge.mutation.budget_per_candidate == MUTATION_BUDGET_PER_CANDIDATE_NONE
        )
    ):
        missing.append(
            "judge.mutation.budget_per_candidate (declared 'none': every "
            "mutant command would be unbounded before, and still is wherever "
            "the no-progress watch is not armed -- declare a duration or the "
            "omitted 'auto')"
        )
    if r3 and (
        judge is None
        or judge.canary is None
        or judge.canary.budget_per_attempt is None
    ):
        missing.append("judge.canary.budget_per_attempt (one canary probe)")
    if missing:
        raise LaneConfigError(
            f"{where}: budget = {UNBOUNDED_BUDGET!r} requires every unit of "
            f"the lane's work to carry its own bound; this lane declares no "
            f"bound for: {', '.join(missing)}"
        )


def _required_judge_fields(rigor: Iterable[str]) -> tuple[str, ...]:
    """The union of what every DECLARED rigor level requires (A-017/A-048)."""
    required: list[str] = []
    for level in rigor:
        for field in JUDGE_FIELDS_BY_RIGOR[level]:
            if field not in required:
                required.append(field)
    return tuple(required)


def _load_judge(
    table: Any,
    rigor: Iterable[str],
    where: str,
    project_root: Path,
    #: (B091/RW-36) the lane's OWN declared argv, threaded through only so
    #: `_load_mutation` can refuse `judge.mutation.liveness = true` at LOAD
    #: time when it names a lane whose argv does not literally invoke
    #: pytest -- the same `argv_invokes_pytest` predicate the runtime
    #: injection path uses, so the load-time refusal and the runtime
    #: behaviour can never disagree about which lanes qualify.
    argv: tuple[str, ...],
) -> JudgeConfig | None:
    rigor = tuple(rigor)
    required = list(_required_judge_fields(rigor))

    if table is None:
        if required:
            raise LaneConfigError(
                f"{where}: declares rigor {list(rigor)} but has no [judge] table; "
                f"that rigor requires judge.{{{', '.join(required)}}}"
            )
        # A-048: an R0-only lane has NO [judge] table, and that is correct.
        return None

    if not isinstance(table, dict):
        raise LaneConfigError(
            f"{where}: 'judge' must be a table, got {_type_name(table)}"
        )

    unknown = sorted(
        set(table)
        - set(_KNOWN_JUDGE_FIELDS)
        - {"attestation_dir", "adjudication_dir", "evidence"}
    )
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown judge key(s): {', '.join(unknown)}; expected only: "
            f"{', '.join((*_KNOWN_JUDGE_FIELDS, 'attestation_dir', 'adjudication_dir', 'evidence'))}"
        )

    # wave-1 §5, A-260: `mode`/`targets` and §4/A-259's `require_branch` are
    # R1-specific and OPTIONAL -- legal only on a lane declaring R1, and
    # deliberately not folded into the generic per-rigor `required` set the
    # way `fail_under`/`allow_excluded` are (this loader has never had a
    # genuinely optional judge field before evidence/attestation_dir, and
    # those are a separate axis entirely). `targets` is the one exception:
    # it becomes REQUIRED, but only once `mode` resolves to `"whole_target"`,
    # which is why it is folded into `required` below rather than treated
    # like its two siblings.
    r1_declared = "R1" in rigor
    r2_declared = "R2" in rigor
    mode_declared = "mode" in table
    if mode_declared and not (r1_declared or r2_declared):
        raise LaneConfigError(
            f"{where}: declares 'judge.mode' but rigor {list(rigor)} includes "
            f"neither R1 nor R2; mode selects the judging SCOPE both tiers "
            f"read (A-325), so on a lane with neither it reads nothing"
        )
    mode: str | None = None
    if mode_declared:
        mode = _as_str(table["mode"], where, "judge.mode")
        if mode not in JUDGE_MODES:
            raise LaneConfigError(
                f"{where}: 'judge.mode' must be one of {sorted(JUDGE_MODES)}, "
                f"got {mode!r}"
            )
    # A-260: absent means "changed_lines" -- the only mode that existed
    # before this wave. `mode` itself (the JudgeConfig field) stays the
    # DECLARED value or None; only this local variable resolves the default,
    # and only to decide `required`/the canary interaction below.
    effective_mode = mode if mode is not None else "changed_lines"

    require_branch_declared = "require_branch" in table
    if require_branch_declared and not r1_declared:
        raise LaneConfigError(
            f"{where}: declares 'judge.require_branch' but rigor "
            f"{list(rigor)} does not include R1"
        )

    # B019/A-328. `base_source` is optional and, like `require_branch`, is
    # not folded into any `JUDGE_FIELDS_BY_RIGOR` tuple -- it is a policy ABOUT
    # `base`, so it is legal exactly where `base` is: on a changed-line lane
    # declaring R1 and/or R2. Every other placement is inert config and is
    # refused by name here rather than by the generic surplus message below,
    # which would say the rigor "reads none of judge.{base_source}" and send
    # the operator looking for the wrong mistake.
    base_source = None
    if "base_source" in table:
        base_source = _as_str(table["base_source"], where, "judge.base_source")
        if base_source not in JUDGE_BASE_SOURCES:
            raise LaneConfigError(
                f"{where}: 'judge.base_source' must be one of "
                f"{sorted(JUDGE_BASE_SOURCES)}, got {base_source!r}"
            )
        if not (r1_declared or r2_declared):
            raise LaneConfigError(
                f"{where}: declares 'judge.base_source' but rigor "
                f"{list(rigor)} includes neither R1 nor R2 -- no tier here "
                f"reads a comparison commit, so naming who supplies one is "
                f"inert config"
            )
        if effective_mode == "whole_target":
            raise LaneConfigError(
                f"{where}: declares 'judge.base_source' under judge.mode = "
                f"'whole_target' -- whole-target scope replaces the diff at "
                f"every tier, so no tier reads a comparison commit and "
                f"delegating one to the gate request declares nothing "
                f"(A-325's own rule for 'judge.base', which this key is a "
                f"policy about)"
            )
        if base_source == "request" and "base" in table:
            raise LaneConfigError(
                f"{where}: declares BOTH 'judge.base' and judge.base_source = "
                f"'request'. Exactly one comparison base can be read, so "
                f"whichever loses is inert config that cannot fail loudly if "
                f"it is wrong (A-062). Delete 'judge.base' to let the invoking "
                f"gate request supply it with --request-base, or delete "
                f"'judge.base_source' to keep the lane's own declared base."
            )

    targets_declared = "targets" in table
    if targets_declared and effective_mode != "whole_target":
        raise LaneConfigError(
            f"{where}: declares 'judge.targets' but judge.mode is not "
            f"'whole_target' -- a target list under changed-line mode does "
            f"nothing and silently declaring one is how a consumer comes to "
            f"believe a floor is enforced when it is not"
        )

    # B074. The opt-out is scoped by NAME here, exactly as `require_branch`
    # and `base_source` are, rather than folded into any
    # `JUDGE_FIELDS_BY_RIGOR` tuple: it is optional in the one place that
    # reads it, so it can never be a member of `required`, and the generic
    # surplus message below would send an operator looking for the wrong
    # mistake ("rigor reads none of judge.{allow_test_path_targets}" is true
    # of an R2-only whole-target lane for a reason that has nothing to do
    # with rigor arithmetic).
    #
    # Both placements are refused because both are INERT (A-062): the flag is
    # read at exactly two sites, `evaluate._resolve_whole_target` and
    # `runner._mutation_targets_whole`, which resolve the SAME `judge.targets`
    # list one tier apart. Both are whole-target-only, and R1 is required
    # because it is the tier that records the effective policy into the
    # verdict (`judgment.r1.allow_test_path_targets`) -- an R2-only lane
    # would honour the flag with nothing in the artifact saying it did, which
    # is the auditability half of B074's own acceptance.
    allow_test_path_targets = None
    if "allow_test_path_targets" in table:
        allow_test_path_targets = _as_bool(
            table["allow_test_path_targets"], where, "judge.allow_test_path_targets"
        )
        if effective_mode != "whole_target":
            raise LaneConfigError(
                f"{where}: declares 'judge.allow_test_path_targets' but "
                f"judge.mode is not 'whole_target' -- the flag relaxes the "
                f"test-path gate on an EXPLICITLY DECLARED judge.targets "
                f"entry, and changed-line mode declares no targets, so here "
                f"it is inert config that cannot fail loudly if it is wrong. "
                f"The changed-line sweep's own test-path exclusion is not "
                f"overridable by design"
            )
        if not r1_declared:
            raise LaneConfigError(
                f"{where}: declares 'judge.allow_test_path_targets' but "
                f"rigor {list(rigor)} does not include R1. R1 is the tier "
                f"that RECORDS the effective policy into the verdict "
                f"(judgment.r1.allow_test_path_targets), so an R2-only lane "
                f"would relax its own target gate with nothing in the "
                f"artifact saying it did -- which is the auditability the "
                f"flag exists to provide. Declare R1 alongside R2"
            )

    if effective_mode == "whole_target":
        # A-260/§5 as corrected by A-325: `base` resolves nothing for a
        # whole-target lane at EITHER tier, so it moves OUT of `required`
        # here -- the generic surplus check below then refuses it as inert
        # config if the lane still declares it (A6 addendum, extending
        # A-062's own argument). `targets` moves IN: required and non-empty
        # precisely in this mode.
        #
        # The two SQL carve-outs this branch used to carry are GONE (B033/
        # A-325). The earlier `"R2" not in rigor and declared_language !=
        # "sql"` guard forced a SQL R1-only whole-target lane to declare an
        # inert `base` (the inverse of docs/CONSUMERS.md's own rule) while
        # never firing on an R2 lane at all, and it left `judge.base`
        # REQUIRED on a whole-target R2 lane that reads it nowhere:
        # `whole_file_r2` skips both `check_resolved_base_is_head` and the
        # `git diff`, and a whole-target R1 never resolves a base either (evaluate_r1's
        # own docstring). Whole-target scope and a comparison commit are
        # mutually exclusive by construction, in every language.
        # This mode is legal only on R1/R2, and each of those rigor entries
        # requires `base`; the whole-target policy removes that required key
        # unconditionally. A membership guard here would add an impossible
        # false branch.
        required.remove("base")
        # `targets` is never a member of any `JUDGE_FIELDS_BY_RIGOR` tuple
        # (only this mode-specific branch ever requires it), so it can
        # never already be in `required` here -- appended unconditionally
        # rather than guarded by a membership check that could never be
        # false, which would be an unreachable branch, not a real guard.
        required.append("targets")
    elif base_source == "request":
        # B019/A-328: the lane still REQUIRES changed-line judging; what it
        # has delegated is only the identity of the commit. `base` therefore
        # leaves `required` here -- the same move `whole_target` makes above,
        # for the mirror-image reason -- and the explicit both-declared
        # refusal above (not the generic surplus message) is what catches a
        # lane that delegates and hardcodes at once.
        # `base_source = "request"` is legal only on R1/R2, and each requires
        # `base`; delegation therefore always removes the required key.
        required.remove("base")
    required = tuple(required)

    for field in required:
        if field not in table:
            hint = " (judge.mode = 'whole_target')" if field == "targets" else ""
            raise LaneConfigError(
                f"{where}: declares rigor {list(rigor)} but is missing required "
                f"field 'judge.{field}'{hint}"
            )

    # P26/A-209, widened B004/A-430 to a PER-SOURCE rule. Up to v9 the only
    # declarable `judge.evidence[].source` was `"attested"`, so
    # `has_attestation_dir == has_evidence` and "both present or both absent"
    # said the same thing. Now that `"adjudicated"` is also declarable, the
    # HOW pair is separate per source: `judge.attestation_dir` present iff
    # `judge.evidence` declares at least one `source = "attested"` entry;
    # `judge.adjudication_dir` present iff it declares at least one
    # `source = "adjudicated"` entry. A lane may declare both dirs, one, or
    # neither -- never counted toward `required`/`surplus` below, and every
    # lane file that loaded under the OLD rule loads byte-identically under
    # this one (an all-attested `judge.evidence` satisfies both new checks
    # exactly as it satisfied the old single check).
    #
    # `evidence_items` is parsed HERE, once, rather than only at the
    # assignment point below, so this rule can inspect actual declared
    # sources rather than merely the array's presence; the assignment point
    # below reuses this same parse instead of a second one.
    evidence_items = (
        _load_evidence(table["evidence"], where) if "evidence" in table else ()
    )
    has_attestation_dir = "attestation_dir" in table
    has_adjudication_dir = "adjudication_dir" in table
    has_attested_entry = any(item.source == "attested" for item in evidence_items)
    has_adjudicated_entry = any(item.source == "adjudicated" for item in evidence_items)
    if has_attestation_dir != has_attested_entry:
        raise LaneConfigError(
            f"{where}: 'judge.attestation_dir' must be present if, and only "
            f"if, 'judge.evidence' declares at least one source='attested' "
            f"entry"
        )
    if has_adjudication_dir != has_adjudicated_entry:
        raise LaneConfigError(
            f"{where}: 'judge.adjudication_dir' must be present if, and only "
            f"if, 'judge.evidence' declares at least one source='adjudicated' "
            f"entry"
        )

    # A-062 (controller ruling, overriding this package's first reading).
    # Judge config for a rigor level the lane does NOT declare is refused.
    #
    # The argument for allowing it was that the rigor list is the claim, so
    # surplus config claims nothing. That is true of the DATA and false of the
    # READER: `fail_under = 100` on an R0 lane looks exactly like a coverage
    # floor and is not one -- nothing reads it, so if it is wrong nothing fails
    # (AGENTS.md 4.2a). This project's whole subject is a declaration implying
    # capability that does not exist; dstdns's five-lane table over two real
    # lanes is the named specimen, and this is the same shape one level down.
    #
    # The cost is the "write the config, enable the level later" workflow,
    # which is a habit rather than a requirement: declaring the level is one
    # line in the same edit. The remedy is always visible in the message.
    surplus = sorted(
        set(table)
        - set(required)
        # B033/A-325: `targets` is NOT exempt any more. It was added to this
        # set alongside the SQL carve-out above, and with that carve-out gone
        # the exemption is not merely unnecessary but wrong: `targets` is a
        # member of `required` in the one mode that reads it, so exempting it
        # could only ever hide a declaration nothing reads.
        # B019/A-328: `base_source` joins `mode`/`require_branch` here for
        # their reason exactly -- it is optional in every rigor that reads it,
        # so it can never be a member of `required`, and its own placement
        # rules are enforced by name above rather than by this message.
        - {
            "attestation_dir",
            "adjudication_dir",
            "evidence",
            "mode",
            "require_branch",
            "base_source",
            # B074: joins the three above for their reason exactly -- optional
            # in the only mode that reads it, so never a member of `required`,
            # with its own placement rules enforced by name above.
            "allow_test_path_targets",
        }
    )
    if surplus:
        raise LaneConfigError(
            f"{where}: declares rigor {list(rigor)}, which reads none of "
            f"judge.{{{', '.join(surplus)}}} -- so that configuration is inert "
            f"and cannot fail loudly if it is wrong. Either declare the rigor "
            f"level that consumes it, or delete it."
        )

    language = None
    if "language" in table:
        language = _as_str(table["language"], where, "judge.language")
        if not language:
            raise LaneConfigError(f"{where}: 'judge.language' is empty")

    source_roots: tuple[str, ...] | None = None
    source_root_paths: tuple[Path, ...] | None = None
    if "source_roots" in table:
        declared = _as_str_list(table["source_roots"], where, "judge.source_roots")
        if not declared:
            raise LaneConfigError(
                f"{where}: 'judge.source_roots' is empty; a lane that measures "
                f"nothing gates nothing"
            )
        source_roots = tuple(declared)
        source_root_paths = tuple(
            _resolve_source_root(raw, where, project_root) for raw in declared
        )

    fail_under = None
    if "fail_under" in table:
        fail_under = _as_float(table["fail_under"], where, "judge.fail_under")
        if not is_percentage(fail_under):
            raise LaneConfigError(
                f"{where}: 'judge.fail_under' must be a percentage between 0 and "
                f"100, got {fail_under}"
            )

    allow_excluded = None
    if "allow_excluded" in table:
        allow_excluded = _as_bool(
            table["allow_excluded"], where, "judge.allow_excluded"
        )

    coverage = None
    if "coverage" in table:
        coverage = _load_coverage(table["coverage"], where, language, project_root)

    mutation = None
    if "mutation" in table:
        mutation = _load_mutation(table["mutation"], where, language, project_root, argv)
    canary = None
    if "canary" in table:
        canary = _load_canary(table["canary"], where, project_root, source_root_paths)

    base = None
    if "base" in table:
        base = _as_str(table["base"], where, "judge.base")
        if not base:
            raise LaneConfigError(f"{where}: 'judge.base' is empty")

    require_branch = None
    if require_branch_declared:
        require_branch = _as_bool(
            table["require_branch"], where, "judge.require_branch"
        )

    targets = None
    if targets_declared:
        targets = _load_targets(table["targets"], where)

    attestation_dir = None
    if has_attestation_dir:
        attestation_dir = _validate_evidence_dir(
            table["attestation_dir"], where, "attestation_dir"
        )
    adjudication_dir = None
    if has_adjudication_dir:
        adjudication_dir = _validate_evidence_dir(
            table["adjudication_dir"], where, "adjudication_dir"
        )
    # `evidence_items` was already parsed above (per-source pairing rule);
    # reused here rather than parsed a second time. Non-empty iff the lane
    # declared `judge.evidence` at all (`_load_evidence` refuses an empty
    # array), so this matches the old `evidence = None` default exactly.
    evidence = evidence_items if evidence_items else None

    return JudgeConfig(
        language=language,
        source_roots=source_roots,
        source_root_paths=source_root_paths,
        fail_under=fail_under,
        allow_excluded=allow_excluded,
        coverage=coverage,
        mutation=mutation,
        canary=canary,
        base=base,
        base_source=base_source,
        mode=mode,
        targets=targets,
        require_branch=require_branch,
        allow_test_path_targets=allow_test_path_targets,
        attestation_dir=attestation_dir,
        adjudication_dir=adjudication_dir,
        evidence=evidence,
    )


def _validate_evidence_dir(value: Any, where: str, field_name: str) -> str:
    """The closed ``judge.attestation_dir``/``judge.adjudication_dir`` grammar
    (P26/A-210; B004/A-430 generalises it to a second field over the SAME
    grammar rather than a second copy WITHIN this module): canonical,
    nonempty, project-relative POSIX spelling, 1..4,096 UTF-8 bytes and at
    most 128 nonempty components; not absolute; no ``.``/``..``/repeated
    slash/trailing slash/NUL/control character (U+0000..U+001F, U+007F).
    Existence is not required at load time -- runtime descriptor traversal
    owns absence and symlink/type facts (:func:`assay.safeio.read_bounded_input`).

    *field_name* is ``"attestation_dir"`` or ``"adjudication_dir"``, used only
    to name the offending field in every message -- this module and
    :mod:`assay.attestation`/:mod:`assay.adjudication` stay independent
    readers of the same grammar (see the constants' own comment above), so
    this is NOT shared across that module boundary, only within this one.
    """
    label = f"judge.{field_name}"
    if not is_nonempty_str(value):
        raise LaneConfigError(
            f"{where}: '{label}' must be a non-empty string, "
            f"got {_type_name(value)}"
        )
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} cannot be encoded as "
            f"UTF-8: {exc}"
        ) from exc
    if not (1 <= len(encoded) <= MAX_ATTESTATION_DIR_BYTES):
        raise LaneConfigError(
            f"{where}: '{label}' must be 1..{MAX_ATTESTATION_DIR_BYTES} "
            f"UTF-8 bytes, got {len(encoded)}"
        )
    if value.startswith("/"):
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} must not be absolute"
        )
    if any(ch in _ATTESTATION_DIR_CONTROL for ch in value):
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} contains a control character"
        )
    if PurePosixPath(value).as_posix() != value:
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} is not canonical POSIX "
            f"spelling (no repeated slash, trailing slash, or '.' component)"
        )
    parts = value.split("/")
    if "." in parts or ".." in parts:
        # A-210's "no `.`/`..`". The canonical-spelling check above catches
        # every EMBEDDED dot component ("./a", "a/."), because PurePosixPath
        # normalises those away -- but not a bare ".", which round-trips as
        # itself and would otherwise be an accepted spelling for the project
        # root. ".assay/attestations" is unaffected: a leading-dot FILENAME is
        # not a "." component.
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} contains a "
            f"'.' or '..' component"
        )
    if len(parts) > MAX_ATTESTATION_DIR_COMPONENTS:
        raise LaneConfigError(
            f"{where}: '{label}' {value!r} has more than "
            f"{MAX_ATTESTATION_DIR_COMPONENTS} components"
        )
    return value


def _load_evidence(value: Any, where: str) -> tuple[EvidenceConfig, ...]:
    """The closed ``judge.evidence`` grammar (P26/A-209, widened B004/A-430):
    1..64 entries, input order preserved, exactly the inline keys
    ``source``/``key``, ``source`` one of :data:`EVIDENCE_SOURCES`
    (``"attested"`` or ``"adjudicated"``), and no duplicate ``(source, key)``.
    An ``"adjudicated"`` entry's ``key`` is additionally checked against
    :data:`assay.vocabulary.ADJUDICATED_EVIDENCE_KEYS` -- the closed set of
    REGISTERED adjudicators (:data:`assay.adjudication.ADJUDICATORS`) --
    because unlike an attested key (free-form; absence of the file it names
    is a runtime ``MISSING_ATTESTATION``, not a load-time error), an
    adjudicated key selects which PARSER runs, and an unregistered one can
    never be dispatched.
    """
    if not isinstance(value, list):
        raise LaneConfigError(
            f"{where}: 'judge.evidence' must be an array, got {_type_name(value)}"
        )
    if not (MIN_EVIDENCE_DECLARATIONS <= len(value) <= MAX_EVIDENCE_DECLARATIONS):
        raise LaneConfigError(
            f"{where}: 'judge.evidence' must declare "
            f"{MIN_EVIDENCE_DECLARATIONS}..{MAX_EVIDENCE_DECLARATIONS} entries, "
            f"got {len(value)}"
        )
    items: list[EvidenceConfig] = []
    seen: set[tuple[str, str]] = set()
    for index, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise LaneConfigError(
                f"{where}: 'judge.evidence[{index}]' must be a table, got "
                f"{_type_name(entry)}"
            )
        unknown = sorted(set(entry) - set(_EVIDENCE_FIELDS))
        if unknown:
            raise LaneConfigError(
                f"{where}: unknown judge.evidence[{index}] key(s): "
                f"{', '.join(unknown)}; expected only: {', '.join(_EVIDENCE_FIELDS)}"
            )
        for field in _EVIDENCE_FIELDS:
            if field not in entry:
                raise LaneConfigError(
                    f"{where}: missing required field 'judge.evidence[{index}].{field}'"
                )
        source = _as_str(entry["source"], where, f"judge.evidence[{index}].source")
        if source not in EVIDENCE_SOURCES:
            raise LaneConfigError(
                f"{where}: 'judge.evidence[{index}].source' must be one of "
                f"{sorted(EVIDENCE_SOURCES)}, got {source!r}"
            )
        key = _as_str(entry["key"], where, f"judge.evidence[{index}].key")
        if not _EVIDENCE_KEY_RE.fullmatch(key):
            raise LaneConfigError(
                f"{where}: 'judge.evidence[{index}].key' {key!r} does not match "
                f"the closed grammar {_EVIDENCE_KEY_RE.pattern!r}"
            )
        if source == "adjudicated" and key not in ADJUDICATED_EVIDENCE_KEYS:
            raise LaneConfigError(
                f"{where}: 'judge.evidence[{index}].key' {key!r} is not a "
                f"registered adjudicator; expected one of "
                f"{sorted(ADJUDICATED_EVIDENCE_KEYS)}"
            )
        identity = (source, key)
        if identity in seen:
            raise LaneConfigError(
                f"{where}: 'judge.evidence' declares {identity} more than once"
            )
        seen.add(identity)
        items.append(EvidenceConfig(source=source, key=key))
    return tuple(items)


def _validate_artifact_path(value: Any, where: str, project_root: Path, field: str) -> str:
    """The project-relative OUTPUT-artifact path grammar (P17 work item 3),
    shared by every declared artifact a lane's own command later WRITES:
    ``judge.coverage.artifact`` and, as of P34/W4, ``judge.mutation.
    equivalence_artifact``/``kill_signal_artifact`` -- the identical
    containment reasoning :func:`_resolve_source_root` already applies to
    ``source_roots``, one field over. A non-empty string, never absolute,
    and resolving beneath *project_root* once ``..`` and any symlink are
    collapsed. Existence is deliberately NOT checked here: every one of
    these paths is an OUTPUT the lane's own command writes, so it need not
    exist yet when ``assay.toml`` loads (A-048's own timing) -- only
    :mod:`assay.runner`'s own RUNTIME checks (tracked-by-git, in
    particular) need live filesystem/git state, and belong to the module
    that actually executes the lane.

    *field* is the fully-dotted config key *value* came from (e.g.
    ``"judge.coverage.artifact"``), so one shared function still names the
    SPECIFIC offending field in every message (AGENTS.md 4.2a) -- extracting
    this out of :func:`_load_coverage` must not cost a reader the ability to
    tell which of the three call sites refused.
    """
    artifact = _as_str(value, where, field)
    if not artifact:
        raise LaneConfigError(f"{where}: '{field}' is empty")
    if Path(artifact).is_absolute():
        raise LaneConfigError(
            f"{where}: '{field}' {artifact!r} is absolute; it is relative "
            f"to the directory containing assay.toml ({project_root})"
        )
    resolved_artifact = (project_root / artifact).resolve()
    if not resolved_artifact.is_relative_to(project_root):
        raise LaneConfigError(
            f"{where}: '{field}' {artifact!r} resolves to "
            f"{resolved_artifact}, which is not contained beneath the "
            f"project root {project_root} (via '..' or a symlink) -- a lane "
            f"must not be able to point '{field}' outside the project it "
            f"declares"
        )
    return artifact


def _load_coverage(
    value: Any, where: str, language: str | None, project_root: Path
) -> CoverageConfig:
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: 'judge.coverage' must be a table, got {_type_name(value)}"
        )
    known = (*_COVERAGE_FIELDS, *_COVERAGE_OPTIONAL_FIELDS)
    unknown = sorted(set(value) - set(known))
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown judge.coverage key(s): {', '.join(unknown)}; "
            f"expected only: {', '.join(known)}"
        )
    for field in _COVERAGE_FIELDS:
        if field not in value:
            raise LaneConfigError(
                f"{where}: missing required field 'judge.coverage.{field}'"
            )
    fmt = _as_str(value["format"], where, "judge.coverage.format")
    if not fmt:
        raise LaneConfigError(f"{where}: 'judge.coverage.format' is empty")
    artifact = _validate_artifact_path(
        value["artifact"], where, project_root, "judge.coverage.artifact"
    )
    if fmt not in FORMAT_REGISTRY:
        # A-068: cross-checked against the parser registry's own keys, not a
        # second hardcoded list, so the vocabulary can never drift out of
        # sync with what P03's registry actually parses.
        raise LaneConfigError(
            f"{where}: 'judge.coverage.format' {fmt!r} is not a format the "
            f"parser registry knows; declared formats: "
            f"{sorted(FORMAT_REGISTRY)}"
        )
    # (A-406, DA-R1) A language whose adapter is judged from block extents may
    # only declare a format that CARRIES them. Checked AFTER format-registry
    # membership so an unknown format is still reported as unknown -- naming
    # the language would misdirect a plain typo -- and BEFORE the producer,
    # because a producer name is only meaningful once the format is one this
    # lane may use at all.
    #
    # WHY AT LOAD, and not where the profile is parsed. `judge.language` and
    # `judge.coverage.format` are independent by design, so a Go lane
    # declaring `format = "lcov"` is a file assay used to ACCEPT: the profile
    # then arrived with no block extents, `runner` marked it
    # statement-attributed vacuously, and A-392's guard -- the whole point of
    # which is to make skipping the oracle impossible -- waved it through with
    # no oracle and no `helpers` entry. lcov converted from a Go coverprofile
    # carries exactly the naive block expansion A-392 exists to refuse, so the
    # verdict would have been wrong in the direction that looks right.
    # Refusing here means the lane never runs at all, which is the earliest
    # and cheapest place the fault is knowable: it is a property of the file,
    # not of any artifact.
    attributable = STATEMENT_ATTRIBUTABLE_FORMATS_BY_LANGUAGE.get(language or "")
    if attributable is not None and fmt not in attributable:
        readable = ", ".join(
            f"{name!r} (producers: {', '.join(COVERAGE_PRODUCERS_BY_FORMAT[name])})"
            if name in COVERAGE_PRODUCERS_BY_FORMAT
            else repr(name)
            for name in sorted(attributable)
        )
        raise LaneConfigError(
            f"{where}: judge.language = {language!r} is judged from the block "
            f"extents its coverage records carry -- its executable lines are "
            f"derived from the source by a statement-position oracle, never "
            f"read off the artifact -- but 'judge.coverage.format' is "
            f"{fmt!r}, which carries no block extents. A format like {fmt!r} "
            f"produced from a {language} coverage profile by a converter "
            f"reports each block's whole extent as executable lines, counting "
            f"function signatures, closing braces and `case` labels as code, "
            f"and assay would have no way to tell that from statement truth. "
            f"Declare instead: {readable}"
        )
    producer = _load_coverage_producer(value, where, fmt)
    return CoverageConfig(format=fmt, artifact=artifact, producer=producer)


def _load_coverage_producer(
    value: Mapping[str, Any], where: str, fmt: str
) -> str | None:
    """``judge.coverage.producer`` (B045) -- the declared, closed, PER-FORMAT
    producer name, or ``None`` when the format allows the omission and the
    file took it.

    The refusal order is deliberate and is the whole point of the key. A name
    this build KNOWS but refuses (``vitest-v8``, ``jest-v8``, ``c8``) is
    tested BEFORE catalogue membership, exactly as
    ``WITHDRAWN_MUTATION_OPERATORS`` already is one field over: a consumer who
    declared the unsound Vitest provider must be told what is wrong with it
    and how to fix it, not merely that the string is not in a list.
    """
    open_vocabulary = COVERAGE_PRODUCERS_BY_FORMAT.get(fmt)
    declared = value.get("producer")

    if declared is None:
        if fmt in COVERAGE_PRODUCER_REQUIRED_FORMATS:
            assert open_vocabulary is not None
            allowed = [
                name
                for name in open_vocabulary
                if name not in REFUSED_COVERAGE_PRODUCERS
            ]
            raise LaneConfigError(
                f"{where}: missing required field 'judge.coverage.producer'; "
                f"format {fmt!r} is written by several producers that "
                f"DISAGREE about what its contents mean (A-344: what "
                f"`branchMap` is; A-346: whether a line ran), so there is no "
                f"value assay could imply that is correct in every context. "
                f"Declare one of: {allowed}"
            )
        return None

    producer = _as_str(declared, where, "judge.coverage.producer")
    if not producer:
        raise LaneConfigError(f"{where}: 'judge.coverage.producer' is empty")

    if open_vocabulary is None:
        raise LaneConfigError(
            f"{where}: 'judge.coverage.producer' {producer!r} is declared for "
            f"format {fmt!r}, which has no open producer vocabulary; assay "
            f"does not accept a producer name it cannot check or explain "
            f"(DESIGN-GUIDE §5 -- no speculative names). Formats with an open "
            f"vocabulary: {sorted(COVERAGE_PRODUCERS_BY_FORMAT)}"
        )

    if producer in REFUSED_COVERAGE_PRODUCERS and producer in open_vocabulary:
        raise LaneConfigError(
            f"{where}: 'judge.coverage.producer' {producer!r} is a known "
            f"producer of {fmt!r} that assay REFUSES to gate on: "
            f"{REFUSED_COVERAGE_PRODUCERS[producer]}"
        )

    if producer not in open_vocabulary:
        allowed = [
            name for name in open_vocabulary if name not in REFUSED_COVERAGE_PRODUCERS
        ]
        raise LaneConfigError(
            f"{where}: 'judge.coverage.producer' {producer!r} is not a "
            f"producer of format {fmt!r}; the vocabulary is closed per "
            f"format, and {fmt!r} accepts: {allowed}"
        )

    return producer


def _load_mutation(
    value: Any,
    where: str,
    language: str | None,
    project_root: Path,
    #: (B091/RW-36) see `_load_judge`'s own parameter docstring.
    argv: tuple[str, ...] = (),
) -> MutationConfig:
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: 'judge.mutation' must be a table, got {_type_name(value)}"
        )
    # (P33/A-227/A-230b, narrowed P34/W4) The two v6 artifact fields are
    # legal ONLY on a `judge.language = "sql"` lane. Checked BEFORE the
    # unknown-key sweep on purpose: for every OTHER language `judge.mutation`
    # is still a closed table that does not name either field, so both are
    # already rejected today as unknown keys -- which means "the declaration
    # is refused" is true with or without this code and distinguishes
    # nothing. The observable is the MESSAGE: a Python or Go lane declaring
    # either gets a refusal that names WHY (language-scoped), not one that
    # reads like a typo (A-227's "the refusal for every other language must
    # survive" is a test, not a note).
    if language != "sql":
        reserved = sorted(set(value) & set(_MUTATION_SQL_ONLY_FIELDS))
        if reserved:
            raise LaneConfigError(
                f"{where}: judge.mutation key(s) {', '.join(reserved)} "
                f"require judge.language = 'sql' (P34); this lane declares "
                f"judge.language = {language!r}, and the v6 verdict contract "
                f"carries these fields only for a sql lane, the only "
                f"language this build ships a producer for"
            )
    unknown = sorted(
        set(value)
        - set(_MUTATION_FIELDS)
        - set(_MUTATION_OPTIONAL_FIELDS)
        - set(_MUTATION_SQL_ONLY_FIELDS)
        - set(_MUTATION_INGESTED_FIELDS)
    )
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown judge.mutation key(s): {', '.join(unknown)}; "
            f"expected only: {', '.join((*_MUTATION_FIELDS, *_MUTATION_OPTIONAL_FIELDS, *_MUTATION_SQL_ONLY_FIELDS, *_MUTATION_INGESTED_FIELDS))}"
        )
    # (B046) The producer fork, decided BEFORE any per-field validation. The
    # discriminator is `format`'s presence and nothing else -- not the lane's
    # language (any language whose tool emits a registered format may ingest)
    # and not the artifact's content (A-007).
    if "format" in value:
        return _load_ingested_mutation(value, where, language, project_root)
    for field in _MUTATION_INGESTED_FIELDS[1:]:
        if field in value:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{field}' requires "
                f"'judge.mutation.format'; it describes an INGESTED mutation "
                f"report -- where the lane's own argv runs a foreign mutation "
                f"tool inside the snapshot and assay judges what it wrote -- "
                f"and without a declared format assay has no parser to read "
                f"that report with. Declare format = "
                f"'mutation-report-json', or drop this key"
            )
    for field in _MUTATION_FIELDS:
        if field not in value:
            raise LaneConfigError(
                f"{where}: missing required field 'judge.mutation.{field}'"
            )
    if "jobs" in value and "jobs_max" in value:
        raise LaneConfigError(
            f"{where}: declare only one of 'judge.mutation.jobs_max' and its "
            "alias 'judge.mutation.jobs'"
        )
    jobs_key = "jobs_max" if "jobs_max" in value else "jobs"
    jobs_max = value[jobs_key] if jobs_key in value else None
    if jobs_key in value:
        if not is_strict_int(jobs_max):
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{jobs_key}' must be an integer, got "
                f"{_type_name(jobs_max)}"
            )
        if jobs_max < 1:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{jobs_key}' must be a positive integer, "
                f"got {jobs_max}"
            )
    max_mutants = value["max_mutants"]
    if not is_strict_int(max_mutants):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.max_mutants' must be an integer, got "
            f"{_type_name(max_mutants)}"
        )
    if not MIN_MAX_MUTANTS <= max_mutants <= MAX_MAX_MUTANTS:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.max_mutants' must be in "
            f"{MIN_MAX_MUTANTS}..{MAX_MAX_MUTANTS:,}, got {max_mutants}"
        )
    operators = _as_str_list(value["operators"], where, "judge.mutation.operators")
    if not operators:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.operators' is empty; a policy that "
            f"selects no operator mutates nothing"
        )
    if len(set(operators)) != len(operators):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.operators' contains a duplicate: "
            f"{operators}"
        )
    # P21 work item 2: a MODULE-LEVEL import now (see the top of this file).
    # The deferred import this used to need existed only because the
    # vocabulary lived in `assay.mutation`, which imports `Lane` from here --
    # a genuine `config -> mutation -> config` cycle. `assay.vocabulary` is a
    # leaf that imports nothing, so the workaround is deleted rather than
    # maintained.
    # (P33/V5-2/O2) The vocabulary is language-qualified and closed PER
    # LANGUAGE, so the cross-check is two questions, not one, and the
    # cross-language answer must come first: `sql:drop-check` on a Python
    # lane IS a known operator, and reporting it as unknown would misname the
    # defect. A flat extension would have let a Python lane declare
    # `drop-check` and then report SQL mutation operators it could not
    # possibly have applied.
    foreign = sorted(
        operator
        for operator in operators
        if operator in MUTATION_OPERATORS
        and language is not None
        and operator_language(operator) != language
    )
    # (A-331) Under v7 the catalogue still SPELLED the two withdrawn
    # operators, so these suggestion lists had to filter them back out.
    # At the v8 cut the spellings are gone from the catalogue itself, so
    # declarable == spellable and the filter would be dead code -- deleted
    # rather than left standing as a no-op that reads like a live guard.
    declarable_for_language = MUTATION_OPERATORS_BY_LANGUAGE.get(language or "", ())
    declarable = MUTATION_OPERATORS
    if foreign:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.operators' names {', '.join(foreign)}, "
            f"which belong to another language; this lane declares "
            f"judge.language = {language!r}, and its operators are: "
            f"{', '.join(declarable_for_language)}"
        )
    # B034/A-326/A-331: the withdrawn check now runs BEFORE the unknown
    # check, and the order is load-bearing rather than cosmetic. Under v7
    # these two names were still in `MUTATION_OPERATORS`, so "unknown" could
    # not fire on them and either order read the same. At the v8 cut the
    # spellings are gone from the catalogue, so a lane file that still
    # carries one is now literally an unknown operator -- and answering a
    # consumer's stale-but-once-legal `python:enum-comparison-swap` with a
    # bare "unknown operator(s)" would misname the defect and hide the one
    # thing they need to be told, which is WHY it went away and what covers
    # it instead.
    withdrawn = sorted(set(operators) & WITHDRAWN_MUTATION_OPERATORS)
    if withdrawn:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.operators' names withdrawn "
            f"operator(s): {', '.join(withdrawn)}. Every site they ever "
            f"produced was already produced by python:compare-swap at the "
            f"same byte span with the same replacement, so declaring both "
            f"emitted each shared site twice and added no coverage. Delete "
            f"them; python:compare-swap already covers ==/!= swapping"
        )
    unknown_operators = sorted(set(operators) - set(MUTATION_OPERATORS))
    if unknown_operators:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.operators' names unknown operator(s): "
            f"{', '.join(unknown_operators)}; known operators: "
            f"{', '.join(declarable)}"
        )
    # (P34/W4) `equivalence_artifact` is REQUIRED on a sql lane -- the
    # carve's single most consequential config decision (§4.3): without it,
    # a mutant that never actually mutated (residue from a previous run
    # still in the database, say) exits 0 and is recorded `survived`, a
    # false statement about the consumer's tests. `kill_signal_artifact`
    # stays optional even on a sql lane (A-223b derives `kill_attribution`
    # from its presence). Both share `judge.coverage.artifact`'s own path
    # grammar via `_validate_artifact_path`, and neither is even INSPECTED
    # for a non-sql lane -- the reserved-key check above already refused
    # any lane that tried to declare one.
    equivalence_artifact: str | None = None
    kill_signal_artifact: str | None = None
    if language == "sql":
        if "equivalence_artifact" not in value:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.equivalence_artifact' is required "
                f"on a sql lane; without it a mutant that never actually "
                f"mutated would be recorded 'survived', a false statement "
                f"about the consumer's tests"
            )
        equivalence_artifact = _validate_artifact_path(
            value["equivalence_artifact"],
            where,
            project_root,
            "judge.mutation.equivalence_artifact",
        )
    if "kill_signal_artifact" in value:
            kill_signal_artifact = _validate_artifact_path(
                value["kill_signal_artifact"],
                where,
                project_root,
                "judge.mutation.kill_signal_artifact",
            )
    budget_per_candidate = value.get("budget_per_candidate")
    if budget_per_candidate is not None:
        if not is_nonempty_str(budget_per_candidate):
            raise LaneConfigError(
                f"{where}: 'judge.mutation.budget_per_candidate' must be a "
                f"non-empty string, got {_type_name(budget_per_candidate)}"
            )
        # (B091/D-23) The two closed non-duration spellings, checked BEFORE
        # `parse_duration` so neither is refused as a malformed duration.
        # "auto" is also what an OMITTED key now means at run time
        # (`MutationConfig.budget_per_candidate` stays `None` for that case
        # -- see the field's own docstring); a lane may still spell it
        # explicitly. "none" is the opt-out this loader used to have no way
        # to express: before B091 the only way to run a candidate genuinely
        # unbounded was to omit the key, which is also the exact shape B090
        # measured hanging a whole lane for 37 minutes. Omission now means
        # bounded (auto); "none" means the author asked for unbounded, in
        # writing, so `run_mutation` can WARN about it instead of it being
        # silent.
        if budget_per_candidate not in (
            MUTATION_BUDGET_PER_CANDIDATE_AUTO,
            MUTATION_BUDGET_PER_CANDIDATE_NONE,
        ):
            try:
                parse_duration(budget_per_candidate)
            except ValueError as exc:
                raise LaneConfigError(
                    f"{where}: 'judge.mutation.budget_per_candidate' {exc}"
                ) from exc
    liveness_raw = value.get("liveness")
    liveness: str | None
    if liveness_raw is None:
        liveness = None
    elif liveness_raw is True:
        liveness = LIVENESS_TRUE
    elif liveness_raw is False:
        liveness = LIVENESS_FALSE
    elif liveness_raw == LIVENESS_AUTO:
        liveness = LIVENESS_AUTO
    else:
        raise LaneConfigError(
            # (Round-1 S4) The accepted TOML spellings, not the internal
            # normalized vocabulary: `liveness = "true"` and
            # `liveness = "false"` (QUOTED) are both refused, so echoing
            # `LIVENESS_POLICIES` here advertised two spellings this very
            # refusal rejects.
            f"{where}: 'judge.mutation.liveness' must be the bare boolean "
            f"true or false, or the string {LIVENESS_AUTO!r}, got "
            f"{liveness_raw!r} (a QUOTED \"true\"/\"false\" is not accepted)"
        )
    # (B091/RW-36) The load-time half of the refusal RW-36 asks for: `true`
    # forced on a lane whose own argv does not literally invoke pytest, or
    # that is not even a python lane, can never actually turn liveness on
    # (`assay.liveness.inject_liveness_plugin` would refuse it the same way
    # the omitted/'auto' case already does) -- refusing it HERE, in writing,
    # at load time, is a clearer diagnostic than a silent runtime WARN a
    # human editing assay.toml would have to go looking for.
    if liveness == LIVENESS_TRUE and not (
        language == "python" and argv_invokes_pytest(argv)
    ):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.liveness = true' requires "
            f"judge.language = 'python' and a lane argv that literally "
            f"invokes pytest (a token 'pytest', a path ending '/pytest', or "
            f"the adjacent pair '-m pytest') -- liveness's os._exit wrapper "
            f"and hung detection exist only for that runner (D-23/RW-33); "
            f"this lane declares judge.language = {language!r} and argv "
            f"{list(argv)!r}. Declare 'auto' (the default) to let assay "
            f"decide per-lane without refusing the load, or 'false' to run "
            f"with the declared/derived budget_per_candidate as the only "
            f"bound"
        )
    liveness_cpu_window: str | None = None
    liveness_idle_floor: str | None = None
    parsed_liveness_durations: dict[str, float] = {}
    for key in ("liveness_cpu_window", "liveness_idle_floor"):
        if key not in value:
            continue
        declared = value[key]
        try:
            parsed = parse_duration(declared)
        except (TypeError, ValueError) as exc:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{key}' {exc}"
            ) from exc
        if not math.isfinite(parsed):
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{key}' must be a finite duration"
            )
        if parsed < 5.0:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{key}' must be at least 5s"
            )
        if parsed > 3600.0:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.{key}' must be at most 1h"
            )
        parsed_liveness_durations[key] = parsed
        if key == "liveness_cpu_window":
            liveness_cpu_window = declared
        else:
            liveness_idle_floor = declared
    if parsed_liveness_durations and liveness == LIVENESS_FALSE:
        key = next(
            key
            for key in ("liveness_cpu_window", "liveness_idle_floor")
            if key in parsed_liveness_durations
        )
        raise LaneConfigError(
            f"{where}: 'judge.mutation.{key}' has no effect when "
            "judge.mutation.liveness = false"
        )
    if parsed_liveness_durations and not (
        language == "python" and argv_invokes_pytest(argv)
    ):
        key = next(
            key
            for key in ("liveness_cpu_window", "liveness_idle_floor")
            if key in parsed_liveness_durations
        )
        raise LaneConfigError(
            f"{where}: 'judge.mutation.{key}' has no effect: liveness can "
            "never activate on this lane"
        )
    identity_exclude = (
        _load_identity_exclude(value["identity_exclude"], where)
        if "identity_exclude" in value
        else None
    )
    shard_index = value.get("shard_index")
    shard_count = value.get("shard_count")
    shard_specified = "shard_index" in value or "shard_count" in value
    if shard_specified and (shard_index is None or shard_count is None):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.shard_index' and "
            f"'judge.mutation.shard_count' must be declared together"
        )
    if shard_specified:
        for field, number in (
            ("shard_index", shard_index),
            ("shard_count", shard_count),
        ):
            if not is_strict_int(number):
                raise LaneConfigError(
                    f"{where}: 'judge.mutation.{field}' must be an integer, got {_type_name(number)}"
                )
        if not 1 <= shard_count <= MAX_SHARD_COUNT:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.shard_count' must be in "
                f"1..{MAX_SHARD_COUNT:,}, got {shard_count}"
            )
        if not 0 <= shard_index < shard_count:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.shard_index' {shard_index} is outside "
                f"0..{shard_count - 1}"
            )
    schedule_high_factor = _load_positive_number(
        value, where, "schedule_high_factor", minimum_exclusive=1.0
    )
    schedule_low_factor = _load_positive_number(
        value, where, "schedule_low_factor", maximum_exclusive=1.0
    )
    prediction_wall_seconds = _load_positive_number(
        value, where, "prediction_wall_seconds"
    )
    prediction_rss_bytes = value.get("prediction_rss_bytes")
    if prediction_rss_bytes is not None and (
        not is_strict_int(prediction_rss_bytes) or prediction_rss_bytes < 1
    ):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.prediction_rss_bytes' must be a positive "
            f"integer byte count, got {prediction_rss_bytes!r}"
        )
    candidate_fail_fast = value.get("candidate_fail_fast", False)
    if type(candidate_fail_fast) is not bool:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.candidate_fail_fast' must be a boolean, "
            f"got {_type_name(candidate_fail_fast)}"
        )
    if candidate_fail_fast:
        if not (language == "python" and argv_invokes_pytest(argv)):
            raise LaneConfigError(
                f"{where}: 'judge.mutation.candidate_fail_fast = true' requires "
                f"judge.language = 'python' and a lane argv that literally "
                f"invokes pytest (a token 'pytest', a path ending '/pytest', or "
                f"the adjacent pair '-m pytest'): the option appends pytest's "
                f"-x and -p no:pytest_cov to candidate runs only; this lane "
                f"declares judge.language = {language!r} and argv {list(argv)!r}"
            )
        try:
            transform_argv(argv)
        except UnrecognizedCoverageOption as exc:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.candidate_fail_fast = true' cannot "
                f"remove the coverage option {str(exc)!r} from the candidate "
                f"command without guessing; only --cov=, --cov-report= and "
                f"--cov-branch are recognized. Drop the option or spell the "
                f"coverage options that way"
            ) from exc
    strict_test_selection = value.get("strict_test_selection", False)
    if type(strict_test_selection) is not bool:
        raise LaneConfigError(
            f"{where}: 'judge.mutation.strict_test_selection' must be a boolean, "
            f"got {_type_name(strict_test_selection)}"
        )
    if strict_test_selection and not (
        language == "python" and argv_invokes_pytest(argv)
    ):
        # The check needs a native Python lane whose argv assay can recognise
        # as pytest. Refusing HERE is what keeps the key from being a silent
        # no-op on a lane the warning itself could never fire on.
        raise LaneConfigError(
            f"{where}: 'judge.mutation.strict_test_selection = true' requires "
            f"judge.language = 'python' and a lane argv that literally invokes "
            f"pytest (a token 'pytest', a path ending '/pytest', or the "
            f"adjacent pair '-m pytest'): the check reads the explicit test "
            f"files that argv names; this lane declares judge.language = "
            f"{language!r} and argv {list(argv)!r}"
        )
    if strict_test_selection:
        # Imported here: the module reaches `verdict`, which imports this one.
        from .selection_check import pytest_selectors

        if pytest_selectors(argv) is None:
            raise LaneConfigError(
                f"{where}: 'judge.mutation.strict_test_selection = true', but "
                f"assay cannot read the pytest options of argv {list(argv)!r} "
                f"(an option outside its known pytest and plugin options, or "
                f"--rootdir, --confcutdir or --pyargs), so the check could "
                f"never run. Remove that option or the key"
            )
    return MutationConfig(
        jobs=None,
        jobs_max=jobs_max,
        max_mutants=max_mutants,
        operators=tuple(operators),
        kill_signal_artifact=kill_signal_artifact,
        equivalence_artifact=equivalence_artifact,
        budget_per_candidate=budget_per_candidate,
        liveness=liveness,
        liveness_cpu_window=liveness_cpu_window,
        liveness_idle_floor=liveness_idle_floor,
        identity_exclude=identity_exclude,
        shard_index=shard_index,
        shard_count=shard_count,
        schedule_high_factor=schedule_high_factor,
        schedule_low_factor=schedule_low_factor,
        prediction_wall_seconds=prediction_wall_seconds,
        prediction_rss_bytes=prediction_rss_bytes,
        candidate_fail_fast=candidate_fail_fast,
        strict_test_selection=strict_test_selection,
    )


def _load_positive_number(
    value: Mapping[str, Any],
    where: str,
    key: str,
    *,
    minimum_exclusive: float | None = None,
    maximum_exclusive: float | None = None,
) -> float | None:
    """A declared ``judge.mutation.<key>``: a finite, positive number (a TOML
    int or float, never a bool) strictly inside the optional bounds."""
    if key not in value:
        return None
    raw = value[key]
    if (
        isinstance(raw, bool)
        or not isinstance(raw, (int, float))
        or not math.isfinite(raw)
        or raw <= 0
        or (minimum_exclusive is not None and raw <= minimum_exclusive)
        or (maximum_exclusive is not None and raw >= maximum_exclusive)
    ):
        bounds = ""
        if minimum_exclusive is not None:
            bounds = f" greater than {minimum_exclusive}"
        if maximum_exclusive is not None:
            bounds = f" below {maximum_exclusive}"
        raise LaneConfigError(
            f"{where}: 'judge.mutation.{key}' must be a finite positive "
            f"number{bounds}, got {raw!r}"
        )
    return float(raw)


def _load_ingested_mutation(
    value: Mapping[str, Any], where: str, language: str | None, project_root: Path
) -> MutationConfig:
    """``judge.mutation`` on an INGESTED lane (B046): the lane's own argv runs
    a foreign mutation tool inside the private snapshot, and assay judges the
    report it wrote.

    **The refusals here are a SECOND layer, not the only one.** The verdict
    model independently forbids ``jobs``/``max_mutants``/``operators``/
    ``equivalence_artifact`` on an ingested ``judgment.r2`` (A-360), and both
    layers are deliberate: the model's refusal protects a document a consumer
    reads back, and this one is what a human editing ``assay.toml`` actually
    sees. A verdict-layer ValueError is not a loader diagnostic, and telling
    someone "your artifact is invalid" when what they need is "assay ran none
    of this, so it declares none of it" is the weaker of the two messages.
    """
    declared_format = _as_str(value["format"], where, "judge.mutation.format")
    if declared_format not in MUTATION_FORMAT_REGISTRY:
        # A-068 one tier over: cross-checked against the parser registry's own
        # keys, never a second hardcoded list.
        raise LaneConfigError(
            f"{where}: 'judge.mutation.format' {declared_format!r} is not a "
            f"mutation-report format the parser registry knows; declared "
            f"formats: {sorted(MUTATION_FORMAT_REGISTRY)}"
        )
    native_only = sorted(
        set(value)
        & (
            set(_MUTATION_FIELDS)
            | {"jobs", "jobs_max", "equivalence_artifact", "identity_exclude"}
        )
    )
    if native_only:
        raise LaneConfigError(
            f"{where}: judge.mutation key(s) {', '.join(native_only)} are "
            f"forbidden on an INGESTED lane (one declaring "
            f"judge.mutation.format). They are assay's OWN R2 policy, and "
            f"assay decided none of it here: the mutation tool your argv runs "
            f"chose its own mutators, its own concurrency and its own "
            f"ceiling, and its equivalence story is its own. Declaring them "
            f"would put that tool's configuration on the wire under assay's "
            f"name -- so the verdict leaves judgment.r2.{native_only[0]} "
            f"ABSENT rather than backfilled. The operators the tool actually "
            f"applied are still recorded, one per mutant, in "
            f"mutation.*[].operator"
        )
    orchestration_only = sorted(
        set(value)
        & {
            "budget_per_candidate", "shard_index", "shard_count", "liveness",
            "liveness_cpu_window", "liveness_idle_floor",
            "schedule_high_factor", "schedule_low_factor",
            "prediction_wall_seconds", "prediction_rss_bytes",
            "candidate_fail_fast",
            "strict_test_selection",
        }
    )
    if orchestration_only:
        raise LaneConfigError(
            f"{where}: judge.mutation key(s) "
            f"{', '.join(orchestration_only)} are forbidden on an INGESTED "
            f"lane: they bound or partition an execution assay performs, and "
            f"on this lane assay executes no mutant at all -- it reads a "
            f"report the lane's own command already produced. Bound the run "
            f"with the lane's own `budget`, and configure the mutation tool's "
            f"own timeout in its own config"
        )

    for field in ("artifact", "fail_under"):
        if field not in value:
            raise LaneConfigError(
                f"{where}: missing required field 'judge.mutation.{field}' "
                f"(required once judge.mutation.format is declared)"
            )
    artifact = _validate_artifact_path(
        value["artifact"], where, project_root, "judge.mutation.artifact"
    )
    fail_under = _as_float(value["fail_under"], where, "judge.mutation.fail_under")
    if not is_percentage(fail_under):
        raise LaneConfigError(
            f"{where}: 'judge.mutation.fail_under' must be in 0.0..100.0, got "
            f"{fail_under}"
        )
    # (B050/A-427, schema v10) The range check above is the WHOLE check now.
    # Up to v9 a second refusal stood here rejecting every value but `100.0`,
    # because the v9 verdict had no `judgment.r2` field that could record
    # WHICH floor was applied: a lane judging at 90 would have emitted a PASS
    # beside recorded survivors with nothing in the document explaining it,
    # and `assay verify`'s own re-derivation would have (correctly) called
    # that document inconsistent. v10 records the floor -- REQUIRED under
    # `producer = "ingested"`, FORBIDDEN under `"native"` -- so the floor is
    # honoured by `mutation.judge_mutation` and read back from the artifact
    # by `verify._check_r2_rederivation`. The refusal's own message named
    # B050 as the wire field a lower floor needs; that field exists, so the
    # refusal is gone rather than relaxed.
    kill_signal_artifact: str | None = None
    if "kill_signal_artifact" in value:
        # Reachable only on a sql lane -- the reserved-key check above already
        # refused it for every other language -- and a sql lane cannot be
        # ingested today anyway (`equivalence_artifact` is required there and
        # forbidden here). Validated rather than assumed absent, so the shape
        # stays honest if a future sql-emitting mutation tool registers a
        # format.
        kill_signal_artifact = _validate_artifact_path(
            value["kill_signal_artifact"],
            where,
            project_root,
            "judge.mutation.kill_signal_artifact",
        )
    if language == "sql":
        raise LaneConfigError(
            f"{where}: judge.language = 'sql' requires "
            f"'judge.mutation.equivalence_artifact' (without it a mutant that "
            f"never actually mutated would be recorded 'survived'), and that "
            f"key is forbidden on an ingested lane -- so a sql lane cannot "
            f"ingest a mutation report in this build. No registered format is "
            f"emitted by a sql mutation tool today, so this combination "
            f"names no real toolchain"
        )
    return MutationConfig(
        format=declared_format,
        artifact=artifact,
        fail_under=fail_under,
        kill_signal_artifact=kill_signal_artifact,
    )


def _load_canary(
    value: Any,
    where: str,
    project_root: Path,
    source_root_paths: tuple[Path, ...] | None,
) -> CanaryConfig:
    """``judge.canary`` (P19, B007/A-432): a closed table -- ``mechanism``,
    and then EXACTLY ONE of the singular ``target`` or the plural ordered
    ``targets`` (with its required ``aggregation`` once it names more than
    one probe).

    P19 admitted only the singular spelling, on the ground that one R3 claim
    is one mechanism execution. B007/A-432 keeps that per PROBE and lifts
    the claim to an ORDERED, bounded ARRAY of them -- so the plural form is
    an addition, never a replacement, and a lane that declared ``target``
    loads byte-unchanged.

    Each target must be a normalized, project-relative path to a REAL,
    ordinary source file contained beneath one of the lane's own declared
    ``source_roots`` -- the identical containment discipline
    :func:`_resolve_source_root` already applies to a source root itself,
    reused here rather than re-derived (both compare two already-resolved
    paths via :meth:`~pathlib.Path.is_relative_to`, so a symlink escape or a
    ``..`` traversal is caught the same way for either). Existence IS
    checked at load time (unlike :func:`_load_coverage`'s own artifact,
    which is this run's own OUTPUT and need not exist yet) -- a canary
    target is real source code :mod:`assay.canary` reads and transforms, so
    a typo'd path is a config mistake this loader can catch instead of a
    bare ``FileNotFoundError`` surfacing deep inside a scratch-copy pipeline.

    Whether *target* is itself a TEST path (an adapter-specific question --
    Python's own convention differs from a future second language's) is
    deliberately NOT decided here: this module carries zero adapter
    knowledge anywhere else (``judge.language`` stays an opaque string all
    the way through), and checking it would mean importing one. That
    rejection belongs to :mod:`assay.canary`'s own orchestration, which
    already receives a real, resolved adapter.
    """
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: 'judge.canary' must be a table, got {_type_name(value)}"
        )
    unknown = sorted(set(value) - set(_CANARY_FIELDS))
    if unknown:
        raise LaneConfigError(
            f"{where}: unknown judge.canary key(s): {', '.join(unknown)}; "
            f"expected only: {', '.join(_CANARY_FIELDS)}"
        )
    if "mechanism" not in value:
        raise LaneConfigError(
            f"{where}: missing required field 'judge.canary.mechanism'"
        )
    # B007/A-432: exactly one of the two spellings, never both and never
    # neither. Stated as its own pair of diagnostics rather than folded into
    # the required-field loop above, because "you declared both" and "you
    # declared neither" are two different mistakes and a lane author fixes
    # them differently.
    singular = "target" in value
    plural = "targets" in value
    if singular and plural:
        raise LaneConfigError(
            f"{where}: 'judge.canary' declares BOTH 'target' and 'targets'; "
            f"declare exactly one -- the singular spelling is the one-probe "
            f"form of the plural one, and two spellings of one list is how "
            f"they disagree"
        )
    if not singular and not plural:
        raise LaneConfigError(
            f"{where}: 'judge.canary' declares neither 'target' nor "
            f"'targets'; a canary must name the source file(s) it transforms"
        )
    mechanism = _as_str(value["mechanism"], where, "judge.canary.mechanism")
    # Deferred, not module-level -- the identical reasoning `_load_mutation`
    # already gives for `assay.mutation.MUTATION_OPERATORS`, one field over:
    # `assay.canary` imports `Lane` from THIS module at ITS OWN module
    # level, so a module-level import here would be a genuine cycle
    # (config -> canary -> config).
    from .canary import CANARY_MECHANISMS

    if mechanism not in CANARY_MECHANISMS:
        raise LaneConfigError(
            f"{where}: 'judge.canary.mechanism' {mechanism!r} is not one of "
            f"{sorted(CANARY_MECHANISMS)}"
        )

    # B007/A-432: ONE per-target rule, applied to whichever spelling the lane
    # used. Every diagnostic names the field the author actually wrote, so
    # the plural form does not inherit a message about a key it never
    # declared.
    if singular:
        declared = [
            _load_canary_target(
                value["target"],
                where=where,
                field="judge.canary.target",
                project_root=project_root,
                source_root_paths=source_root_paths,
            )
        ]
    else:
        raw_targets = value["targets"]
        if not isinstance(raw_targets, list):
            raise LaneConfigError(
                f"{where}: 'judge.canary.targets' must be an array, got "
                f"{_type_name(raw_targets)}"
            )
        # Deferred for the same cycle reason as `CANARY_MECHANISMS` above
        # (`assay.verdict` imports THIS module at its own module level), and
        # imported rather than restated so the measured bound and the closed
        # aggregation vocabulary each keep exactly ONE owner.
        from .verdict import MAX_CANARY_TARGETS, MIN_CANARY_TARGETS

        if not MIN_CANARY_TARGETS <= len(raw_targets) <= MAX_CANARY_TARGETS:
            raise LaneConfigError(
                f"{where}: 'judge.canary.targets' declares "
                f"{len(raw_targets)} target(s); a canary declares between "
                f"{MIN_CANARY_TARGETS} and {MAX_CANARY_TARGETS} (A-432: the "
                f"bound is the measured materialisation cost, not taste)"
            )
        declared = [
            _load_canary_target(
                item,
                where=where,
                field=f"judge.canary.targets[{index}]",
                project_root=project_root,
                source_root_paths=source_root_paths,
            )
            for index, item in enumerate(raw_targets)
        ]
        duplicates = sorted({t for t in declared if declared.count(t) > 1})
        if duplicates:
            raise LaneConfigError(
                f"{where}: 'judge.canary.targets' declares {duplicates} more "
                f"than once; a repeated probe is the same probe"
            )

    # `aggregation` is required IFF the lane declares more than one probe:
    # with one, `any` and `all` denote the same function, so recording one
    # would record a policy the lane never stated (A-432), and
    # `JudgmentR3.__post_init__` states the identical rule on the wire.
    aggregation_declared = "aggregation" in value
    if len(declared) > 1 and not aggregation_declared:
        raise LaneConfigError(
            f"{where}: 'judge.canary' declares {len(declared)} targets but "
            f"no 'aggregation'; with more than one probe the claim's status "
            f"is not defined without one, and assay does not invent a policy "
            f"the lane never stated"
        )
    if len(declared) == 1 and aggregation_declared:
        raise LaneConfigError(
            f"{where}: 'judge.canary.aggregation' is declared beside a "
            f"single target; with one declared probe 'any' and 'all' denote "
            f"the same function, so recording one would record a policy this "
            f"lane never stated"
        )
    aggregation = None
    if aggregation_declared:
        from .verdict import CANARY_AGGREGATIONS

        aggregation = _as_str(
            value["aggregation"], where, "judge.canary.aggregation"
        )
        if aggregation not in CANARY_AGGREGATIONS:
            raise LaneConfigError(
                f"{where}: 'judge.canary.aggregation' {aggregation!r} is not "
                f"one of {list(CANARY_AGGREGATIONS)}"
            )

    # (B067) Validated on exactly the shape `judge.mutation.budget_per_candidate`
    # already uses one table over -- a non-empty duration string -- so a lane
    # author writes the two per-unit bounds identically.
    budget_per_attempt = value.get("budget_per_attempt")
    if budget_per_attempt is not None:
        if not is_nonempty_str(budget_per_attempt):
            raise LaneConfigError(
                f"{where}: 'judge.canary.budget_per_attempt' must be a "
                f"non-empty string, got {_type_name(budget_per_attempt)}"
            )
        try:
            parse_duration(budget_per_attempt)
        except ValueError as exc:
            raise LaneConfigError(
                f"{where}: 'judge.canary.budget_per_attempt' {exc}"
            ) from exc

    if singular:
        return CanaryConfig(
            mechanism=mechanism,
            target=declared[0],
            budget_per_attempt=budget_per_attempt,
        )
    return CanaryConfig(
        mechanism=mechanism,
        targets=tuple(declared),
        aggregation=aggregation,
        budget_per_attempt=budget_per_attempt,
    )


def _load_canary_target(
    raw: Any,
    *,
    where: str,
    field: str,
    project_root: Path,
    source_root_paths: tuple[Path, ...] | None,
) -> str:
    """ONE declared canary target, validated and normalized (P19/P21/A-152,
    generalised to the plural spelling by B007/A-432).

    *field* is the key the lane author actually wrote -- ``judge.canary.target``
    or ``judge.canary.targets[i]`` -- so every diagnostic below points at
    the declaration it came from rather than at a spelling the lane never
    used. The rules themselves are byte-unchanged from P19's single-target
    loader.
    """
    target = _as_str(raw, where, field)
    if not target:
        raise LaneConfigError(f"{where}: '{field}' is empty")
    candidate = Path(target)
    if candidate.is_absolute():
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} is absolute; it is "
            f"relative to the project root, the same as source_roots"
        )
    raw_path = project_root / candidate
    if raw_path.is_symlink():
        # Checked first, exactly like `_is_unsafe_coverage_artifact`'s own
        # ordering (`runner.py`): `is_symlink` never raises for a
        # non-existent path, unlike a naive existence check that follows
        # the link first.
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} is a symlink; a "
            f"canary target must be a real, ordinary source file"
        )
    resolved = raw_path.resolve()
    roots = source_root_paths or ()
    if not any(resolved.is_relative_to(root) for root in roots):
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} resolves to "
            f"{resolved}, which is not contained beneath any declared "
            f"source root {[str(root) for root in roots]} (via '..' or a "
            f"symlink) -- a canary target must live beneath a declared "
            f"source root"
        )
    if not resolved.is_file():
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} does not exist as "
            f"a file under the project root {project_root} (looked for "
            f"{resolved})"
        )
    # P21/A-152: the declared spelling becomes the NORMALIZED wire spelling
    # here, at the one boundary that reads it, so `CanaryAttempt.target` and
    # `judgment.r3.targets[]` are equal as STRINGS rather than merely as
    # filesystem paths. `./src/p.py` and `src/p.py` name one file; if both
    # spellings could reach the artifact, the equality check that finally
    # makes `judgment.r3.targets` witnessable could be satisfied -- or
    # broken -- by spelling alone. Normalizing at load also means the model
    # never receives a shape its wire grammar would refuse, so a legal lane
    # can never crash a producer.
    if "\\" in target:
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} contains a backslash; "
            f"declare it with forward slashes regardless of platform"
        )
    normalized = PurePosixPath(os.path.normpath(target)).as_posix()
    if normalized == "." or normalized.startswith("../"):
        raise LaneConfigError(
            f"{where}: '{field}' {target!r} does not normalize to "
            f"a path inside the project ({normalized!r})"
        )
    return normalized


def _resolve_source_root(raw: str, where: str, project_root: Path) -> Path:
    """Resolve one declared source root against the PROJECT root (A-049).

    Not the repo root and not the process cwd: the lane file must not need to
    know where it sits inside a monorepo, and a project vendored one level
    deeper must not silently start measuring nothing.

    *project_root* is already fully resolved (:func:`load_lane_file` resolves
    ``assay.toml``'s own path before taking its parent), so the CONTAINMENT
    check below (P15, A-067 finding 9: "a lane can measure a sibling
    project despite the diagnostic claiming containment") compares two
    already-resolved paths: rejecting a raw string that merely
    LOOKS relative (no leading ``/``, no ``..`` visible in *raw* itself) is
    not enough, because ``../sibling`` is exactly such a string, and a
    symlink inside the project root can point anywhere on disk regardless of
    what *raw* spells. ``Path.resolve()`` collapses BOTH ``..`` components
    and symlinks to their real final target, so comparing the two resolved
    paths catches either escape route the same way. File roots additionally
    must be reachable without traversing a symlink: Git diffs name the link
    and its target as different paths, while exact-file selection needs one
    unambiguous tracked spelling.
    """
    if not raw:
        raise LaneConfigError(f"{where}: 'judge.source_roots' contains an empty path")
    candidate = Path(raw)
    if candidate.is_absolute():
        raise LaneConfigError(
            f"{where}: source root {raw!r} is absolute; source_roots are relative "
            f"to the directory containing assay.toml ({project_root})"
        )
    resolved = (project_root / candidate).resolve()
    if not resolved.is_dir() and not resolved.is_file():
        # A-016/A-035: a typo'd root matches no changed file, so the gate
        # returns 0/0 PASS forever. That is a laundering gate, and none of the
        # four existing copies guards it. A regular file is also a valid
        # root; path membership then selects only that exact file.
        raise LaneConfigError(
            f"{where}: source root {raw!r} must name an existing directory or "
            f"regular file under the project root ({project_root}); looked for "
            f"{resolved}"
        )
    if not resolved.is_relative_to(project_root):
        raise LaneConfigError(
            f"{where}: source root {raw!r} resolves to {resolved}, which is "
            f"not contained beneath the project root {project_root} (via "
            f"'..' or a symlink) -- a lane must not be able to measure a "
            f"tree outside the project it declares"
        )
    if resolved.is_file():
        traversed = project_root
        for part in candidate.parts:
            if part == "..":
                traversed = traversed.parent
                continue
            traversed = traversed / part
            if traversed.is_symlink():
                raise LaneConfigError(
                    f"{where}: file source root {raw!r} resolves through a "
                    f"symlink; declare the resolved in-project file path directly"
                )
    return resolved


def _as_str(value: Any, where: str, field: str) -> str:
    if not isinstance(value, str):
        raise LaneConfigError(
            f"{where}: {field!r} must be a string, got {_type_name(value)}"
        )
    return value


def _as_bool(value: Any, where: str, field: str) -> bool:
    if not isinstance(value, bool):
        raise LaneConfigError(
            f"{where}: {field!r} must be a boolean, got {_type_name(value)}"
        )
    return value


def _as_float(value: Any, where: str, field: str) -> float:
    if not is_real(value):
        raise LaneConfigError(
            f"{where}: {field!r} must be a number, got {_type_name(value)}"
        )
    return float(value)


def _as_str_list(value: Any, where: str, field: str) -> list[str]:
    if not isinstance(value, list):
        raise LaneConfigError(
            f"{where}: {field!r} must be an array, got {_type_name(value)}"
        )
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise LaneConfigError(
                f"{where}: {field}[{index}] must be a string, got "
                f"{_type_name(item)}"
            )
    return list(value)


def _as_env_name_list(value: Any, where: str, field: str) -> list[str]:
    """Read an environment-name list with the verdict schema's nonempty rule."""
    names = _as_str_list(value, where, field)
    for index, name in enumerate(names):
        if not name:
            raise LaneConfigError(
                f"{where}: '{field}[{index}]' must be a non-empty string"
            )
    return names


def _load_posix_glob_list(
    value: Any, where: str, field: str
) -> tuple[str, ...]:
    """Load one declared POSIX glob list.

    Patterns are normalized with :class:`PurePosixPath` after rejecting
    ambiguous namespace spellings. The normalized values are matched against
    normalized repository paths by ``fnmatch.fnmatchcase``; no local
    filesystem fact participates. B092's native mutation exclusion and P3's
    project-level dirty policy intentionally share this grammar.
    """
    patterns = _as_str_list(value, where, field)
    normalized: list[str] = []
    for index, pattern in enumerate(patterns):
        item_field = f"{field}[{index}]"
        if not pattern:
            raise LaneConfigError(
                f"{where}: '{item_field}' must be a non-empty string"
            )
        if "\\" in pattern:
            raise LaneConfigError(
                f"{where}: '{item_field}' {pattern!r} must use POSIX separators; "
                f"backslashes are forbidden"
            )
        if "\x00" in pattern:
            raise LaneConfigError(
                f"{where}: '{item_field}' {pattern!r} contains a NUL character"
            )
        candidate = PurePosixPath(pattern)
        if candidate.is_absolute():
            raise LaneConfigError(
                f"{where}: '{item_field}' {pattern!r} must be relative to the "
                f"judged repository root"
            )
        components = pattern.split("/")
        if any(component in {".", ".."} for component in components):
            raise LaneConfigError(
                f"{where}: '{item_field}' {pattern!r} contains a '.' or '..' "
                f"path component"
            )
        normalized_pattern = candidate.as_posix()
        normalized.append(normalized_pattern)
    return tuple(normalized)


def _load_identity_exclude(value: Any, where: str) -> tuple[str, ...]:
    """Load the native-R2 ``identity_exclude`` POSIX glob list (B092)."""
    return _load_posix_glob_list(value, where, "judge.mutation.identity_exclude")


def _as_str_table(value: Any, where: str, field: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise LaneConfigError(
            f"{where}: {field!r} must be a table, got {_type_name(value)}"
        )
    for key, item in value.items():
        if not isinstance(item, str):
            # A-019: `env` is declared-only. Coercing 1 or true into "1"/"true"
            # would be assay inventing the spelling of a value the process will
            # actually see.
            raise LaneConfigError(
                f"{where}: {field}.{key} must be a string, got {_type_name(item)}; "
                f"environment values are strings — quote it"
            )
    return dict(value)
