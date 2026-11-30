"""Execute one declared command (R0), and build the verdict that describes it.

The claim this module exists to defend: **the command that actually ran is
recorded honestly on every terminal path.** assay is not a test runner (§7):
it executes exactly one declared ``argv`` and never discovers, selects,
orders, or retries anything. Flags may be *appended by the caller*, never
*derived* by assay (A-036), and an append the lane did not permit is refused
before the process starts (A-095).

Four functions are the module's real surface, deliberately kept as separate
steps rather than one run-and-build-verdict function (A-094):

* :func:`execute_command` — the R0 step. Resolves what will run (a
  :class:`CommandPlan`), then actually runs it (or refuses to, or fails to),
  and returns a :class:`CommandResult` on every terminal path. This is the
  exact seam P05's :func:`evaluate_r1` is called after, before handing an
  expanded ``claims`` tuple to :func:`assemble_verdict`.
* :func:`build_r0_claim` — the R0 :class:`~assay.verdict.Claim` from a
  :class:`CommandResult`. A one-line pure mapping, kept separate so nothing
  has to reach into :func:`execute_command`'s internals to get it.
* :func:`evaluate_r1` (P05, widened P17) — the R1 step: P02's two
  measurability guards, then P03's ``EMPTY_COVERAGE`` guard, then reading
  and diffing against the resolved base, short-circuiting on the first
  :class:`~assay.errors.AssayError` any of them raises with a matching
  R1 :class:`~assay.verdict.Claim` (A-090, widened by P17 work item 6 to
  every ``AssayError`` this guard sequence can raise, not only the three
  ``NO_MEASUREMENT`` causes — see its own docstring). Like
  :func:`execute_command`, this never raises for a judged outcome; only a
  genuine programmer error (not an ``AssayError`` at all) propagates.
* :func:`assemble_verdict` — final verdict construction (A-023's rollup,
  A-036's transparency fields, A-024's one-claim-per-declared-rigor). Takes
  the *whole* ``claims`` tuple, not just R0's, so a caller appends the R1
  claim to the tuple it passes rather than needing a different function.
  P10 threads *evidence*/*declared_evidence* through the same way (both
  default to empty, so every earlier caller is unaffected); P12 adds one
  more optional parameter, *mutation_claim* (A-119), for the R2 claim
  :func:`assay.mutation.build_mutation_claim` produces — appended to
  *claims* here rather than requiring every caller to remember to fold it
  in by hand. P17 adds *ended* (default ``None``, so every earlier caller
  is unaffected) — see its own docstring.
* :func:`run_lane` (P17) — the real pipeline :mod:`assay.cli` calls: ties
  the four functions above together into one commit-bound operation, plus
  the prerequisite checks (whole-tree cleanliness, coverage-artifact
  safety) none of them owns alone. See its own docstring for the full
  ordering.

**The injectable process/budget boundary** (work item 1): the real
``subprocess`` is :func:`default_process_runner`, the seam's default: a
test-supplied replacement raising ``FileNotFoundError`` (an executable that
cannot be started) or ``subprocess.TimeoutExpired`` (a budget that expired)
proves :func:`execute_command`'s ``EXEC_FAILED``/``BUDGET_EXCEEDED`` mapping
without a real missing binary or a real wall-clock wait — AUTHORING.md §3b.A's
constraint on timing-dependent oracles. The default runner still exists and is
exercised directly (not only mocked away) by the environment-isolation
proof (O2): ``default_process_runner`` passes exactly
:attr:`CommandPlan.env_effective` to ``Popen``; a non-``None`` ``env`` replaces
the parent's environment rather than merging it, so "no ambient leak" is true
by construction, not by convention.

What :func:`execute_command` never does, on purpose: it does not read
``judge`` config, does not parse coverage, does not compute R1-R3.
``NO_MEASUREMENT`` is not a status it can ever return — that outcome is
:func:`evaluate_r1`'s alone to produce, and :func:`execute_command` has no
path that reaches it.

Every rejection here raises :class:`~assay.errors.AssayError` directly; there
is no locally-defined exception type (A-092 — ``errors.py`` is outside this
package's ``scope.touch``).
"""

from __future__ import annotations

import fnmatch
import hashlib
import math
import os
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import tomllib
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import (
    Any,
    Callable,
    cast,
    ContextManager,
    Final,
    Iterable,
    Iterator,
    Literal,
    Mapping,
    Protocol,
    Sequence,
    TextIO,
)

from . import (
    _schedule,
    contention,
    coverage,
    diff,
    git,
    isolation,
    liveness,
    measurability,
    mutation,
    mutation_parsers,
    observer_windows,
    r2_command,
    result_reports,
    safeio,
    scratch_dirs,
    selection_check,
    termination,
    vocabulary,
    workspace as workspace_api,
)
from .adapters.base import HelperInvocation, LanguageAdapter
from .config import (
    MAX_INFRASTRUCTURE_VALUE_BYTES,
    MUTATION_BUDGET_PER_CANDIDATE_AUTO,
    MUTATION_BUDGET_PER_CANDIDATE_NONE,
    IsolationConfig,
    Lane,
    ResultReportConfig,
    parse_duration,
)
from .coverage import derive_branch_capability
from .coverage_parsers.model import CoverageProfile
from .errors import AssayError, LaneConfigError, Outcome, ReasonCode
from .evaluate import (
    # (B074) `_is_test_filename` is imported rather than reproduced: R2's
    # declared-target gate below must split "test by DIRECTORY" from "test by
    # FILENAME" on exactly R1's terms, and two independently written copies
    # of that split are two things that can drift.
    _is_test_filename,
    evaluate_coverage,
    evaluate_targets,
    resolve_coverage_keys,
)
from .failure_summary import first_failing_test
from .guards import is_finite_positive, is_nonempty_str, is_positive_or_inf, is_real
from .mutation_witness import (
    MAX_INTERNAL_MANIFEST_BYTES,
    WITNESS_FD_ENV,
    ReceiptCapture,
    cold_shape_refusal,
    inject_witness_plugin,
    make_attempt_plan,
    receipt_facts,
    supports_sequential_pytest,
    survivor_proof_failure,
    unsupported_hook_diagnostic,
)
from .output import VerdictOutput
from .process_tree import (
    ProcessTreeDescendant,
    ProcessTreeError,
    ProcessTreeEvidence,
    ProcessTreeProcessRunner,
    ProcessTreeSpawnError,
)
from .records import record
from .redaction import redact_passthrough_text as _redact_passthrough_text
from .statement_attribution import attribute_statements
from .verdict import (
    CanaryAttempt,
    CanaryResult,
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
    JudgmentResolved,
    R2BaselineFacts,
    R2Command,
    RefusalDetail,
    SnapshotPolicy,
    UnderlyingOutcome,
    Verdict,
    WorktreeIntegrity,
    claim_carries,
    claim_for,
    iso_utc,
    refusal_detail,
    rollup,
    supported_helper_roles,
)

__all__ = [
    "CommandPlan",
    "CommandResult",
    "LaneDeadline",
    "MonotonicClock",
    "ProcessRunner",
    "ScratchRootFactory",
    "announce_refusal",
    "assemble_verdict",
    "build_r0_claim",
    "default_process_runner",
    "evaluate_r1",
    "execute_plan",
    "execute_command",
    "default_scratch_root",
    "refuse_lane",
    "resolve_command_plan",
    "run_lane",
    "write_verdict",
    # CD18: public for assay_analysis.
    "resolve_declared_base",
]


#: Last higher-rigor stage entered, best effort. It follows the synchronous
#: call stack without widening the shared snapshot engine's API. Cleanup
#: during unwinding can retain the stage that raised first; R2/R3 snapshot
#: materialisation reports `lane command` or the previous unit's last mark.
_LANE_PHASE: ContextVar[str] = ContextVar("assay_lane_phase", default="seed/snapshot")


class ProcessRunner(Protocol):
    """The injectable process boundary. :func:`default_process_runner` is the
    real implementation; a test substitutes a callable with this same shape.
    """

    def __call__(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str],
        cwd: Path,
        #: (B067) ``None`` means "no timeout" -- :mod:`subprocess`' own
        #: spelling for it, and the ONLY way an unbounded lane's child is
        #: launched. Never a large finite stand-in.
        timeout: float | None,
    ) -> subprocess.CompletedProcess[str]: ...


#: The injectable clock. :func:`execute_command` calls this twice (before and
#: after the child runs) to timestamp the claim -- never ``time.sleep`` or an
#: elapsed-time comparison, so a test can supply a fixed sequence of moments
#: instead of waiting on a real one (AUTHORING.md §3b.A).
Clock = Callable[[], datetime]

MonotonicClock = Callable[[], float]


def request_termination() -> bool:
    """Mark this Assay invocation as terminating before its children are killed."""
    was_set = liveness._TERMINATION.is_set()
    liveness._TERMINATION.set()
    return not was_set


def termination_requested() -> bool:
    return liveness._TERMINATION.is_set()


def _reset_termination_for_tests() -> None:
    liveness._reset_live_groups_for_tests()


def _lane_timeout(message: str = "lane termination or deadline expired") -> AssayError:
    return AssayError(
        message,
        outcome=Outcome.BUDGET_EXCEEDED,
        reason_code=ReasonCode.LANE_TIMEOUT,
    )


def campaign_bounded_deadline(
    lane_deadline: "LaneDeadline",
    *,
    expires_at_utc: datetime,
    wall_now: datetime,
    monotonic_now: float,
) -> "LaneDeadline":
    """Convert the persisted UTC expiry to one monotonic bound for this process."""
    for name, value in (("expires_at_utc", expires_at_utc), ("wall_now", wall_now)):
        if (
            value.tzinfo is None
            or value.utcoffset() != timedelta(0)
        ):
            raise ValueError(f"{name} must be timezone-aware UTC")
    if not is_real(monotonic_now) or not math.isfinite(monotonic_now):
        raise ValueError(f"monotonic_now must be a finite real number, got {monotonic_now!r}")
    remaining = (expires_at_utc - wall_now).total_seconds()
    campaign_expires_at = monotonic_now + remaining
    input_expiry_is_nearer = lane_deadline.expires_at < campaign_expires_at
    return LaneDeadline(
        expires_at=min(lane_deadline.expires_at, campaign_expires_at),
        monotonic=lane_deadline.monotonic,
        honors_termination=lane_deadline.honors_termination,
        expiry_scope=(
            lane_deadline.expiry_scope if input_expiry_is_nearer else "lane"
        ),
    )


@record
class LaneDeadline:
    """One lane-wide monotonic deadline; no lower layer chooses a clock.

    **(B067) ``expires_at`` may be ``math.inf``**, and only for a lane that
    declared ``budget = "unbounded"``. :meth:`remaining` then returns
    ``math.inf`` rather than raising, which is the honest answer to "how much
    time is left" and NOT a large finite number pretending to be one. Every
    place that turns a remainder into a real child-process timeout converts
    ``math.inf`` to "no timeout" at its own boundary
    (:func:`execute_plan` here, :func:`assay.git._sample_remaining` and
    :class:`assay.git._P22Deadline` for Git, :func:`assay.isolation.
    _check_timeout` for P22 materialisation) -- an infinity handed straight
    to :mod:`selectors` or :meth:`subprocess.Popen.wait` raises
    ``OverflowError``, so the conversion is load-bearing, not cosmetic.

    An unbounded deadline never raises ``BUDGET_EXCEEDED``/``LANE_TIMEOUT``,
    which is exactly what the lane declared. Liveness for such a lane is the
    CALLER's job, from the progress stream (B064/B065); assay does not watch
    itself.
    """

    expires_at: float
    monotonic: MonotonicClock
    honors_termination: bool = True
    expiry_scope: Literal["lane", "attempt"] = "lane"

    @classmethod
    def start(
        cls, *, budget_seconds: float | None, monotonic: MonotonicClock
    ) -> "LaneDeadline":
        """Start one lane deadline. (B067) *budget_seconds* is ``None`` --
        and only ``None`` -- for ``budget = "unbounded"``; every other
        invalid value is refused exactly as before.
        """
        if budget_seconds is not None and not is_finite_positive(budget_seconds):
            raise ValueError(
                f"budget_seconds must be a positive finite number or None, "
                f"got {budget_seconds!r}"
            )
        started = monotonic()
        if not is_real(started) or not math.isfinite(started):
            raise ValueError(f"monotonic clock returned invalid value {started!r}")
        if budget_seconds is None:
            return cls(expires_at=math.inf, monotonic=monotonic)
        return cls(expires_at=started + float(budget_seconds), monotonic=monotonic)

    @property
    def unbounded(self) -> bool:
        """(B067) Whether this deadline can never expire."""
        return self.expires_at == math.inf

    def tightened(self, seconds: float | None) -> "LaneDeadline":
        """(B067) A deadline for ONE sub-unit: this one, or *seconds* from
        now, whichever is NEARER -- so a numeric lane ``budget`` still wins
        when it is the smaller of the two, and an unbounded lane's unit gets
        exactly its own declared bound.

        ``None`` returns ``self`` unchanged, which is what makes every
        pre-B067 call site (no per-unit bound declared) byte-identical.
        Never widens: a per-unit bound larger than what the lane has left
        does not buy the unit more time.
        """
        if seconds is None:
            return self
        if not is_finite_positive(seconds):
            raise ValueError(
                f"tightened seconds must be a positive finite number or None, "
                f"got {seconds!r}"
            )
        attempt_expires_at = self.monotonic() + float(seconds)
        attempt_is_nearer = attempt_expires_at < self.expires_at
        return type(self)(
            expires_at=min(self.expires_at, attempt_expires_at),
            monotonic=self.monotonic,
            honors_termination=self.honors_termination,
            expiry_scope="attempt" if attempt_is_nearer else self.expiry_scope,
        )

    def remaining(self) -> float:
        if self.honors_termination and termination_requested():
            raise _lane_timeout("Assay termination was requested")
        if self.unbounded:
            # (B067) The one non-finite return, and it is the truth: this
            # lane declared no total bound. Converted to "no timeout" by
            # whichever boundary turns a remainder into a child's timeout.
            return math.inf
        remaining = self.expires_at - self.monotonic()
        if not math.isfinite(remaining) or remaining <= 0:
            raise AssayError(
                (
                    "the per-attempt canary budget expired"
                    if self.expiry_scope == "attempt"
                    else "the lane-wide deadline expired"
                ),
                outcome=Outcome.BUDGET_EXCEEDED,
                reason_code=ReasonCode.LANE_TIMEOUT,
            )
        return remaining

ScratchRootFactory = Callable[[], ContextManager[Path]]


@contextmanager
def default_scratch_root() -> Iterator[Path]:
    """One caller-owned absolute scratch root for the whole higher-rigor lane."""
    with scratch_dirs.OwnedTemporaryDirectory("assay-p23-") as raw:
        yield Path(raw).resolve()


def default_process_runner(
    argv: Sequence[str], *, env: Mapping[str, str], cwd: Path, timeout: float | None
) -> subprocess.CompletedProcess[str]:
    """The real boundary: an actual child process, the seam's default.

    ``env`` REPLACES the child's environment completely -- ``Popen`` never
    merges a non-``None`` ``env`` with the parent's -- which is what
    makes "the child receives exactly lane env plus declared passthrough, and
    no ambient sentinel" true by construction rather than by convention (O2).

    ``errors="replace"`` (B027 round 2 finding N-W2): without it, undecodable
    child output raised an uncaught ``UnicodeDecodeError`` here -- on the
    NORMAL completion path, not the timeout path B027 fixed -- contradicting
    ``_bounded_tail``'s own docstring ("undecodable bytes have already
    become U+FFFD by then") and the claim B027's ``_decode_timeout_stream``
    makes about matching this path's policy. Tolerant decoding here is what
    makes both of those true instead of aspirational.
    """
    receipt_fd = env.get(WITNESS_FD_ENV)
    descriptor_options = (
        {} if receipt_fd is None else {"pass_fds": (int(receipt_fd),)}
    )
    proc = subprocess.Popen(
        list(argv),
        env=dict(env),
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        start_new_session=True,
        **descriptor_options,
    )
    liveness.register_live_group(proc.pid)
    try:
        try:
            stdout, stderr = _wait_child(proc, timeout)
        except subprocess.TimeoutExpired:
            liveness._killpg_group(proc.pid, signal.SIGKILL)
            try:
                proc.wait()
            except Exception:
                pass
            raise
        return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
    finally:
        # A normal leader exit can leave same-group descendants alive. Kill the
        # recorded group before unregistering it; if it is already empty,
        # killpg's ESRCH is an expected best-effort cleanup result.
        liveness._killpg_group(proc.pid, signal.SIGKILL)
        liveness.unregister_live_group(proc.pid)


def _wait_child(
    proc: subprocess.Popen[str], timeout: float | None
) -> tuple[str, str]:
    """The child wait seam, kept separate to pin timeout cleanup behavior."""
    stdout, stderr = proc.communicate(timeout=timeout)
    return stdout, stderr


COMMAND_TAIL_BYTES = 64 * 1024

#: (B245 U5a) The ceilings on a directory artifact (cargo-mutants'
#: ``mutants.out``) assay reads after the command: one member file, the
#: member count, and the aggregate bytes of the whole directory.
DIRECTORY_ARTIFACT_MEMBER_LIMIT = 256 * 1024
DIRECTORY_ARTIFACT_MAX_MEMBERS = vocabulary.MAX_INGESTED_MUTANTS
DIRECTORY_ARTIFACT_MAX_TOTAL_BYTES = 64 * 1024 * 1024

#: (B032/A-322) The ceiling on one `environment_command` preflight probe.
#: A probe answers a yes/no question about the INVOKING environment -- "is
#: this the environment this lane declared?" -- before any repository,
#: snapshot or lane work, so it has no legitimate reason to run long, and a
#: probe that hangs must not be able to spend the lane's whole declared
#: budget before the lane's own command has even started. The effective
#: timeout is `min(this, deadline.remaining())`: the lane budget still wins
#: when it is the smaller of the two.
PROBE_BUDGET_SECONDS = 30.0


def _probe_refusal_terminal(
    probe_result: "CommandResult",
) -> tuple[Outcome, ReasonCode]:
    """The `(outcome, reason_code)` an `environment_command` probe failure
    renders as (B032/A-321).

    `8a2a4731` hardcoded `ERROR`/`BAD_LANE_CONFIG` for every probe failure
    and discarded `execute_plan`'s own classification, so a probe that
    genuinely exhausted its budget -- which `execute_plan` classifies
    correctly as `BUDGET_EXCEEDED`/`LANE_TIMEOUT` -- was recorded as an
    operator config error, exit 2 instead of exit 4. A gate that retries a
    timeout but hard-fails a config error (the estate's own run-gate shape)
    then does exactly the wrong thing on a real timeout.

    A-321's ruling: the timeout is the ONE distinction that must survive.
    Every other probe failure -- a missing binary (`ERROR`/`EXEC_FAILED`), a
    nonzero exit or a signal death (`FAIL`/`COMMAND_FAILED`) -- means the
    same actionable thing to a consumer ("this lane's declared environment is
    not the invoking one; the lane as declared cannot be honoured here"), so
    those keep collapsing into `ERROR`/`BAD_LANE_CONFIG`. What separates them
    is now carried as text on the diagnostics stream
    (:func:`_report_probe_refusal`), not by widening the closed reason-code
    vocabulary (A-138/A-170).
    """
    if probe_result.reason_code is ReasonCode.LANE_TIMEOUT:
        return probe_result.outcome, ReasonCode.LANE_TIMEOUT
    return Outcome.ERROR, ReasonCode.BAD_LANE_CONFIG


def _lane_oserror(exc: OSError, *, phase: str) -> AssayError:
    """Keep the refusal pair; name an fd's path as resolved at REPORT time (an fd closed during unwinding, e.g. by rmtree, reads unresolvable; a reused fd number could name another path)."""
    message = f"{phase}: {exc}"
    if isinstance(exc.filename, int):
        try:
            path = os.readlink(f"/proc/self/fd/{exc.filename}")
        except OSError:
            message += f" (fd {exc.filename}, path unresolvable)"
        else:
            message += f" (fd {exc.filename} -> {path})"
    error = AssayError(
        message,
        outcome=Outcome.ERROR,
        reason_code=ReasonCode.GIT_FAILED,
    )
    error.__cause__ = exc
    return error


def announce_refusal(
    exc: AssayError, *, diagnostics: "TextIO | None"
) -> RefusalDetail | None:
    """(B053/DA-D2 (a)+(b), DA-R1) The ONE emitter for the one line every
    refusal owes a human: ``assay: {outcome}/{reason_code}: {message}``.

    B053's finding was that an :class:`~assay.errors.AssayError`'s *message*
    -- the sentence that says WHICH file, WHICH target, WHICH declaration --
    is discarded the moment the error becomes a refusal
    :class:`~assay.verdict.Claim` or :class:`~assay.verdict.Verdict`: the
    document carries the closed ``(status, reason_code)`` pair and nothing
    else (A-138/A-170 keep it that way), so a consumer reads
    ``ERROR``/``BAD_LANE_CONFIG`` and has to guess.

    **Why one emitter called at every conversion site, and not one ``try``
    at the CLI boundary.** :mod:`assay.cli` never sees most refusals. This
    module converts an ``AssayError`` into a refusal claim or a refusal
    verdict at ~15 places and RETURNS a document; nothing propagates. A
    handler wrapped around the ``run`` command would therefore print for the
    handful of errors that escape and stay silent for exactly the ones B053
    filed. The rejected alternative is recorded as A-409.

    **Exactly once.** The call belongs at the point where the error becomes
    a claim or a verdict, and where one error feeds two claims (an R2
    orchestration fault also refuses R3, :func:`_run_prepared_lane`) it is
    announced at the first of them only.

    *diagnostics* is the stream the caller already threads for
    :func:`_report_probe_refusal` (A-322) and B033's whole-target note --
    :mod:`assay.cli` passes its own ``stderr``, so the CLI gets the line for
    free (half (a)) and a library caller gets it on its own stream without
    stderr (half (b)). ``None`` means the caller asked for no diagnosis and
    is not an error.

    The text is byte-identical to what :mod:`assay.cli` has always printed
    for the errors that DID reach it, which is why both of that module's
    prints are refactored onto this function: two spellings of one line is
    how the two drift apart.

    **(B053/DA-D2 (c), A-428, A-439) It also RETURNS that sentence, bounded**
    -- the :class:`~assay.verdict.RefusalDetail` the conversion site puts on
    the refusal :class:`~assay.verdict.Claim` it is about to build. The
    return value is what makes the wire's ``detail`` a byte COPY rather than
    a second composition: the announced line and the archived document read
    the same ``str(exc)``, in one expression, at one site. A site that builds
    a refusal claim without one has to go out of its way not to have it.

    The detail is returned **whether or not anything was printed**. A caller
    that passed ``diagnostics=None`` asked for no diagnosis on ITS stream; it
    did not ask for a document that cannot say why it refused. ``None`` comes
    back only for an error whose message is empty -- A-428's "no refusal
    produced text".
    """
    if diagnostics is not None:
        print(
            f"assay: {exc.outcome.value}/{exc.reason_code.value}: {exc}",
            file=diagnostics,
        )
    return refusal_detail(str(exc))


def post_command_refusal(
    reason_code: ReasonCode,
    *,
    where: Path,
    recorded_commit: str,
    dirty: tuple[str, ...] = (),
    observed_head: str | None = None,
) -> AssayError:
    """(B053/DA-R8) Compose the sentence the POST-command dirt/HEAD guard owes,
    where the facts are known, for :func:`announce_refusal` to emit.

    **Why this is not the pre-run guard's sentence.** The pre-run guards
    (``runner.py`` direct-R0 and higher-rigor, both announced since DA-R3) say
    "commit or stash, then re-run", and that is the right remedy there: the
    operator left the dirt before the lane started, so the operator can remove
    it. This guard fires AFTER the lane's own command ran on a tree assay had
    already observed clean at ``recorded_commit``. The dirt -- or the new
    commit -- is therefore the COMMAND's, not the operator's, and "commit or
    stash" is a remedy that cannot work: the next run reproduces it. R-1's
    round-1 BLOCKER 1 measured this as the ``DIRTY_TREE`` an operator is least
    able to explain, precisely because they ran it on a tree they knew was
    clean.

    So the sentence blames the command, names the paths (or the two
    revisions), and prescribes the remedy that applies: stop the command
    writing into the working tree, or stop it committing.

    A-175/A-178 are why the guard exists at all: a command that dirties the
    tree makes the measured tree something other than ``recorded_commit``, and
    a command that COMMITS leaves a clean tree while making the verdict's
    commit label untrue.
    """
    if reason_code is ReasonCode.DIRTY_TREE:
        return AssayError(
            f"the lane's own command left {len(dirty)} uncommitted file(s) in "
            f"{where} -- assay observed that tree CLEAN at "
            f"{recorded_commit} immediately before starting the command, so "
            f"this dirt is the command's own output and re-running after a "
            f"commit or a stash reproduces it. Point the command's output at "
            f"the artifact path the lane declares (assay reserves it for "
            f"exactly this), or at a gitignored path, so what assay measured "
            f"stays the commit it judges. Affected: {', '.join(dirty)}",
            outcome=Outcome.NO_MEASUREMENT,
            reason_code=ReasonCode.DIRTY_TREE,
        )
    return AssayError(
        f"the lane's own command moved HEAD in {where} from "
        f"{recorded_commit} to {observed_head} -- assay judges the commit it "
        f"resolved BEFORE the command ran, never one the command created "
        f"while it ran, so the verdict would name a commit that is no longer "
        f"what this repository is at. Remove the commit step from the lane's "
        f"command.",
        outcome=Outcome.NO_MEASUREMENT,
        reason_code=ReasonCode.HEAD_CHANGED,
    )


def _announce_contradictory_branch_records(
    profile: CoverageProfile, *, diagnostics: "TextIO | None"
) -> None:
    """(B054/A-410) Name every file whose coverage record contradicts itself
    about its own branch arcs — "never silently", in DA-D3's own words.

    The parser isolates such a record instead of refusing the whole artifact
    (see :func:`assay.coverage_parsers.coverage_istanbul_json._contradictory_branch_lines`),
    and :mod:`assay.evaluate` refuses by name if the file turns out to be in
    the judged set. The file that is NOT judged is the one this function
    exists for: it is skipped, its arc data is incomplete, and without a line
    here that would be invisible.

    **Why every such file and not only the skipped ones.** "Skipped" means
    "no line in the judged set", and the judged set is resolved inside
    :mod:`assay.evaluate` against the diff, source roots, globs and test-path
    rules — asking for it here would mean re-deriving that join, which
    A-385/A-367 rule against, or threading a stream into a module that is
    deliberately pure. Naming every defective record is a superset of what
    DA-D3 requires and invents nothing: a judged one is named here AND
    refused by name, which is one line more, never one fact less.
    """
    if diagnostics is None:
        return
    for path in sorted(profile.files):
        lines = profile.files[path].contradictory_branch_lines
        if not lines:
            continue
        print(
            f"assay: coverage record for {path!r} contradicts itself at "
            f"line(s) {sorted(lines)}: a branch arc is recorded on a line "
            f"the same record does not classify as executed or missing. "
            f"Those arcs were dropped. This file's branch data is "
            f"incomplete; if this lane judges it, the lane refuses rather "
            f"than report a number over it.",
            file=diagnostics,
        )


def _report_probe_refusal(
    lane: Lane,
    probe_result: "CommandResult",
    *,
    status: Outcome,
    reason_code: ReasonCode,
    diagnostics: "TextIO | None",
    probe_timeout: float = PROBE_BUDGET_SECONDS,
) -> RefusalDetail | None:
    """B010's own stated deliverable, finally shipped (B032/A-322).

    B010 asked, verbatim, for a refusal that says "this lane's declared
    environment does not match the invoking one; run via `<declared
    wrapper>`" *instead of surfacing the suite's raw traceback*. What
    `8a2a4731` shipped wrote **0 bytes** to stderr and emitted a generic
    `BAD_LANE_CONFIG` whose `argv_effective` named the LANE's command --
    which never executed -- so a consumer got neither the raw error B010
    complained about nor the clear message B010 asked for.

    The verdict's MACHINE-READABLE surface stays exactly as closed as it was:
    the ``(status, reason_code)`` pair is still the only thing a consumer may
    branch on (A-138/A-170), and no code reads this sentence back.

    **(B053/DA-D2(c), A-428, A-439) The sentence is now also RETURNED**, so
    the caller can put it on the refusal claim it is about to build as
    ``claim.detail``. That is not a widening of the closed vocabulary: it is
    the same diagnosis this function has always written to the stream,
    declared-not-verified, carried in the artifact for the consumer that
    archives the document and no longer has the stream.

    It is composed and returned **even when *diagnostics* is ``None``**. A
    caller that wants no line on its stream still wants a document that says
    why it refused, and the early return this function used to take made the
    two inseparable.
    """
    wrapper = shlex.join(lane.environment_command or ())
    if reason_code is ReasonCode.LANE_TIMEOUT:
        # NOT B010's message: a probe that never finished proved nothing
        # about the environment either way, so claiming a mismatch would be
        # an invented fact. The lane's own command still never started.
        #
        # The window actually enforced is `min(PROBE_BUDGET_SECONDS,
        # deadline.remaining())` (B032/A-322's `probe_timeout`, passed in by
        # the caller) -- when the lane's own remaining budget is the
        # tighter bound, hardcoding the fixed 30s cap here would be a false
        # claim about which bound actually fired (round-2 review finding).
        cause = (
            f"its declared environment_command did not finish within its "
            f"{probe_timeout:g}s preflight window (the lesser of the "
            f"{PROBE_BUDGET_SECONDS:g}s probe cap and the lane's remaining "
            f"budget), so the lane's own command never started"
        )
    else:
        # (A-439) Named `cause_detail`, not `detail`: `detail` now means one
        # specific thing in this module -- the bounded copy of a refusal's
        # whole sentence -- and a second meaning for the same word inside the
        # function that produces one is how a later reader wires up the wrong
        # value.
        cause_detail = {
            ReasonCode.EXEC_FAILED: "the probe command could not be executed",
            ReasonCode.COMMAND_FAILED: (
                f"the probe exited {probe_result.returncode}"
                if probe_result.returncode is not None
                else "the probe was killed before it could exit"
            ),
        }.get(probe_result.reason_code, "the probe did not pass")
        cause = (
            f"its declared environment does not match the invoking one "
            f"({cause_detail}), so the lane's own command never started"
        )
    # (B053/DA-R8, SF-3) Through the ONE emitter, not a second spelling of
    # its format string. The two were byte-compatible, which is exactly how
    # two spellings of one line drift apart -- `announce_refusal`'s own
    # docstring names that hazard as the reason `cli.py`'s prints were
    # refactored onto it, and this print predated that pass.
    detail = announce_refusal(
        AssayError(
            f"lane {lane.name!r}: {cause}. "
            f"Run via the declared wrapper: {wrapper}",
            outcome=status,
            reason_code=reason_code,
        ),
        diagnostics=diagnostics,
    )
    # The probe's own output stays as INDENTED context lines below the one
    # line, never folded into it: B033's whole-target site already uses this
    # shape, and a tail inside the emitter's message would break the
    # one-refusal-one-line contract the counting tests assert. It stays out
    # of `detail` for the same reason (A-439): the wire carries the ONE
    # line's message, never the context lines under it.
    if diagnostics is not None:
        passthrough_values = tuple(
            probe_result.plan.env_effective[name]
            for name in probe_result.plan.env_passthrough
            if name in probe_result.plan.env_effective
        )
        for label, tail in (
            ("stderr", probe_result.stderr_tail),
            ("stdout", probe_result.stdout_tail),
        ):
            if tail:
                safe_tail = _redact_passthrough_text(tail, passthrough_values)
                print(f"  probe {label}: {safe_tail.rstrip()}", file=diagnostics)
    return detail


def _decode_timeout_stream(raw: str | bytes | None) -> str | None:
    """(B027) `subprocess.TimeoutExpired.stdout`/`.stderr` are `bytes`, even
    under `text=True` -- the one path CPython does not text-decode for us.
    Tolerant decode (never raises on undecodable bytes), matching the
    replacement-character policy `_bounded_tail`'s own docstring already
    describes for the normal completion path, so a hung mutant's tail reads
    the same way a completed one's does.
    """
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return raw


def _bounded_tail(
    raw: str | None,
    *,
    sensitive_values: Sequence[str] = (),
    limit: int = COMMAND_TAIL_BYTES,
) -> tuple[str, int]:
    """Redact exact sensitive values, then keep the final *limit* bytes.

    The input is decoded by ``subprocess`` under ``text=True``, so the byte
    count is measured on its UTF-8 encoding: the same currency as the
    process's output and the artifact's stated bound. Undecodable child bytes
    have already become U+FFFD at that boundary; re-encoding them preserves
    the replacement character without inventing a second decode policy.
    Redaction happens before truncation because a secret can cross the tail
    boundary: masking only the retained suffix would then miss the complete
    value and expose its remaining characters.
    """
    if raw is None or raw == "":
        return "", 0
    safe = _redact_passthrough_text(raw, sensitive_values)
    encoded = safe.encode("utf-8")
    if len(encoded) <= limit:
        return safe, 0
    cutoff = len(encoded) - limit
    while cutoff < len(encoded) and (encoded[cutoff] & 0xC0) == 0x80:
        cutoff += 1
    return encoded[cutoff:].decode("utf-8"), cutoff


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@record
class ChangedDiffHandoff:
    """(B245 U5b, D7) The produced ``git diff`` patch handed to a foreign
    mutation tool through the ``{assay.changed_diff}`` argv placeholder.

    *path* is a file outside the snapshot tree (in the lane's scratch root)
    that exists only for the lifetime of the lane; it is substituted into the
    argv at the process boundary alone (:func:`materialize_argv`) and never
    appears in the verdict. The reproducible facts are the other five fields,
    which become ``judgment.r2.changed_diff``.
    """

    path: Path
    sha256: str
    size: int
    base_rev: str
    head_rev: str
    #: ``.`` at the git top, else the cargo workspace root relative to it.
    relative_to: str


@record
class CommandPlan:
    """What WILL run, resolved before anything executes.

    ``argv_effective`` is always ``argv_declared + argv_appended`` -- even on
    a path where the append is later refused -- because :class:`~assay.verdict.Verdict`
    itself enforces that equality (A-036); recording the attempted effective
    argv is what lets a consumer see *what was asked for*, not only what ran.
    """

    argv_declared: tuple[str, ...]
    argv_appended: tuple[str, ...]
    argv_effective: tuple[str, ...]
    #: (B091/RW-36) `None` -- and only `None` -- means "all of `argv_appended`
    #: requires `allow_argv_append` consent (A-095)", which is byte-identical
    #: to every pre-RW-36 `CommandPlan` and to every plan `assay.liveness`
    #: never touches. `assay.liveness.inject_liveness_plugin` is the ONLY
    #: function that ever sets this explicitly, to the value `argv_appended`
    #: held BEFORE it added its own unconditional infrastructure tokens --
    #: so `execute_plan`'s refusal check keeps testing only what the CLI's
    #: own `--` passthrough contributed, and liveness's own append (gated by
    #: `judge.mutation.liveness`, never by lane consent) is not caught by a
    #: gate whose entire meaning is "the lane permitted THIS".
    cli_argv_appended: tuple[str, ...] | None = None
    #: exactly ``lane.env``, verbatim (A-019: declared-only).
    env_declared: Mapping[str, str]
    #: ``env_declared`` plus whichever ``env_passthrough`` names were actually
    #: present in the passthrough source. Nothing else -- no ambient merge.
    env_effective: Mapping[str, str]
    env_passthrough: tuple[str, ...]
    allow_argv_append: bool
    #: (B067) ``None`` -- and only ``None`` -- when the lane declared
    #: ``budget = "unbounded"``; :func:`execute_command` turns it into
    #: ``math.inf`` at the one place it is used as a timeout.
    budget_seconds: float | None
    project_prefix: PurePosixPath | None
    #: (B043, schema v9) the lane's declared ``cwd``, verbatim, or ``None``.
    #:
    #: **This field is why the four execution sites cannot disagree.** B043's
    #: contract says the lane command, every R2 candidate re-execution and
    #: every R3 canary run must use the SAME resolved working directory; the
    #: obvious implementation -- teaching each of those four call sites to
    #: join `lane.cwd` onto its own root -- is four places to get it right
    #: and four places for a later edit to get it wrong. Carrying the
    #: declaration on the PLAN instead means :func:`execute_plan` does the
    #: join exactly once, and every executor that runs a lane's command
    #: already goes through :func:`execute_plan`.
    #:
    #: A plan built by hand rather than by :func:`resolve_command_plan`
    #: leaves this ``None`` and is therefore NOT re-rooted -- which is
    #: precisely the behaviour the ``environment_command`` probe needs
    #: (B010: it probes the INVOKING environment, and is not the lane
    #: command), and it gets that behaviour by construction rather than by
    #: remembering to opt out.
    cwd_declared: str | None = None
    infrastructure_identity_names: tuple[str, ...] = ()
    infrastructure_identity_opt_outs: tuple[str, ...] = ()
    #: (B577) The resolved environment before assay adds run-local plugin
    #: paths. Child execution keeps ``env_effective``; judge identity uses
    #: this snapshot for ``PYTHONPATH`` only when its recorded insertions
    #: exactly reproduce the current effective value.
    pre_injection_env_effective: Mapping[str, str] | None = None
    #: Exact assay-owned path entries prepended to PYTHONPATH, in their
    #: current left-to-right order. Identity may use the pre-injection value
    #: only after reproducing this complete prefix against ``env_effective``.
    assay_pythonpath_insertions: tuple[str, ...] = ()
    #: (B245 U5b) The changed-lines diff the ``{assay.changed_diff}``
    #: placeholder in ``argv_declared`` resolves to; ``None`` on every plan
    #: but the ingested cargo-mutants baseline's.
    changed_diff: ChangedDiffHandoff | None = None


def materialize_argv(plan: CommandPlan) -> tuple[str, ...]:
    """(B245 U5b) ``plan.argv_effective`` as the process boundary receives it.

    The ``{assay.changed_diff}`` placeholder is replaced by the handoff file's
    path; the plan and the verdict keep the placeholder. Refused as
    ``BAD_LANE_CONFIG`` -- the literal must never reach a process -- when the
    plan holds the placeholder with no handoff or more than once (a CLI
    ``--`` append of it lands here: the handoff exists only when the lane
    declared the placeholder, so the append is always a second occurrence).
    """
    indices = [
        index
        for index, token in enumerate(plan.argv_effective)
        if token == vocabulary.ARGV_PLACEHOLDER_CHANGED_DIFF
    ]
    if not indices:
        return plan.argv_effective
    if plan.changed_diff is None or len(indices) != 1:
        raise AssayError(
            f"argv holds '{vocabulary.ARGV_PLACEHOLDER_CHANGED_DIFF}' but it "
            "cannot be resolved: it must appear exactly once and the "
            "changed-lines diff must have been produced (the diff is produced "
            "only for a lane that declares the placeholder, so a "
            "CLI-appended second one is refused as a repeat)",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    argv = list(plan.argv_effective)
    argv[indices[0]] = str(plan.changed_diff.path)
    return tuple(argv)


def _plan_passthrough_values(plan: CommandPlan) -> tuple[str, ...]:
    """Present raw values explicitly allowed through by *plan*."""
    return tuple(
        plan.env_effective[name]
        for name in plan.env_passthrough
        if name in plan.env_effective
    )


@record
class CommandResult:
    """The real outcome of the R0 step -- append rejected, executable
    missing, budget exceeded, command failed, or command passed. Exactly what
    A-094 requires as separable output: everything final verdict assembly
    needs to build the R0 claim and the transparency fields, with nothing
    about R1 evaluation baked in.
    """

    plan: CommandPlan
    #: PASS, FAIL, ERROR or BUDGET_EXCEEDED for :func:`execute_command`'s
    #: own output -- never NO_MEASUREMENT or INCONCLUSIVE, those are not
    #: R0-producible outcomes in this package. :func:`run_lane` (P17) MAY
    #: construct a :class:`CommandResult` with ``ERROR`` or
    #: ``NO_MEASUREMENT`` directly, WITHOUT calling
    #: :func:`execute_command` at all, to represent "a prerequisite failed
    #: and the command never launched" (work items 3/5) -- the plan and
    #: timing still need somewhere honest to live, and this is that
    #: somewhere; :func:`build_r0_claim` is never called on one of these
    #: (:func:`run_lane` builds the refusal claims by hand instead), so no
    #: caller reads this field back out as if it were R0's own judgement.
    outcome: Outcome
    reason_code: ReasonCode | None
    #: ``None`` when the process never started (append refused, exec failed,
    #: or the budget expired before it returned).
    returncode: int | None
    #: B014: bounded final output retained for every non-PASS terminal. A
    #: process that never started has no tail; a PASS omits evidence it does
    #: not need unless a caller explicitly supplies one.
    stdout_tail: str | None = None
    stderr_tail: str | None = None
    stdout_dropped_bytes: int = 0
    stderr_dropped_bytes: int = 0
    started: str
    ended: str
    #: Native R2 liveness time-series, populated only when the pressure-aware
    #: candidate watchdog terminates this command. It is carried to the
    #: per-candidate mutation artifacts, never used as a functional verdict.
    liveness_resource_evidence: Mapping[str, Any] | None = None
    #: Native R2 process-tree cleanup proof. A command that leaves adopted
    #: descendants is recorded as crashed even when its leader returned 0/1.
    process_tree_evidence: Mapping[str, Any] | None = None
    #: B171: the completed command result beneath a process cleanup failure.
    underlying_outcome: UnderlyingOutcome | None = None
    #: Private gate-time observation around the command. It is not serialized
    #: into the verdict; progress telemetry and termination classification
    #: consume it while the command result is in memory.
    observation: contention.ContentionObservation | None = None
    #: Shared termination classification, populated for R0 baseline runs.
    termination: termination.Termination | None = None
    #: Whether a complete structured report supplied the command outcome.
    decided_by_report: bool = False


def resolve_command_plan(
    lane: Lane,
    *,
    argv_append: Sequence[str] = (),
    passthrough_source: Mapping[str, str] | None = None,
    project_prefix: PurePosixPath | None = None,
    infrastructure_source: Path | None = None,
    infrastructure_environment: Mapping[str, str] | None = None,
) -> CommandPlan:
    """Resolve what will run. Never launches anything.

    *passthrough_source* is the ambient environment to read the effective
    allowlist FROM -- ``os.environ`` by default, but injectable so a test
    proves "no ambient leak" without mutating real process-global state
    (AUTHORING.md §3b.B). Only names in the explicit project/lane
    ``env_passthrough`` policy AND present in the source are carried into
    ``env_effective``; everything else in the source is invisible to the child,
    matching A-019's "declared-only" env contract.

    **B013:** when *lane* declares ``infrastructure``, those facts are resolved
    HERE, in the invoking process, before any snapshot or command exists.
    ``required-env`` reads only *infrastructure_environment*, and ``derived``
    reads only the rendered TOML at *infrastructure_source*. Missing, empty, or
    malformed values refuse with the named fact; resolution never reads inside
    a snapshot and never invents a default.
    """
    source = os.environ if passthrough_source is None else passthrough_source
    env_effective: dict[str, str] = dict(lane.env)
    if lane.infrastructure:
        has_derived = any(
            declaration.startswith("derived:")
            for declaration in lane.infrastructure.values()
        )
        if has_derived and infrastructure_source is None:
            raise AssayError(
                "lane declares a derived infrastructure fact but no "
                "infrastructure_source was supplied to resolve it against",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        for name, declaration in lane.infrastructure.items():
            source_name, separator, expression = declaration.partition(":")
            if not separator or source_name not in ("required-env", "derived"):
                raise AssayError(
                    f"infrastructure fact {name!r} has invalid declaration {declaration!r}",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
            if source_name == "required-env":
                ambient = (
                    os.environ
                    if infrastructure_environment is None
                    else infrastructure_environment
                )
                value = ambient.get(expression)
                if value is None or not value:
                    raise AssayError(
                        f"infrastructure fact {name!r} requires non-empty "
                        f"environment variable {expression!r}",
                        outcome=Outcome.ERROR,
                        reason_code=ReasonCode.BAD_LANE_CONFIG,
                    )
            else:
                assert source_name == "derived"
                path = infrastructure_source
                try:
                    with path.open("rb") as stream:
                        document = tomllib.load(stream)
                except (OSError, tomllib.TOMLDecodeError) as exc:
                    raise AssayError(
                        f"infrastructure fact {name!r} could not read rendered CIU state "
                        f"{path}: {exc}",
                        outcome=Outcome.ERROR,
                        reason_code=ReasonCode.BAD_LANE_CONFIG,
                    ) from exc
                node: Any = document
                for part in expression.split("."):
                    if not isinstance(node, Mapping) or part not in node:
                        node = None
                        break
                    node = node[part]
                if not is_nonempty_str(node):
                    raise AssayError(
                        f"infrastructure fact {name!r} derived {expression!r} is absent, "
                        f"not a string, or empty",
                        outcome=Outcome.ERROR,
                        reason_code=ReasonCode.BAD_LANE_CONFIG,
                    )
                value = node
            if len(value.encode("utf-8")) > MAX_INFRASTRUCTURE_VALUE_BYTES:
                # (B022 item 4) a resolved value this large would otherwise
                # fail late and opaquely at `E2BIG` on exec, or silently
                # inflate every child process's environment.
                raise AssayError(
                    f"infrastructure fact {name!r} resolved to a value of "
                    f"{len(value.encode('utf-8'))} bytes, exceeding the "
                    f"{MAX_INFRASTRUCTURE_VALUE_BYTES}-byte bound",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
            env_effective[name] = value
    for name in lane.effective_env_passthrough:
        if name not in source:
            continue
        if name in env_effective:
            # (B022) `config.py` already refuses an `env_passthrough` name
            # that collides with a declared `infrastructure` fact at LOAD
            # time -- this can only fire if that loader check is ever
            # weakened, but the runtime had no defence of its own: an
            # unconditional overwrite here would let a passthrough value
            # silently win over an infrastructure-injected one, the exact
            # opposite of A-293's "every injected fact has exactly one
            # owner". Refuse loudly instead of silently overwriting.
            raise AssayError(
                f"env_passthrough name {name!r} collides with a declared "
                f"infrastructure fact of the same name",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        env_effective[name] = source[name]
    argv_declared = tuple(lane.argv)
    argv_appended = tuple(argv_append)
    return CommandPlan(
        argv_declared=argv_declared,
        argv_appended=argv_appended,
        argv_effective=argv_declared + argv_appended,
        env_declared=lane.env,
        env_effective=MappingProxyType(env_effective),
        env_passthrough=lane.effective_env_passthrough,
        allow_argv_append=lane.allow_argv_append,
        budget_seconds=lane.budget_seconds,
        project_prefix=project_prefix,
        cwd_declared=lane.cwd,
        pre_injection_env_effective=MappingProxyType(dict(env_effective)),
        infrastructure_identity_names=tuple(lane.infrastructure or ()),
        infrastructure_identity_opt_outs=tuple(lane.infrastructure_identity_opt_outs),
    )


def resolve_run_cwd(root: Path, plan: CommandPlan) -> Path:
    """(B043) The directory *plan* actually runs in, given the project *root*
    it was handed.

    The ONE join, called from :func:`execute_plan` alone. ``cwd_declared``'s
    grammar (:func:`assay.config._load_lane_cwd`) already refuses ``..``, a
    leading ``/`` and every ``.``/``.git`` component, so this cannot escape
    *root* -- the containment is a property of the accepted spelling, not of
    a check repeated here.
    """
    if plan.cwd_declared is None:
        return root
    return root / plan.cwd_declared


#: (B064) The default and the floor for ``--progress-heartbeat``. The floor
#: exists because a misconfigured sub-second interval turns a diagnostic
#: file into a flood -- an hour-long lane at 1s writes 3,600 records that say
#: nothing a 60s tick does not.
PROGRESS_HEARTBEAT_DEFAULT_SECONDS = 60.0
PROGRESS_HEARTBEAT_FLOOR_SECONDS = 5.0


@contextmanager
def _command_heartbeat(
    progress: "mutation.ProgressStream | None",
    *,
    interval_seconds: float | None,
    phase: str,
    monotonic: MonotonicClock = time.monotonic,
) -> Iterator[None]:
    """(B064) Tick ``command_running`` on a fixed interval while the lane's
    own command runs, and stop the instant it returns.

    **A pure time-based tick.** It never reads the child's stdout/stderr,
    counts its bytes, or knows anything about the tool being run: a
    per-language "live test progress" adapter is B073, a deliberately
    separate and much larger item, and building any part of it here would
    put runner-awareness in the one place that must stay runner-agnostic.
    Stall detection is likewise NOT here and never will be -- that is the
    CALLER's job (run-gate RG-36), computed from this stream.

    Started only where a stream was EXPLICITLY handed in, which in practice
    means the lane's own baseline/direct command. It is deliberately not
    inside :func:`execute_plan`: ``mutation._execute_mutation_jobs`` calls
    that once per mutant, *jobs*-way concurrent, so an unconditional
    heartbeat there would run N threads writing N interleaved ticks about
    work the per-candidate records already describe one line at a time.

    A write failure stops the heartbeat and nothing else. A diagnostic tick
    that could kill a measured lane would be worse than no tick at all, so
    the thread swallows its own error and retires; the lane's real writes
    still refuse loudly through :func:`~assay.mutation.progress_writer`.
    """
    if progress is None or interval_seconds is None:
        yield
        return
    stop = threading.Event()
    started = monotonic()

    def _tick() -> None:
        while not stop.wait(interval_seconds):
            try:
                progress.emit(
                    {
                        "event": "command_running",
                        "phase": phase,
                        # (B064's named collision, resolved) `elapsed_s` is
                        # run-relative on EVERY record, added centrally by
                        # `ProgressStream`. The heartbeat's own question --
                        # "how long has THIS command been running" -- is a
                        # different quantity and gets a different name.
                        "command_elapsed_s": round(monotonic() - started, 3),
                    }
                )
            except Exception:
                return

    thread = threading.Thread(
        target=_tick, name="assay-progress-heartbeat", daemon=True
    )
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=PROGRESS_HEARTBEAT_FLOOR_SECONDS)


def _reserve_result_report(
    run_cwd: Path,
    result_report: ResultReportConfig | None,
    *,
    create_missing_parents: bool = False,
) -> safeio.OutputReservation | None:
    """Reserve and ARM the lane's declared result report, or return ``None``.

    (B078) Reservation is what makes *"the file I read after the command is
    the file THIS command wrote"* true by construction rather than by hope --
    :mod:`assay.safeio`'s own contract, and the identical reasoning B046
    already applies to the ingested mutation report one function over: without
    it, a report left behind by an earlier run (or committed into the
    repository) satisfies the declared path and gets judged as evidence of a
    run that never happened. That hole matters more here than anywhere else in
    assay, because the exact failure this design exists to survive -- a
    process that dies before finalising results -- is also the one that leaves
    the PREVIOUS run's report sitting at the declared path.

    **Every failure returns ``None``, deliberately.** A missing parent
    directory (the ordinary first-run state: the runner has not created its
    own output directory yet), a symlink where the report should be, a
    permission error -- none of them is an assay ERROR terminal. Each means
    "there is no report this run can trust", which lands on A-073's exit-code
    rule, and that fallback can only ever cost a PASS, never grant one. The
    asymmetry is the safety property: this function's failure modes are all in
    the strict direction.

    *create_missing_parents* is threaded straight to
    :func:`assay.safeio.reserve_output`'s own identically-named,
    identically-defaulted parameter, and B006(b)'s contract for it holds
    unchanged: only a caller that KNOWS it owns an ephemeral, assay-managed
    snapshot may pass ``True``. The snapshot baseline unit is such a caller
    (and passes it, because a tracked-only checkout never contains an
    untracked output directory); the direct R0 path measures the consumer's
    LIVE tree and therefore keeps ``False`` -- assay does not create
    directories in a tree it does not own.
    """
    if result_report is None:
        return None
    try:
        reservation = safeio.reserve_output(
            run_cwd,
            result_report.path,
            limit=result_reports.MAX_RESULT_REPORT_BYTES,
            create_missing_parents=create_missing_parents,
        )
    except (AssayError, OSError):
        return None
    try:
        reservation.arm()
    except (AssayError, OSError):
        reservation.close()
        return None
    return reservation


def _consume_result_report(
    reservation: safeio.OutputReservation | None,
    result_report: ResultReportConfig | None,
) -> result_reports.ReportSummary | None:
    """The verified-complete report the lane's command just wrote, or ``None``.

    (B078/SR-2) ``None`` covers every shape of "no usable report": the file
    was never written (:meth:`~assay.safeio.OutputReservation.consume` returns
    ``None``), the write was truncated mid-flush, the document is the wrong
    shape, it carries no completion marker, or it reports zero tests. All of
    them are the SAME answer to R0 -- fall back to A-073 -- and collapsing
    them here is what keeps the caller's three-way branch three-way instead of
    seven-way.

    A report is only ever evidence FOR a determination; its absence is never
    evidence against one, because "the file wasn't written" is exactly the
    signature of the genuine crash A-073 must keep failing loudly on.
    """
    if reservation is None or result_report is None:
        return None
    try:
        raw = reservation.consume()
    except (AssayError, OSError):
        return None
    if raw is None:
        return None
    try:
        return result_reports.read_verified(result_report.format, raw)
    except result_reports.ReportUnusable:
        return None


@record
class _DirectoryNotConsumed:
    """The run ended before the reservation was read (timeout, process error).

    Never the zero-mutant marker: nothing was observed.
    """


@record
class _DirectoryAbsent:
    """The tool wrote nothing at the declared child (the zero-mutant shape
    only after a COMPLETED run whose R0 was a PASS by exit code)."""


@record
class _DirectoryRefused:
    """The reservation refused the artifact; *error* is what it raised."""

    error: AssayError


@record
class _DirectoryPresent:
    """The artifact was read. *summary* is the verified R0 summary, or ``None``
    when the report was unusable, in which case *unusable* says why."""

    artifact: safeio.DirectoryArtifact
    summary: result_reports.ReportSummary | None
    unusable: str | None


_DirectoryReportState = (
    _DirectoryNotConsumed | _DirectoryAbsent | _DirectoryRefused | _DirectoryPresent
)


def _directory_report_error(
    state: "_DirectoryReportState", artifact: str | None
) -> AssayError | None:
    """(B245 U5a) The R2 refusal a directory artifact's stored state carries,
    or ``None`` when the artifact was read and its report is usable.

    ``Refused`` is the reservation's own refusal, and an unusable report whose
    R0 summary fell back to the exit code is ``ERROR``/``UNREADABLE_ARTIFACT``.
    ``Absent`` is also ``ERROR``/``UNREADABLE_ARTIFACT`` (as for the file
    kind, B555): a payload-free ``NO_MEASUREMENT``/``EMPTY_COVERAGE`` claim beside a
    PASS R0 is rejected by ``verify``, and ``verify`` accepts this refusal.
    The caller (U5c) overrides this refusal for the one zero-mutant shape --
    a PASSED R0 on a changed_lines lane that was handed the placeholder diff
    -- and synthesises ``INCONCLUSIVE``/``NO_MUTANTS`` instead; every other
    absent report stays this refusal. ``NotConsumed`` is an error and never
    the zero-mutant marker: nothing was observed.
    """
    if isinstance(state, _DirectoryRefused):
        return state.error
    if isinstance(state, _DirectoryAbsent):
        return AssayError(
            f"the lane declared judge.mutation.artifact {artifact!r} but the "
            f"cargo-mutants run produced no outcomes.json. An ingested R2 "
            f"lane's whole evidence IS that artifact, so there is nothing to "
            f"judge. Only a changed_lines lane handed the diff placeholder "
            f"may read a missing report as zero mutants; this run fails "
            f"closed rather than reporting a silent green.",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        )
    if isinstance(state, _DirectoryNotConsumed):
        return AssayError(
            f"the directory artifact {artifact!r} was never read: the run "
            f"ended before the command's result was consumed, so nothing was "
            f"observed and no mutation verdict can be derived from it",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
        )
    if state.unusable is not None:
        return AssayError(
            f"the directory artifact {artifact!r} holds an unusable report: "
            f"{state.unusable}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        )
    return None


class _DirectoryReportHandle:
    """(B245 U5a) One armed directory-artifact reservation and the four-state
    value its single consumption produced.

    ``execute_plan`` swallows every refusal and returns early on a timeout, so
    a bare "consumed is None" would conflate absent, refused and never
    consumed. This handle consumes AT MOST ONCE, stores which of the four it
    was, and keeps it reachable for the post-run reader. R0 only ever sees the
    summary: ``None`` (absent, refused, unusable) is B078's exit-code fallback,
    and R2 carries the reason.
    """

    def __init__(self, reservation: safeio.DirectoryArtifactReservation) -> None:
        self._reservation = reservation
        self._state: _DirectoryReportState = _DirectoryNotConsumed()

    @property
    def state(self) -> _DirectoryReportState:
        return self._state

    @property
    def summary(self) -> result_reports.ReportSummary | None:
        state = self._state
        return state.summary if isinstance(state, _DirectoryPresent) else None

    def consume_once(
        self,
        *,
        members: Callable[[bytes], Sequence[str]],
        result_report_format: str,
        started_at: datetime,
        ended_at: datetime,
    ) -> _DirectoryReportState:
        """Consume the reservation the first time only; later calls return the
        stored state unchanged (the reservation raises on a second consume)."""
        if not isinstance(self._state, _DirectoryNotConsumed):
            return self._state
        # `members` (diff_paths) and the report read both go through the
        # parser's one-entry `load_document` memo, which must not outlive this
        # consumption on ANY path (a refusal after `diff_paths` ran included).
        try:
            try:
                consumed = self._reservation.consume(members=members)
            except AssayError as exc:
                self._state = _DirectoryRefused(error=exc)
                return self._state
            if consumed is safeio.ABSENT:
                self._state = _DirectoryAbsent()
                return self._state
            summary: result_reports.ReportSummary | None = None
            unusable: str | None
            try:
                # Built inside the guard: a backward wall-clock step makes the
                # window invalid, and an unusable window is an unusable report
                # (fail closed: the exit code then decides R0, R2 refuses).
                window = result_reports.cargo_mutants_outcomes.ReportWindow(
                    started=started_at, ended=ended_at
                )
            except ValueError as exc:
                unusable = f"the command's wall-clock window is invalid: {exc}"
            else:
                try:
                    summary = result_reports.read_verified(
                        result_report_format, consumed.report, context=window
                    )
                    unusable = None
                except result_reports.ReportUnusable as exc:
                    unusable = str(exc)
            self._state = _DirectoryPresent(
                artifact=consumed, summary=summary, unusable=unusable
            )
            return self._state
        finally:
            mutation_parsers.cargo_mutants_outcomes.load_document.cache_clear()

    def close(self) -> None:
        self._reservation.close()


def _resolve_candidate_fail_fast(
    declared: bool, *, cold_witness: bool, diagnostics: Any
) -> bool:
    """(WP1) Whether this run applies the lane's ``candidate_fail_fast``.

    A ``--cold-witness`` run already stops each candidate at its first verified
    failure under a stricter proof, so the key is ignored there (announced on
    *diagnostics* when there is one) and stays out of that run's identity.
    """
    if declared and cold_witness and diagnostics is not None:
        print(
            "assay: judge.mutation.candidate_fail_fast is ignored under "
            "--cold-witness, which already stops each candidate at its first "
            "verified failure",
            file=diagnostics,
        )
    return declared and not cold_witness


#: (WP1) Preflight timeout: a multiple of the baseline's measured wall time
#: (the same suite, minus coverage), never below the floor, never above what
#: is left of the lane budget.
_PREFLIGHT_BASELINE_FACTOR: Final = 2.0
_PREFLIGHT_FLOOR_SECONDS: Final = 60.0


def _preflight_timeout(baseline_seconds: float, remaining: float) -> float:
    return min(
        remaining,
        max(_PREFLIGHT_FLOOR_SECONDS, _PREFLIGHT_BASELINE_FACTOR * baseline_seconds),
    )


def _baseline_seconds(result: "CommandResult") -> float:
    return (
        datetime.fromisoformat(result.ended) - datetime.fromisoformat(result.started)
    ).total_seconds()


def _first_failure_line(outcome: "CommandResult") -> str | None:
    """The first pytest ``FAILED``/``ERROR`` summary line in the output tails."""
    for tail in (outcome.stdout_tail, outcome.stderr_tail):
        for line in (tail or "").splitlines():
            if line.startswith(("FAILED ", "ERROR ")):
                return line.strip()
    return None


def _candidate_fail_fast_preflight(
    *,
    prepared: Any,
    plan: CommandPlan,
    deadline: "LaneDeadline",
    process_runner: ProcessRunner,
    clock: Clock,
    baseline_seconds: float,
    liveness_plugin_path: Path | None = None,
) -> None:
    """(WP1) Refuse the lane unless its candidate command PASSES unmutated.

    Every nonzero exit is a ``killed`` mutant, so anything that makes the
    candidate command fail on the unmutated tree (an option conflict such as
    ``addopts = --cov`` once ``-p no:pytest_cov`` removes the plugin, or a test
    that needs pytest-cov at setup or run time) would turn the whole sweep into
    false kills. This runs the exact candidate command (fail-fast transform and
    the injected witness plugin included, ``-x`` and all) once on the UNMUTATED
    snapshot and requires a full PASS. The timeout is a bounded multiple of the
    baseline's own wall time, not the remaining lane budget.
    """
    with scratch_dirs.OwnedTemporaryDirectory("assay-ff-preflight-") as scratch:
        env = dict(plan.env_effective)
        if liveness.ASSAY_LIVENESS_EVENTS_ENV in env:
            env[liveness.ASSAY_LIVENESS_EVENTS_ENV] = str(
                Path(scratch) / "events.ndjson"
            )
        ff_plan = mutation.candidate_fail_fast_preflight_plan(
            replace(plan, env_effective=MappingProxyType(env)),
            plugin_dir=Path(scratch),
            liveness_plugin_path=liveness_plugin_path,
        )
        with prepared.materialize(timeout=deadline.remaining()) as snapshot:
            outcome = execute_plan(
                ff_plan,
                cwd=snapshot.project_root,
                timeout=_preflight_timeout(baseline_seconds, deadline.remaining()),
                process_runner=process_runner,
                clock=clock,
            )
    if outcome.outcome is not Outcome.PASS:
        failing = _first_failure_line(outcome)
        raise AssayError(
            "judge.mutation.candidate_fail_fast: the candidate command "
            f"({' '.join(ff_plan.argv_effective)}) did not pass on the "
            f"unmutated snapshot ({outcome.outcome.value}, exit {outcome.returncode}"
            + (f"; {failing}" if failing else "")
            + "); every candidate would be a false kill. Fix the pytest "
            "configuration or the test (an addopts entry or a test that needs "
            "pytest-cov is the usual cause) or drop the key",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )


def execute_plan(
    plan: CommandPlan,
    *,
    cwd: Path,
    timeout: float,
    process_runner: ProcessRunner = default_process_runner,
    clock: Clock = _utc_now,
    result_report: ResultReportConfig | None = None,
    result_report_create_missing_parents: bool = False,
    classify_resource_contention: bool = False,
    classify_r0_termination: bool = False,
    directory_report: "_DirectoryReportHandle | None" = None,
) -> CommandResult:
    """Execute one already-frozen command plan with a required remainder.

    (B067) *timeout* may be ``math.inf`` -- the remainder an unbounded lane's
    :class:`LaneDeadline` reports -- and is converted HERE, at the one
    boundary that hands it to a child, into :mod:`subprocess`' own "no
    timeout" spelling (``None``). Passing an infinity through instead raises
    ``OverflowError`` inside :mod:`selectors`, so this conversion is what
    makes an unbounded lane run at all. Every other non-finite or
    non-positive value is refused exactly as before.

    **(B078) *result_report*** is the lane's opt-in structured-report
    declaration, and it defaults to ``None`` -- which is what makes "a lane
    that does not declare one is byte-for-byte unaffected" a property of the
    CODE rather than of a rule each caller has to remember. This function is
    the one place A-073's exit-code rule is actually implemented, and it is
    shared by the lane's own R0 command, every R2 candidate re-execution, R3's
    canary halves and the ``environment_command`` probe. Exactly the three
    callers that run *the lane's own R0 command once* pass this argument, and
    they are the three shapes a lane can have:

    * :func:`execute_command` -- the documented R0 step and public API;
    * :func:`run_lane`'s direct branch -- an **R0-only** lane;
    * :func:`_run_prepared_lane`'s baseline unit (through
      :func:`_execute_snapshot_unit`) -- every lane declaring **R1, R2 or
      R3**, whose baseline ``CommandResult`` is what ``build_r0_claim`` turns
      into the R0 claim. (Round-1 blocker 1: this one was missed at first, and
      it is the path RG-45's own ``ui_unit`` lane -- ``rigor = ["R0", "R1"]``
      -- actually takes. Wiring only the first two left the confirmed live
      reproduction unfixed while every test stayed green.)

    Every other direct :func:`execute_plan` call keeps the default and is
    therefore unchanged by construction: R2 candidate re-executions, R3's
    snapshot canary halves, and the ``environment_command`` probe. The legacy
    standalone canary pipeline explicitly opts out through
    :func:`execute_command`, since that wrapper is otherwise an R0 API.

    A mutation candidate deliberately does NOT get this: a mutant's whole
    signal is whether the suite fails, ``jobs``-way concurrently against one
    declared path, and a shared report file would be both a race and a
    re-definition of what "killed" means -- neither of which B078 is about.
    A canary half does not get it either: its control/transform outcome is a
    different KIND of judgement from "did the wrapped suite pass".

    *classify_resource_contention* is a separate, default-off gate option for
    only the lane's own R0 baseline/direct command. It captures resource
    observations for classification and progress. *classify_r0_termination*
    applies the shared termination table to R0 call sites; the shared engine's
    other roles keep it off. A direct pids/OOM event can make a failed
    baseline measurement incomplete, while a completed PASS remains final
    even when an event is observed. PSI and CPU throttling are advisory only.

    *result_report_create_missing_parents* is B006(b)'s opt-in, threaded to
    :func:`_reserve_result_report`; only the snapshot baseline passes ``True``,
    because only it owns an ephemeral, assay-managed checkout.

    *directory_report* (B245 U5a) is the already-armed directory-artifact
    reservation of a ``cargo-mutants-outcomes`` lane. It IS that lane's result
    report, so when it is set no file reservation is made and the run consumes
    the handle once instead; the handle outlives this call (its state is read
    afterwards) and is closed here.
    """
    if not is_positive_or_inf(timeout):
        raise ValueError(
            f"timeout must be a positive finite number or math.inf, got {timeout!r}"
        )
    child_timeout: float | None = None if timeout == math.inf else timeout
    started_at = clock()
    # (B091/RW-36) `consent_scoped_appended` is `argv_appended` itself for
    # every plan `assay.liveness` never touched (`cli_argv_appended is None`)
    # -- unchanged behaviour, byte for byte. A liveness-augmented plan sets
    # `cli_argv_appended` to the CLI-only subset, so this refusal continues
    # to test ONLY the tokens `allow_argv_append` actually governs.
    consent_scoped_appended = (
        plan.argv_appended if plan.cli_argv_appended is None else plan.cli_argv_appended
    )
    if consent_scoped_appended and not plan.allow_argv_append:
        refused = CommandResult(
            plan=plan,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
            returncode=None,
            stdout_tail="",
            stderr_tail="",
            started=iso_utc(started_at),
            ended=iso_utc(clock()),
        )
        if directory_report is not None:
            directory_report.close()
        if classify_r0_termination:
            return _classify_r0_result(
                refused,
                observation_required=classify_resource_contention,
            )
        return refused
    # (B043) The single re-rooting site. *cwd* is the project root the caller
    # resolved (a snapshot's, or the invoking checkout's); the lane's own
    # declared subdirectory is joined here, once, so the lane command, every
    # R2 candidate and every R3 canary run in the same place by construction.
    # (B078) It is also the root the declared `result_report.path` is relative
    # to -- the directory the test runner's own `--outputFile` resolves
    # against -- which is why the join happens before the reservation.
    run_cwd = resolve_run_cwd(cwd, plan)
    reservation = (
        None
        if directory_report is not None
        else _reserve_result_report(
            run_cwd,
            result_report,
            create_missing_parents=result_report_create_missing_parents,
        )
    )
    try:
        if termination_requested():
            raise _lane_timeout("Assay termination was requested before child launch")
        try:
            observation = None
            if classify_resource_contention:
                with contention.ContentionWindow(
                    observer_socket_path=(
                        os.environ.get("ASSAY_RESOURCE_OBSERVER_SOCKET") or None
                    )
                ) as contention_window:
                    result = _execute_plan_inner(
                        plan,
                        run_cwd=run_cwd,
                        child_timeout=child_timeout,
                        process_runner=process_runner,
                        clock=clock,
                        started_at=started_at,
                        reservation=reservation,
                        result_report=result_report,
                        directory_report=directory_report,
                    )
                observation = contention_window.observation
                result = replace(result, observation=observation)
            else:
                result = _execute_plan_inner(
                    plan,
                    run_cwd=run_cwd,
                    child_timeout=child_timeout,
                    process_runner=process_runner,
                    clock=clock,
                    started_at=started_at,
                    reservation=reservation,
                    result_report=result_report,
                    directory_report=directory_report,
                )
            if classify_r0_termination:
                result = _classify_r0_result(
                    result,
                    observation_required=classify_resource_contention,
                )
        except BaseException as exc:
            if termination_requested():
                raise _lane_timeout("Assay termination interrupted child execution") from exc
            raise
        if termination_requested():
            raise _lane_timeout("Assay termination interrupted child execution")
        return result
    finally:
        # `consume` already closed the descriptor on the path that reached it;
        # `close` is idempotent and never unlinks, so this covers every
        # early-return and every raise without a second bookkeeping flag.
        if reservation is not None:
            reservation.close()
        if directory_report is not None:
            directory_report.close()


def _execute_plan_inner(
    plan: CommandPlan,
    *,
    run_cwd: Path,
    child_timeout: float | None,
    process_runner: ProcessRunner,
    clock: Clock,
    started_at: datetime,
    reservation: safeio.OutputReservation | None,
    result_report: ResultReportConfig | None,
    directory_report: "_DirectoryReportHandle | None" = None,
) -> CommandResult:
    """:func:`execute_plan`'s body, from launch to terminal.

    Split out only so the reservation's lifetime is one ``try``/``finally`` in
    the caller rather than a ``close()`` repeated on each of this function's
    four terminal paths -- four places to get right, and four for a later edit
    to get wrong.
    """
    # (B245 U5b) The one place the diff-handoff placeholder becomes a path.
    argv = materialize_argv(plan)
    try:
        proc = process_runner(
            argv,
            env=plan.env_effective,
            cwd=run_cwd,
            timeout=child_timeout,
        )
    except liveness.LivenessNoProgressWallExpired:
        # This is an unclassified attempt, not the command result used for a
        # `budget_exceeded` bucket. Preserve the marker until run_mutation can
        # attach the candidate identity and take its resume-safe fatal path.
        raise
    except subprocess.TimeoutExpired as exc:
        # (B027) `TimeoutExpired.stdout`/`.stderr` carry whatever partial
        # bytes `Popen._communicate` had buffered when the timeout fired --
        # CPython does NOT run this exception path through the same
        # text-decode step a normal `CompletedProcess` return does, even
        # though `text=True` was passed to `subprocess.run`. `_bounded_tail`
        # is documented and typed to receive an already-decoded `str`; decode
        # here, at the one call site that actually receives `bytes`, so its
        # contract stays accurate everywhere else.
        sensitive_values = _plan_passthrough_values(plan)
        stdout_tail, stdout_dropped_bytes = _bounded_tail(
            _decode_timeout_stream(exc.stdout), sensitive_values=sensitive_values
        )
        stderr_tail, stderr_dropped_bytes = _bounded_tail(
            _decode_timeout_stream(exc.stderr), sensitive_values=sensitive_values
        )
        stdout_dropped_bytes += int(getattr(exc, "assay_stdout_dropped_bytes", 0))
        stderr_dropped_bytes += int(getattr(exc, "assay_stderr_dropped_bytes", 0))
        # (B091/RW-33, P7 A3) `LivenessRunner`'s monitoring loop raises its
        # own `liveness.LivenessHungExpired` -- a `subprocess.TimeoutExpired`
        # subclass -- ONLY for an idle-stall kill, never for a genuine
        # elapsed-budget timeout (which still raises the plain base class,
        # unchanged). This is the ONE place that distinction becomes a
        # `reason_code`: every other `process_runner` (R0/R1/R3, every non-
        # liveness R2 call site) never raises the subclass, so this branch
        # is unreachable dead code for them and `reason_code` is `LANE_TIMEOUT`
        # exactly as before this session.
        reason_code = (
            ReasonCode.CANDIDATE_HUNG
            if isinstance(exc, liveness.LivenessHungExpired)
            else ReasonCode.LANE_TIMEOUT
        )
        return CommandResult(
            plan=plan,
            outcome=Outcome.BUDGET_EXCEEDED,
            reason_code=reason_code,
            returncode=None,
            stdout_tail=stdout_tail,
            stderr_tail=stderr_tail,
            stdout_dropped_bytes=stdout_dropped_bytes,
            stderr_dropped_bytes=stderr_dropped_bytes,
            started=iso_utc(started_at),
            ended=iso_utc(clock()),
            liveness_resource_evidence=getattr(
                exc, "resource_evidence", getattr(exc, "liveness_resource_evidence", None)
            ),
            process_tree_evidence=getattr(exc, "process_tree_evidence", None),
        )
    except ProcessTreeSpawnError as exc:
        return CommandResult(
            plan=plan,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
            returncode=None,
            stdout_tail="",
            stderr_tail="",
            started=iso_utc(started_at),
            ended=iso_utc(clock()),
            process_tree_evidence=getattr(exc, "process_tree_evidence", None),
        )
    except OSError as exc:
        if getattr(process_runner, "is_process_tree_runner", False):
            # A process-tree runner wraps its expected spawn failure in
            # ProcessTreeSpawnError. Any other OSError has escaped its
            # cleanup/monitoring boundary and is an infrastructure failure,
            # so it must not be persisted as an ordinary command result.
            raise AssayError(
                f"process execution infrastructure failed: {exc}",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.EXEC_FAILED,
            ) from exc
        return CommandResult(
            plan=plan,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
            returncode=None,
            stdout_tail="",
            stderr_tail="",
            started=iso_utc(started_at),
            ended=iso_utc(clock()),
            process_tree_evidence=getattr(exc, "process_tree_evidence", None),
        )
    except ProcessTreeError as exc:
        raise AssayError(
            f"native R2 process-tree isolation failed: {exc}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
        ) from exc
    ended_at = clock()
    ended = iso_utc(ended_at)
    process_tree_evidence = getattr(proc, "process_tree_evidence", None)
    stdout_extra_dropped = int(getattr(proc, "assay_stdout_dropped_bytes", 0))
    stderr_extra_dropped = int(getattr(proc, "assay_stderr_dropped_bytes", 0))
    _LANE_PHASE.set("artifact collection")
    if directory_report is not None:
        # (B245 U5a) The directory artifact is this lane's result report: one
        # consume, whose four-state value stays on the handle for the R2
        # reader. R0 only needs the summary (`None` = the exit code decides).
        assert result_report is not None
        directory_report.consume_once(
            members=mutation_parsers.cargo_mutants_outcomes.diff_paths,
            result_report_format=result_report.format,
            started_at=started_at,
            ended_at=ended_at,
        )
        summary = directory_report.summary
    else:
        summary = _consume_result_report(reservation, result_report)
    _LANE_PHASE.set("descendant handling")
    if (
        isinstance(process_tree_evidence, Mapping)
        and process_tree_evidence.get("outliving_descendants", 0) > 0
    ):
        underlying_outcome = None
        if (
            process_tree_evidence.get("leader_status") == "exited"
            and type(proc.returncode) is int
        ):
            underlying_status = (
                Outcome.PASS if summary.failed == 0
                else Outcome.FAIL
            ) if summary is not None else (
                Outcome.PASS if proc.returncode == 0
                else Outcome.FAIL if proc.returncode > 0
                else None
            )
            underlying_outcome = UnderlyingOutcome(
                outcome=underlying_status,
                returncode=proc.returncode,
                report_summary=summary,
            )
        sensitive_values = _plan_passthrough_values(plan)
        stdout_tail, stdout_dropped_bytes = _bounded_tail(
            proc.stdout, sensitive_values=sensitive_values
        )
        stderr_tail, stderr_dropped_bytes = _bounded_tail(
            proc.stderr, sensitive_values=sensitive_values
        )
        return CommandResult(
            plan=plan,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
            returncode=None,
            stdout_tail=stdout_tail,
            stderr_tail=stderr_tail,
            stdout_dropped_bytes=stdout_dropped_bytes + stdout_extra_dropped,
            stderr_dropped_bytes=stderr_dropped_bytes + stderr_extra_dropped,
            started=iso_utc(started_at),
            ended=ended,
            process_tree_evidence=process_tree_evidence,
            underlying_outcome=underlying_outcome,
        )
    # (B078/SR-2) The three-way branch, and the whole point of the design.
    #
    # `summary is None` -- no lane declaration, no report written, a truncated
    # or wrong-shaped one, or one that measured nothing -- is A-073 verbatim:
    # the exit code alone decides, exactly as it did before this parameter
    # existed. Only a report that cleared EVERY completeness bullet gets to
    # speak, and then it speaks in both directions: zero reported failures is
    # a PASS whatever the process exited with (the RG-45 shape: vitest's own
    # internal RPC heartbeat setting `process.exitCode = 1` with every real
    # test green), and one or more reported failures is a FAIL whatever the
    # process exited with. Reading the report at all means reading it as the
    # ground truth, not as a one-directional escape hatch.
    passed = proc.returncode == 0 if summary is None else summary.failed == 0
    if passed and proc.returncode == 0:
        # The unchanged happy path -- identical field-for-field to what this
        # function returned before B078, including the omitted output tails.
        return CommandResult(
            plan=plan,
            outcome=Outcome.PASS,
            reason_code=None,
            returncode=0,
            started=iso_utc(started_at),
            ended=ended,
            process_tree_evidence=process_tree_evidence,
            decided_by_report=summary is not None,
        )
    # B014's bounded tails are retained for every terminal that is NOT the
    # plain green run above -- which now includes a report-driven PASS over a
    # non-zero exit. That is deliberate, and it is the ONLY trace of the
    # disagreement that reaches the verdict: `returncode` lives on this
    # in-process `CommandResult` and on the progress stream's
    # `command_finished` event, but it is NOT a verdict field (round-1
    # blocker 4 -- an earlier version of this comment said it was). What the
    # verdict does carry is the tails, and because a plain green run omits
    # them, a PASS that carries them IS the signature of an overridden exit
    # code. The verdict's own contract already allows this
    # (`Verdict.result_stdout_tail`: "a PASS whose evidence was not
    # requested"), and `Claim.detail` is not used here -- that field is
    # forbidden on a PASS claim. B146 uses it only for recognized R0 failures;
    # this verified PASS over a non-zero exit is not such a failure.
    # The reason code stays A-073's own, unchanged in MEANING (B078 changes
    # WHEN `COMMAND_FAILED` fires, never what it means) -- no new `ReasonCode`
    # member, so the closed vocabulary A-050 guards is untouched. The two
    # fields below are also `gate/tests/test_self_hosting.py`'s pinned mutation
    # target (A-131), which is why they sit adjacent with no comment between
    # them: that test collapses this conditional pair to its PASS arm to prove
    # `assay verify` alone cannot catch a universal-PASS producer bug.
    sensitive_values = _plan_passthrough_values(plan)
    stdout_tail, stdout_dropped_bytes = _bounded_tail(
        proc.stdout, sensitive_values=sensitive_values
    )
    stderr_tail, stderr_dropped_bytes = _bounded_tail(
        proc.stderr, sensitive_values=sensitive_values
    )
    stdout_dropped_bytes += stdout_extra_dropped
    stderr_dropped_bytes += stderr_extra_dropped
    return CommandResult(
        plan=plan,
        outcome=Outcome.PASS if passed else Outcome.FAIL,
        reason_code=None if passed else ReasonCode.COMMAND_FAILED,
        returncode=proc.returncode,
        stdout_tail=stdout_tail,
        stderr_tail=stderr_tail,
        stdout_dropped_bytes=stdout_dropped_bytes,
        stderr_dropped_bytes=stderr_dropped_bytes,
        started=iso_utc(started_at),
        ended=ended,
        process_tree_evidence=process_tree_evidence,
        decided_by_report=summary is not None,
    )


#: (B078, round-1 blocker 3) :func:`execute_command`'s "take the lane's own
#: declaration" default, which is NOT spellable as ``None`` -- ``None`` is
#: itself a legitimate value of ``Lane.result_report`` and, passed
#: explicitly, means "consult no report at all, whatever this lane declares".
#: One sentinel keeps those two states distinguishable at the call site,
#: mirroring the ``_ISOLATION_UNSET`` pattern the test harness already uses
#: for the same reason. The only caller that passes ``None`` deliberately is
#: :mod:`assay.canary`'s legacy standalone pipeline.
_LANE_DECLARED_REPORT: Any = object()


def _gate_contention_attribution_enabled() -> bool:
    """Whether the registered gate opted in to R0 resource attribution.

    This private variable is not part of any lane's environment allowlist, so
    the command being judged and its test process cannot inherit the switch.
    """
    return os.environ.get("ASSAY_GATE_REQUIRE_RESOURCE_OBSERVATION") == "1"


def _classify_r0_result(
    result: CommandResult,
    *,
    observation_required: bool,
) -> CommandResult:
    """Attach the shared termination result and map incomplete FAILs to infra."""
    observed = result.observation
    process_tree = (
        ProcessTreeEvidence.from_dict(result.process_tree_evidence)
        if isinstance(result.process_tree_evidence, Mapping)
        else None
    )
    term = termination.classify(
        outcome=result.outcome,
        reason_code=result.reason_code,
        returncode=result.returncode,
        decided_by_report=result.decided_by_report,
        process_tree=process_tree,
        limits=None if observed is None else observed.limits,
        observation=(
            "not_requested"
            if observed is None
            else contention.observation_input(observed)
        ),
        observation_required=observation_required,
    )
    if result.outcome is Outcome.FAIL and term not in termination.BLOCKING_JUDGEABLE:
        return replace(
            result,
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.EXEC_FAILED,
            termination=term,
        )
    return replace(result, termination=term)


def _resource_progress(result: CommandResult) -> dict[str, Any] | None:
    """Render the command's private resource window for additive progress."""
    observed = result.observation
    if observed is None:
        return None
    window_s = max(
        0.0,
        (
            datetime.fromisoformat(result.ended)
            - datetime.fromisoformat(result.started)
        ).total_seconds(),
    )
    pressure_unavailable = any(
        "cgroup-pressure" in reason for reason in observed.reasons
    )
    pressure_observation = (
        "not_requested"
        if observed.status == "unobserved"
        else "unavailable"
        if pressure_unavailable
        else "clear"
    )
    psi_us = {
        name.removeprefix("cgroup_psi.").removesuffix("_us"): value
        for name, value in observed.pressure_us.items()
        if name.startswith("cgroup_psi.")
    }
    throttled = observed.pressure_us.get("cgroup_cpu.throttled_usec")
    if throttled is None and pressure_observation == "clear":
        throttled = 0
    limits = observed.limits
    limit_events = {} if limits is None else {
        name: getattr(limits, name).delta
        for name in (
            "pids_events_max",
            "memory_events_max",
            "memory_events_oom",
            "memory_events_oom_kill",
            "memory_events_oom_group_kill",
        )
    }
    return {
        "window_s": window_s,
        "observation": (
            "not_requested" if observed.status == "unobserved" else observed.status
        ),
        "pressure_observation": pressure_observation,
        "psi_us": psi_us,
        "throttled_us": throttled,
        "limit_events": limit_events,
    }


_MAX_PROGRESS_LEAKED = 20


def _leaked_descendants(result: CommandResult) -> tuple[ProcessTreeDescendant, ...]:
    """Identities of processes that outlived the command leader (may be empty)."""
    evidence = result.process_tree_evidence
    if not isinstance(evidence, Mapping) or not evidence.get("outliving_descendants"):
        return ()
    try:
        return ProcessTreeEvidence.from_dict(evidence).descendants
    except (ValueError, KeyError, TypeError):
        return ()


def _leaked_descendant_lines(result: CommandResult) -> tuple[str, ...]:
    return tuple(item.describe() for item in _leaked_descendants(result))


def _command_finished_event(result: CommandResult, *, phase: str) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event": "command_finished",
        "phase": phase,
        "outcome": result.outcome.value,
        "reason_code": (
            result.reason_code.value if result.reason_code is not None else None
        ),
        "returncode": result.returncode,
        "started": result.started,
        "ended": result.ended,
    }
    resources = _resource_progress(result)
    if resources is not None:
        event["resources"] = resources
    leaked = _leaked_descendants(result)
    if leaked:
        # Additive diagnosability (B233): who outlived the command leader.
        event["leaked_descendants"] = [
            item.to_dict() for item in leaked[:_MAX_PROGRESS_LEAKED]
        ]
        event["leaked_descendants_total"] = len(leaked)
    return event


def _announce_r0_pressure(
    result: CommandResult,
    *,
    diagnostics: "TextIO | None",
) -> None:
    """Print diagnostic-only hints for a failed R0 (leaks, then pressure)."""
    if diagnostics is not None:
        for line in _leaked_descendant_lines(result):
            print(f"assay: leaked process outlived the command: {line}", file=diagnostics)
    observed = result.observation
    if (
        diagnostics is None
        or result.outcome is not Outcome.FAIL
        or observed is None
        or not observed.pressure_us
    ):
        return
    window = _resource_progress(result)
    window_us = 0.0 if window is None else window["window_s"] * 1_000_000
    measurements = []
    for name, delta in sorted(observed.pressure_us.items()):
        percent = "n/a" if window_us <= 0 else f"{delta * 100 / window_us:.1f}%"
        measurements.append(f"{name}={delta}us ({percent} of window)")
    print(
        "assay: advisory: R0 failed during measured resource pressure: "
        + ", ".join(measurements),
        file=diagnostics,
    )


def _r1_after_r0(claim: Claim, baseline: termination.Termination | None) -> Claim:
    """Replace R1 with infrastructure when its R0 baseline was not judgeable."""
    # Timeouts and hangs retain their existing budget/incomplete semantics;
    # they are not reclassified as infrastructure claims at R1.
    if baseline is None or baseline in termination.BLOCKING_JUDGEABLE or baseline in {
        termination.Termination.TIMED_OUT,
        termination.Termination.HUNG,
    }:
        return claim
    baseline_detail = termination.detail(baseline) or baseline.value
    detail = cast(
        RefusalDetail,
        refusal_detail(f"inherited from R0: {baseline_detail}"),
    )
    return Claim(
        rigor="R1",
        source="computed",
        status=Outcome.ERROR,
        verified_by_assay=True,
        reason_code=ReasonCode.EXEC_FAILED,
        detail=detail.text,
        detail_dropped_bytes=detail.dropped_bytes,
    )


def execute_command(
    lane: Lane,
    *,
    argv_append: Sequence[str] = (),
    cwd: Path,
    passthrough_source: Mapping[str, str] | None = None,
    project_prefix: PurePosixPath | None = None,
    infrastructure_source: Path | None = None,
    infrastructure_environment: Mapping[str, str] | None = None,
    process_runner: ProcessRunner = default_process_runner,
    clock: Clock = _utc_now,
    result_report: ResultReportConfig | None = _LANE_DECLARED_REPORT,
    classify_resource_contention: bool = False,
    classify_r0_termination: bool = True,
) -> CommandResult:
    """The R0 step (A-094): resolve the plan, then run it, and return a
    :class:`CommandResult` on every terminal path.

    Ordering, all before anything launches:

    1. :func:`resolve_command_plan` -- pure, but CAN raise
       :class:`~assay.errors.AssayError` since B013. **(B029/DA-R6)** This
       function now accepts *infrastructure_source* and
       *infrastructure_environment* and forwards both, so a lane declaring a
       ``derived:`` fact resolves it here exactly as the lane's main command
       does. Until this change it accepted neither, and this docstring said
       so: a ``derived:`` fact raised regardless of whether it was actually
       resolvable elsewhere.

       **What that defect was, and was not.** B029 predicted a misattributed
       ``ERROR``/``BAD_LANE_CONFIG`` R3 claim on the SHIPPED canary path.
       Measured through the installed CLI on a real R3 lane with a resolvable
       ``derived:`` fact (Wave D, DA-R6), it does not reproduce: the shipped
       path is :func:`assay.canary.run_isolated_canary`, which receives an
       already-executed ``unit.result`` from the snapshot-unit machinery --
       which DOES resolve infrastructure -- and never reaches this function
       at all. The R3 claim was ``PASS``, and a suite asserting the fact's
       value from ``os.environ`` passed inside the canary's own control half.
       The defect was therefore confined to the LEGACY standalone
       :func:`assay.canary.run_python_canary` path, which is public API and
       is what this parameter pair fixes.
    2. the append-permission gate (A-095): if *argv_append* is non-empty and
       ``lane.allow_argv_append`` is false, this returns
       ``ERROR``/``EXEC_FAILED`` WITHOUT calling *process_runner* at all --
       the process never starts, which is A-073's own definition of
       ``EXEC_FAILED``.

    Then *process_runner* is called with the plan's effective argv and
    environment. ``OSError`` (the parent of ``FileNotFoundError`` --
    "no such file", "not executable", "not a directory": every shape of
    "the process could not be started") maps to ``ERROR``/``EXEC_FAILED``.
    ``subprocess.TimeoutExpired`` maps to ``BUDGET_EXCEEDED``/``LANE_TIMEOUT``.
    Otherwise the exit code decides: 0 is ``PASS``; a normal non-zero exit is
    ``FAIL``/``COMMAND_FAILED``. The shared termination classifier preserves
    self-inflicted fatal signals as judged failures and maps external signals
    to ``ERROR/EXEC_FAILED`` with signal detail. The registered gate may opt
    into cgroup attribution for its own R0 call: a direct pids/OOM event or a
    required unavailable direct-counter sample can make a failed result
    ``ERROR/EXEC_FAILED``; a completed PASS remains final. PSI and CPU
    throttling do not change the result.

    **(B078) *result_report*** defaults to the sentinel
    :data:`_LANE_DECLARED_REPORT`, meaning "use ``lane.result_report``" --
    this function is the R0 step, so honouring the lane's own declaration is
    its job and no caller has to remember to ask for it. Passing ``None``
    explicitly is the opt-OUT, and it is a real, distinct state from the
    default: a caller that runs this lane's argv to answer a different
    question suppresses the tiebreak that way.
    :func:`assay.canary._run_pipeline` is the one such caller
    (round-1 blocker 3) -- a canary probe's control/transform outcome is not
    "did the wrapped suite pass", and SR-1 scopes the tiebreak to the lane's
    own R0 command.

    *classify_resource_contention* is an internal gate opt-in. Its default is
    false so library callers do not acquire ambient-host-dependent evidence;
    registered gate R0 call sites opt in explicitly. R0 termination
    classification is enabled by default; the legacy canary pipeline opts out
    because its command is a canary half rather than the lane's R0 baseline.
    """
    plan = resolve_command_plan(
        lane, argv_append=argv_append, passthrough_source=passthrough_source,
        project_prefix=project_prefix,
        infrastructure_source=infrastructure_source,
        infrastructure_environment=infrastructure_environment,
    )
    return execute_plan(
        plan,
        cwd=cwd,
        # (B067) `math.inf` for an unbounded lane -- `execute_plan` owns the
        # one conversion to `subprocess`' own "no timeout" spelling.
        timeout=math.inf if plan.budget_seconds is None else plan.budget_seconds,
        process_runner=process_runner,
        clock=clock,
        # (B078) This function IS the R0 step, so by default it forwards the
        # lane's own opt-in declaration -- `None` on every lane that does not
        # declare one, which is A-073 unchanged. A caller that runs this lane's
        # argv for a DIFFERENT question than "did the wrapped suite pass" says
        # so by passing `result_report=None` explicitly; `assay.canary`'s
        # legacy standalone pipeline is the one such caller today.
        result_report=(
            lane.result_report
            if result_report is _LANE_DECLARED_REPORT
            else result_report
        ),
        classify_resource_contention=classify_resource_contention,
        classify_r0_termination=classify_r0_termination,
    )


def build_r0_claim(result: CommandResult) -> Claim:
    """The R0 :class:`~assay.verdict.Claim` from a :class:`CommandResult`.

    A pure, one-line mapping -- kept separate from :func:`execute_command` so
    a caller (P05) that already has a :class:`CommandResult` never has to
    reconstruct this by hand.
    """
    detail = None
    if result.termination is not None and result.termination not in termination.JUDGEABLE:
        observation = result.observation
        detail_text = termination.detail(
            result.termination,
            limits=None if observation is None else observation.limits,
            observation_reasons=(
                () if observation is None else observation.reasons
            ),
            returncode=result.returncode,
            leaked_descendants=_leaked_descendant_lines(result),
        )
        if detail_text is not None:
            detail = refusal_detail(detail_text)
    if detail is None and result.outcome is Outcome.FAIL:
        failing_test = first_failing_test(result.stdout_tail, result.stderr_tail)
        if failing_test is not None:
            detail = refusal_detail(
                f"R0 command failed; first failing test: {failing_test}"
            )
    return Claim(
        rigor="R0",
        source="computed",
        status=result.outcome,
        verified_by_assay=True,
        reason_code=result.reason_code,
        detail=detail.text if detail is not None else None,
        detail_dropped_bytes=detail.dropped_bytes if detail is not None else None,
    )


#: The fixed ceiling on one source file read for coverage classification or
#: mutation-target resolution (O4: a FIXED byte bound, never an ambient
#: guess). Reviewer repair: both call sites previously used
#: ``Path.read_text``, which the project's own DESIGN-GUIDE 6 already names
#: as not equivalent to the safe seam -- "it can reopen a swapped
#: parent/object and has no work bound" -- while
#: :func:`assay.safeio.read_bounded_file` had been built for exactly this and
#: left unused here. Reproduced before repair: a 24 MiB tracked source file
#: was read whole, 8 MiB past this module's own coverage-artifact ceiling.
#: Sized well above any plausible hand-written source file so it can never
#: decide a verdict on a legitimate repository, only make the work finite.
MAX_SOURCE_FILE_BYTES = 8 * 1024 * 1024


def _read_bounded_source_text(repo_top: Path, path: str, *, why: str) -> str:
    """Read one repo-top-relative source file through the fixed bounded
    safe-open seam, or refuse with ``ERROR``/``UNREADABLE_ARTIFACT``.

    Routes through :func:`assay.safeio.read_bounded_file`, so the same
    no-follow ``dir_fd`` traversal, ``O_NONBLOCK`` open, regular-file
    ``fstat`` and ``limit + 1`` ceiling that already guard the coverage
    artifact now also guard every source read (P20 work item 5's "bounded
    source reads", O4). Three previously-unguarded shapes become the exact
    terminal the packet's own translation table already reserves for them --
    a non-regular file (a FIFO or device could BLOCK the whole judgment under
    ``read_text``), a symlink (silently followed before, potentially right
    out of the repository), and an oversized file. A file the diff names but
    that is absent on disk keeps its previous meaning: ``read_text`` raised
    ``FileNotFoundError`` -> ``OSError`` -> ``UNREADABLE_ARTIFACT``, and
    ``None`` from the bounded read renders the identical pair here.
    """
    try:
        raw = safeio.read_bounded_file(repo_top, path, limit=MAX_SOURCE_FILE_BYTES)
    except AssayError as exc:
        raise AssayError(
            f"source file {path!r} could not be read for {why}: {exc}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        ) from exc
    if raw is None:
        raise AssayError(
            f"source file {path!r} is named by the diff but is absent from "
            f"the work tree; it could not be read for {why}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        )
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AssayError(
            f"source file {path!r} is not valid UTF-8 and could not be read "
            f"for {why}: {exc}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        ) from exc


def _attribute_statements_for_lane(
    profile: CoverageProfile,
    adapter: LanguageAdapter,
    *,
    repo_top: Path,
    project_root: Path,
    remaining: git.Remaining | None,
    sensitive_values: Sequence[str] = (),
    on_helper_invoked: Callable[[HelperInvocation], None] | None = None,
) -> CoverageProfile:
    """*profile* with its block-based records resolved to statement-granular
    line sets by *adapter*'s own source-side oracle (A-217/A-239).

    **The key resolution is borrowed, never re-derived.**
    :func:`assay.evaluate.resolve_coverage_keys` is the same
    ``normalize_coverage_key`` -> ``_to_repo_relative_key`` join
    :func:`~assay.evaluate.evaluate_coverage` judges by, and calling it here
    is what guarantees the file the oracle READS is the file the evaluator
    JUDGES. A private copy of that mapping in this module would be a second
    implementation of a join A-385/A-367 say there is exactly one of; if the
    two ever disagreed, assay would correct one file's lines and judge
    another's, and nothing would report it.

    Only files whose records actually carry block extents are sent to the
    oracle. A profile mixing block-based and line-based files cannot occur
    from one parser today, but the filter is a property of the DATA rather
    than of which parser produced it, which is what keeps this function
    language-free. Files whose positions a ``//line`` directive remapped are
    filtered out too, for a different reason and with a different consequence
    (A-405) -- see the comment at the filter.

    A profile with NO block-bearing file at all is REFUSED, not passed
    through (A-406/DA-R1); the branch that used to mark it attributed
    vacuously is gone, and the comment at that site records what it got
    wrong.

    Raises :class:`~assay.errors.AssayError` on every failure -- the missing
    file, the helper's own refusals, and
    :func:`~assay.statement_attribution.attribute_statements`' extent
    mismatch. :func:`evaluate_r1`'s own ``except AssayError`` turns each into
    a complete, payload-free R1 claim carrying that cause, so a Go lane whose
    profile is stale reports it rather than publishing a verdict about the
    wrong lines.
    """
    repo_path_by_raw_key = resolve_coverage_keys(
        profile, adapter, repo_top=repo_top, project_root=project_root
    )
    block_bearing = [
        raw_key
        for raw_key, file_cov in profile.files.items()
        if file_cov.blocks is not None
    ]
    if not block_bearing:
        # (A-406, DA-R1) THIS USED TO PASS VACUOUSLY -- it returned
        # `statement_attributed=True` with the comment "every record in it is
        # already statement truth, vacuously". That is retracted. For an
        # adapter that REQUIRES statement attribution there is no such
        # profile, and the branch was reachable with a wrong answer at the end
        # of it: `judge.language` and `judge.coverage.format` are independent
        # by design (`config.py`), so a Go lane could declare `format =
        # "lcov"`, and lcov CONVERTED from a Go coverprofile carries exactly
        # the naive block expansion A-392 exists to refuse -- signatures,
        # closing braces and `case` labels counted as executable code. The
        # profile would arrive with no blocks, be marked attributed here with
        # no oracle and no `helpers` entry, and A-392's guard would wave it
        # through. Found by adversarial review round 1 (should-fix 3), ruled
        # by DA-R1.
        #
        # The two honest readings of "no block-bearing files", and where each
        # one now terminates:
        #
        #   * the EMPTY profile -- already refused upstream, before this
        #     function is reached, by `coverage.check_empty_coverage` in
        #     `evaluate_r1`'s own guard sequence: NO_MEASUREMENT /
        #     EMPTY_COVERAGE, payload-free, no helper, never a PASS.
        #   * a NON-empty profile in a format that carries no extents -- a
        #     contradiction, and refused here. `config` refuses this lane at
        #     LOAD time (A-406's first half), so reaching this point means the
        #     load-time check was bypassed (a library caller, a hand-built
        #     Lane); the refusal is kept as the second of two independent
        #     guards rather than deleted as unreachable.
        raise AssayError(
            f"the {adapter.name!r} adapter requires statement attribution, "
            f"but the coverage profile it was handed carries no block extents "
            f"in any of its {len(profile.files)} file(s). A format that "
            f"reports block extents is the only kind this adapter can be "
            f"judged from -- line sets alone are an over-approximation of a "
            f"block-based language's executable code, and marking them "
            f"attributed would certify the very expansion A-392 refuses. "
            f"Check judge.coverage.format against the language",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )

    # (A-405) A `//line`-remapped file is NOT sent to the oracle. The oracle
    # derives PHYSICAL positions from the real source file, while the
    # profile's records carry the directive's virtual ones, so the extent
    # sets cannot match and `attribute_statements`' mismatch refusal would
    # take down the WHOLE artifact over one generated file. It skips such a
    # file too (emptying its line sets), and `evaluate` refuses only if the
    # lane actually judges it.
    #
    # This filter and `attribute_statements`' own skip are two guards, and
    # they are NOT redundant: this one is what stops an external toolchain
    # being RUN, inside the lane's budget, over a source whose answer is then
    # discarded. It has its own test asserting the oracle is never asked
    # about a flagged path (`test_runner_statement_attribution_wiring.py::
    # test_the_oracle_is_never_ASKED_about_a_line_directive_remapped_file`),
    # because round 2 found that removing it left all 69 A-405 tests green.
    to_attribute = [
        raw_key
        for raw_key in block_bearing
        if not profile.files[raw_key].line_directive_remapped
    ]
    if not to_attribute:
        # Every block-bearing file in this profile is `//line`-remapped.
        # There is no path to ask the oracle about, so the helper never runs
        # and no `helpers` entry is recorded -- which is honest: no toolchain
        # derived any statement position for this lane. `attribute_statements`
        # still runs, because emptying those files' line sets is what stops
        # them being judged on virtual line numbers.
        return attribute_statements(profile, {})

    rel_paths = [repo_path_by_raw_key[raw_key] for raw_key in to_attribute]
    report = adapter.statement_blocks(
        repo_top,
        rel_paths,
        remaining=remaining,
        sensitive_values=sensitive_values,
    )
    if report is None:
        raise AssayError(
            f"the {adapter.name!r} adapter declares "
            f"requires_statement_attribution=True but its statement_blocks "
            f"hook returned None, which means 'this adapter performs no "
            f"statement attribution'. The two declarations contradict each "
            f"other, and judging the profile anyway would attribute block "
            f"extents as statement truth",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        )
    if on_helper_invoked is not None:
        on_helper_invoked(report.helper)

    # `attribute_statements` is keyed by the artifact's OWN spelling (its
    # docstring: that is what keeps it language-free), while the adapter was
    # asked in repo-relative paths -- so the mapping is walked back here, on
    # the one dict that produced both.
    blocks_by_key: dict[str, tuple] = {}
    for raw_key in to_attribute:
        repo_path = repo_path_by_raw_key[raw_key]
        blocks = report.blocks_by_path.get(repo_path)
        if blocks is None:
            # StatementBlockReport's contract is one entry per requested
            # path. A violating adapter would otherwise raise KeyError past
            # `evaluate_r1`'s `except AssayError` and crash the lane; this
            # names the contract instead. Not a fallback -- there is no
            # value to fall back TO, and the profile is still refused.
            raise AssayError(
                f"the {adapter.name!r} adapter's statement_blocks returned no "
                f"entry for {repo_path!r}, which it was asked for; a report "
                f"must carry one entry per requested path",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.UNREADABLE_ARTIFACT,
            )
        blocks_by_key[raw_key] = blocks
    return attribute_statements(profile, blocks_by_key)


def _source_root_file_keys(
    source_roots: Sequence[str] | None,
    *,
    repo_top: Path,
    project_root: Path,
) -> tuple[str, ...]:
    """Exact repo-relative spellings for declared roots that name files.

    Resolved roots alone cannot distinguish a changed symlink sibling from
    the file it points to. Preserve the declaration's lexical path for
    exact-file selection while directory roots use resolved containment.
    """
    if source_roots is None:
        return ()
    prefix = PurePosixPath(project_root.relative_to(repo_top).as_posix())
    file_keys: list[str] = []
    for raw in source_roots:
        if (project_root / raw).is_file():
            normalized = PurePosixPath(
                os.path.normpath(raw).replace(os.sep, "/")
            )
            file_keys.append((prefix / normalized).as_posix())
    return tuple(file_keys)


def _request_base_diff_pathspecs(
    lane: Lane,
    *,
    repo_top: Path,
    project_root: Path,
) -> tuple[str, ...]:
    """Repository-top-relative pathspecs for the paths a changed-line lane
    can actually judge (B558).

    The resolved ``source_root_paths`` and the exact ``source_root_files``
    derivation are the same inputs :func:`assay.evaluate._is_considered`
    consumes. A resolved root outside *repo_top* contributes nothing and is
    skipped rather than crashing the diff. For every resolved root inside
    the repository, its resolved spelling is included; its declared lexical
    spelling is included too when it is also inside the repository, so a
    directory root reached through an in-repo symlink contributes both names
    git can use.

    Callers use ``--no-renames`` whenever this returns paths. A rename from
    outside a judged root into one is then a whole-file addition under the
    new path -- exactly the path-limited diff's shape -- while a rename out
    of a root is a deletion, which :func:`assay.diff.parse_added_lines`
    ignores. An empty tuple means there is no usable path declaration: the
    caller keeps the historical full diff and never emits an empty
    ``--``-terminated pathspec.
    """
    judge = lane.judge
    assert judge is not None
    resolved_roots = judge.source_root_paths or ()
    declared_roots = judge.source_roots or ()
    try:
        project_root.relative_to(repo_top)
    except ValueError:
        # Exact-file spellings are derived through the project prefix. A
        # project is normally inside its repository; a synthetic lane whose
        # anchors disagree contributes no such spelling instead of crashing.
        file_keys: tuple[str, ...] = ()
    else:
        file_keys = _source_root_file_keys(
            judge.source_roots,
            repo_top=repo_top,
            project_root=project_root,
        )
    pathspecs: set[str] = set()

    def add_inside(path: Path) -> None:
        try:
            relative = path.relative_to(repo_top)
        except ValueError:
            return
        pathspecs.add(relative.as_posix() or ".")

    for index, resolved_root in enumerate(resolved_roots):
        try:
            resolved_root.relative_to(repo_top)
        except ValueError:
            # A synthetic/free-constructed lane can carry a root outside the
            # repository even though the loader refuses one. It selects
            # nothing in a repository-top diff, so it adds no pathspec.
            continue
        add_inside(resolved_root)
        if index < len(declared_roots):
            add_inside(
                Path(os.path.normpath(project_root / declared_roots[index]))
            )

    inside_roots = tuple(
        root for root in resolved_roots if root.is_relative_to(repo_top)
    )
    for key in file_keys:
        lexical = repo_top / key
        try:
            resolved = lexical.resolve()
        except (OSError, RuntimeError):
            continue
        if any(resolved.is_relative_to(root) for root in inside_roots):
            add_inside(lexical)

    return tuple(sorted(pathspecs))


def _request_base_diff_args(
    lane: Lane,
    *,
    repo_top: Path,
    project_root: Path,
    base_rev: str,
    head_rev: str,
) -> tuple[str, ...]:
    """The request-base ``git diff`` argv shared by every judged-path
    call site (B558); see :func:`_request_base_diff_pathspecs` for the
    rename rule and the empty-pathspec fallback."""
    pathspecs = _request_base_diff_pathspecs(
        lane, repo_top=repo_top, project_root=project_root
    )
    if not pathspecs:
        return ("diff", "--unified=0", base_rev, head_rev)
    return (
        "diff",
        "--unified=0",
        "--no-renames",
        base_rev,
        head_rev,
        "--",
        *pathspecs,
    )


def _record_statement_position_helper(
    sink: list[Helper],
) -> Callable[[HelperInvocation], None]:
    """The one place an adapter-layer :class:`HelperInvocation` becomes a
    wire-layer :class:`~assay.verdict.Helper` (B047 item 5, A-397).

    **The ROLE is supplied here, not by the adapter.** `HelperInvocation`
    deliberately carries no role: it records what ran, and it is returned by
    exactly one protocol method, so which of `HELPER_ROLES` it belongs to is
    a fact of the CALL SITE rather than of the adapter's answer. Letting an
    adapter name its own role would let it claim `mutation-sites` from a
    coverage hook, and `Verdict._check_helpers` would then demand an R2
    payload for work that produced an R1 one -- a refusal naming the wrong
    thing. This is the same layering A-397 (c) records for the type split.

    A list sink rather than a single slot because the callback's own contract
    is "called once per invocation"; if that ever becomes twice, the
    duplicate is visible in `helpers` (and `_check_helpers` still passes)
    instead of being silently overwritten by whichever call came last.
    """

    def record(invocation: HelperInvocation) -> None:
        sink.append(
            Helper(
                role="statement-positions",
                tool=invocation.tool,
                resolved_path=invocation.resolved_path,
                identity=invocation.identity,
            )
        )

    return record


def evaluate_r1(
    lane: Lane,
    *,
    repo: Path,
    project_root: Path,
    base: str | None,
    adapter: LanguageAdapter,
    resolved_base: str | None = None,
    on_base_resolved: Callable[[str], None] | None = None,
    on_added_resolved: Callable[[diff.AddedLines], None] | None = None,
    profile: CoverageProfile | None = None,
    remaining: git.Remaining | None = None,
    sensitive_values: Sequence[str] = (),
    on_helper_invoked: Callable[[HelperInvocation], None] | None = None,
    diagnostics: "TextIO | None" = None,
) -> Claim:
    """The R1 step (A-090, A-094): P02's two measurability guards, then
    P03's ``EMPTY_COVERAGE`` guard, short-circuiting on the first that trips
    -- then the four-way union (:func:`assay.evaluate.evaluate_coverage`).

    Mirrors :func:`execute_command`'s own contract: never raises for a
    JUDGED outcome. Every :class:`~assay.errors.AssayError` this function's
    own guard sequence can raise -- P02's two measurability guards, P03's
    ``EMPTY_COVERAGE`` guard, a broken coverage artifact
    (``FORMAT_MISMATCH``, ``UNREADABLE_ARTIFACT``), a git failure resolving
    the base or diffing it (``GIT_FAILED``), an adapter that cannot bind
    itself to this project (``BAD_LANE_CONFIG`` -- A-404's
    :meth:`~assay.adapters.base.LanguageAdapter.for_project`, e.g. a Go lane
    whose ``cwd`` sits in no Go module), an ``evaluate_coverage``
    normalized-key collision, or an expected filesystem/Unicode failure
    reading a source file's text (``UNREADABLE_ARTIFACT``) -- is caught and
    returned as a complete R1 :class:`~assay.verdict.Claim` carrying that
    exact status and reason_code (P17 work item 6, closing three of sol's
    "permanently unreachable" pairs, A-O15/STATE.md; P20 work item 5 widens
    this to every EXPECTED failure after HEAD is known, not only the ones
    upstream of :func:`~assay.evaluate.evaluate_coverage`). NO ``coverage``
    payload accompanies any of them -- omitted, not zeroed (A-025 for the
    three ``NO_MEASUREMENT`` causes; A-136 for the ``ERROR`` ones, which are
    payload-free by construction regardless of cause). Only a
    non-:class:`AssayError` exception (a genuine programmer error) still
    propagates uncaught -- this function never invents a generic PASS/ERROR
    fallback for one.

    *lane.judge* must be fully resolved for R1 (every field
    ``JUDGE_FIELDS_BY_RIGOR["R1"]`` names) -- guaranteed by
    :mod:`assay.config`'s loader for any lane that actually declares R1
    rigor, which is the only way a caller should reach this function.
    *base* is the declared comparison ref, exactly as ``judge.base``
    declares it. *resolved_base* is an optional full commit already resolved
    against the consumer repository before a P22 snapshot was materialized
    (B101 P1); when supplied, the base-is-HEAD guard consumes it directly
    (:func:`~assay.measurability.check_resolved_base_is_head`) and *base* is
    not read at all, because the snapshot carries no symbolic refs and must
    not be asked an ancestry question (``merge-base``, a merge ``HEAD``'s
    parents) it may not be able to answer. ``None`` keeps the resolving
    :func:`~assay.measurability.check_base_is_head` path for a direct caller
    in a full repository. The two values remain separate so the recorded
    judgment is the resolved commit, never the declaration.

    *profile* (P20): when given, it is the artifact :func:`run_lane` already
    consumed and parsed through its own single-owner reservation -- used
    directly and NEVER reread. ``None`` (the default; :mod:`assay.canary`'s
    existing call site relies on this) makes this function read it itself
    via :func:`assay.coverage.read_coverage_artifact` under the SAME bounded
    safe-I/O discipline, exactly as before.

    *on_base_resolved* (P17), if given, is called EXACTLY ONCE with the
    resolved full base commit (:attr:`~assay.measurability.ResolvedBase.
    base_rev`) the moment the base-is-HEAD guard produces it -- never on a
    path where that guard itself trips. This is
    how :func:`run_lane` builds ``judgment.resolved.base`` (V5-1 hoisted it out
    of ``judgment.r1``; P16's "the FULL
    resolved comparison commit, never the lane's own possibly-symbolic
    ``base`` ref") WITHOUT this function's own signature or return type
    changing: :mod:`assay.canary` calls this function directly today and
    expects a bare :class:`~assay.verdict.Claim` back, so a second return
    value is not available here, and re-resolving the base a second time
    the caller's own side would violate O2's "the comparison base resolves
    once" -- an additive, default-``None`` callback is the only channel
    that satisfies both constraints simultaneously.

    *on_added_resolved* (P18), the identical mechanism one field over: if
    given, called EXACTLY ONCE with the resolved
    :class:`~assay.diff.AddedLines` the moment
    :func:`assay.diff.parse_added_lines` produces it -- never on a path
    where an earlier guard (including the coverage-artifact-specific ones
    this function alone owns) trips first. This is how :func:`run_lane`
    lets a DECLARED R2 reuse R1's own resolved diff instead of diffing the
    same ``base``..``HEAD`` pair a second time, for the identical
    frozen-signature reason *on_base_resolved* exists: :mod:`assay.canary`
    already depends on this function returning a bare :class:`Claim`.

    **wave-1 §4/§5 (A-258/A-259/A-260).** ``judge.mode`` (absent means
    ``"changed_lines"``) dispatches to :func:`~assay.evaluate.
    evaluate_coverage` (unchanged shape) or to the whole-target mode's
    :func:`~assay.evaluate.evaluate_targets`, which has no base and no
    diff: neither *on_base_resolved* nor *on_added_resolved* is ever called
    on that path, and *base* itself is not read at all. ``judge.
    require_branch`` (absent means ``False``) is a MEASURABILITY guard --
    checked once, beside :func:`~assay.coverage.check_empty_coverage`,
    before mode dispatch, never inside either evaluate function -- so an
    artifact whose branch capability is ``"unavailable"`` renders
    ``NO_MEASUREMENT``/``BRANCH_UNAVAILABLE`` regardless of which mode was
    declared.
    """
    judge = lane.judge
    effective_mode = judge.mode if judge.mode is not None else "changed_lines"
    effective_require_branch = (
        judge.require_branch if judge.require_branch is not None else False
    )
    try:
        measurability.check_dirty_tree(repo, judge.source_root_paths, remaining=remaining)

        resolved = None
        if effective_mode == "changed_lines":
            if resolved_base is None:
                resolved = measurability.check_base_is_head(
                    repo, base, remaining=remaining
                )
            else:
                resolved = measurability.check_resolved_base_is_head(
                    repo, resolved_base, remaining=remaining
                )
            if on_base_resolved is not None:
                on_base_resolved(resolved.base_rev)

        if profile is None:
            profile = coverage.read_coverage_artifact(
                project_root,
                judge.coverage.artifact,
                declared_format=judge.coverage.format,
                producer=judge.coverage.producer,
                normalizer=adapter.normalize_coverage_text,
            )
        coverage.check_empty_coverage(profile)
        _announce_contradictory_branch_records(profile, diagnostics=diagnostics)

        if effective_require_branch and derive_branch_capability(profile) == "unavailable":
            raise AssayError(
                "judge.require_branch is true but the coverage artifact's "
                "branch capability is 'unavailable' -- this format cannot "
                "report branch arcs at all, so judging on lines alone would "
                "be exactly the silent rigor downgrade require_branch "
                "exists to refuse",
                outcome=Outcome.NO_MEASUREMENT,
                reason_code=ReasonCode.BRANCH_UNAVAILABLE,
            )

        repo_top = git.repo_top(repo, remaining=remaining)

        # (P27 re-carve, A-404/DA-8) Bind the adapter to THIS project, once,
        # before anything reads the profile. An adapter may need a fact that
        # lives in the project's own layout rather than in the lane file --
        # Go's module path, in its `go.mod`, which DESIGN-GUIDE §5 requires
        # assay to READ rather than accept as a declared literal. The core
        # supplies the two anchors it already holds and takes an adapter
        # back; every adapter but Go returns itself.
        #
        # The position is load-bearing in three ways. It is BEFORE the key
        # join, the statement oracle and both evaluate modes, so all four
        # receive the same object and cannot resolve a key differently from
        # one another (A-385/A-367: there is ONE join). It is after
        # `repo_top`, which is half of what the member needs. And it rebinds
        # the local name rather than passing the derived adapter to one
        # callee, because a second, unbound adapter still in scope is exactly
        # how the two spellings would drift apart again.
        #
        # Note again what is NOT here: no language name, no format test. The
        # core does not know that `go.mod` exists.
        adapter = adapter.for_project(repo_top=repo_top, project_root=project_root)

        # (P27 re-carve, A-217/A-239/A-392) The statement-attribution
        # correction, for an adapter whose coverage format reports something
        # coarser than statement truth -- today, Go alone. It sits HERE, and
        # the position is load-bearing in both directions: after
        # `check_empty_coverage` (an empty artifact is a measurability
        # verdict, not a thing to correct, and running a subprocess over
        # nothing would be work with no subject) and after `repo_top` is
        # resolved (the oracle reads real source files), but BEFORE the mode
        # fork, because BOTH modes judge the same profile and a correction
        # applied on one path only would be exactly the drift A-385 rules
        # against one layer down.
        #
        # Note what is NOT here: any test of the adapter's name, or of the
        # coverage format. `evaluate.py` never branches on a language and
        # neither does this; the adapter's own declared
        # `requires_statement_attribution` is the whole condition
        # (DESIGN-GUIDE §11).
        if adapter.requires_statement_attribution:
            profile = _attribute_statements_for_lane(
                profile,
                adapter,
                repo_top=repo_top,
                project_root=project_root,
                remaining=remaining,
                sensitive_values=sensitive_values,
                on_helper_invoked=on_helper_invoked,
            )

        if effective_mode == "whole_target":
            result = evaluate_targets(
                profile=profile,
                adapter=adapter,
                repo_top=repo_top,
                project_root=project_root,
                targets=judge.targets or (),
                source_root_paths=judge.source_root_paths,
                fail_under=judge.fail_under,
                allow_excluded=judge.allow_excluded,
                # B074: absent means False, resolved here beside
                # `effective_mode`/`effective_require_branch` -- the loader
                # stores what the file said and this is the one place the
                # effective policy is derived.
                allow_test_path_targets=(
                    judge.allow_test_path_targets
                    if judge.allow_test_path_targets is not None
                    else False
                ),
            )
        else:
            diff_text = git.run(
                repo,
                *_request_base_diff_args(
                    lane,
                    repo_top=repo_top,
                    project_root=project_root,
                    base_rev=resolved.base_rev,
                    head_rev=resolved.head_rev,
                ),
                remaining=remaining,
            )
            added = diff.parse_added_lines(diff_text)
            if on_added_resolved is not None:
                on_added_resolved(added)

            def read_source_text(path: str) -> str:
                return _read_bounded_source_text(repo_top, path, why="coverage classification")

            result = evaluate_coverage(
                added=added,
                profile=profile,
                adapter=adapter,
                repo_top=repo_top,
                project_root=project_root,
                source_root_paths=judge.source_root_paths,
                source_root_files=_source_root_file_keys(
                    judge.source_roots,
                    repo_top=repo_top,
                    project_root=project_root,
                ),
                fail_under=judge.fail_under,
                allow_excluded=judge.allow_excluded,
                read_source_text=read_source_text,
            )
    except AssayError as exc:
        # (B053/A-409) The message this claim is about to drop -- which file,
        # which key collision, which adapter could not bind -- goes to the
        # caller's diagnostics stream before it is lost. `diagnostics`
        # defaults to `None`, so :mod:`assay.canary`'s two internal
        # `evaluate_r1` calls stay silent: a variant's R1 refusal is a step
        # inside the canary mechanism, not the lane's own refusal, and
        # announcing it would attribute the variant's cause to the lane.
        detail = announce_refusal(exc, diagnostics=diagnostics)
        return Claim(
            rigor="R1",
            source="computed",
            status=exc.outcome,
            verified_by_assay=True,
            reason_code=exc.reason_code,
            detail=detail.text if detail else None,
            detail_dropped_bytes=detail.dropped_bytes if detail else None,
        )

    return Claim(
        rigor="R1",
        source="computed",
        status=result.outcome,
        verified_by_assay=True,
        reason_code=result.reason_code,
        coverage=Coverage(
            covered=result.covered,
            executable=result.executable,
            pct=result.pct,
            considered=result.considered,
            exclusion_capability=result.exclusion_capability,
            missing_lines=result.missing_lines,
            files_missing_coverage=result.files_missing_coverage,
            unclassified_lines=result.unclassified_lines,
            files_with_unclassified_lines=result.files_with_unclassified_lines,
            excluded_lines=result.excluded_lines,
            files_with_excluded_lines=result.files_with_excluded_lines,
            branches_covered=result.branches_covered,
            branches_total=result.branches_total,
            branch_capability=result.branch_capability,
            missing_branch_lines=result.missing_branch_lines,
            files_with_missing_branch_lines=result.files_with_missing_branch_lines,
        ),
    )


def _lane_declared_evidence(lane: Lane) -> tuple[EvidenceDeclaration, ...]:
    """The lane's own authoritative ordered evidence identities (P26/A-213) --
    derived from ``lane.judge.evidence``, never from a caller-supplied
    default. Empty exactly when the lane declares none at all.
    """
    judge = lane.judge
    if judge is None or judge.evidence is None:
        return ()
    return tuple(
        EvidenceDeclaration(source=item.source, key=item.key) for item in judge.evidence
    )


def _require_evidence_bound_to_lane(
    lane: Lane,
    declared_evidence: tuple[EvidenceDeclaration, ...],
    evidence: tuple[Evidence, ...],
) -> None:
    """Refuse before any Git/plan/adapter/command work (P26/A-213) unless
    BOTH *declared_evidence* and *evidence* are exactly the lane's own
    authoritative ordered identities.

    An unchecked empty-tuple default at a runner/assembly boundary is a
    shadowing default (AGENTS.md §4.2a): it can silently substitute for
    declarations the lane already names. Empty is legal only when the lane's
    own derived source is itself empty.
    """
    authoritative = [item.identity for item in _lane_declared_evidence(lane)]
    declared_identities = [item.identity for item in declared_evidence]
    if declared_identities != authoritative:
        raise AssayError(
            f"lane {lane.name!r} declares evidence {authoritative} but was "
            f"called with declared_evidence {declared_identities} -- refusing "
            f"before any work",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    resolved_identities = [item.identity for item in evidence]
    if resolved_identities != authoritative:
        raise AssayError(
            f"lane {lane.name!r} declares evidence {authoritative} but was "
            f"called with evidence {resolved_identities} -- refusing before "
            f"any work",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )


def assemble_verdict(
    *,
    lane: Lane,
    commit: str,
    result: CommandResult,
    claims: tuple[Claim, ...],
    assay_version: str,
    judge_provenance: JudgeProvenance | None = None,
    evidence: tuple[Evidence, ...] = (),
    declared_evidence: tuple[EvidenceDeclaration, ...] = (),
    mutation_claim: Claim | None = None,
    judgment: Judgment | None = None,
    ended: str | None = None,
    env_effective_incomplete: bool = False,
    helpers: tuple[Helper, ...] = (),
    worktree_integrity: WorktreeIntegrity | None = None,
) -> Verdict:
    """Final verdict assembly (A-094): separable from :func:`execute_command`.

    Takes the WHOLE ``claims`` tuple (not just R0's), timing and the resolved
    plan from *result*. P05 inserts its own R1 evaluation between calling
    :func:`execute_command`/:func:`build_r0_claim` and calling this function,
    and passes ``claims=(r0_claim, r1_claim)`` -- no restructuring of this
    function required (A-094's whole point). P10 (this addition) is the same
    shape one level over: *evidence* and *declared_evidence* default to empty
    tuples, so every existing caller (through P09) is unaffected, and a
    caller that has resolved attested evidence (:func:`assay.attestation.
    load_attested_evidence`) passes it straight through without this
    function needing to know anything about HOW it was produced.

    Refuses (``ERROR``/``BAD_LANE_CONFIG``) BEFORE constructing a
    :class:`~assay.verdict.Verdict` if *claims* does not cover every level in
    ``lane.rigor``, or if *evidence* does not cover *declared_evidence*
    exactly -- this build (through P04) only ever passes an R0 claim, so a
    lane declaring ``rigor = ["R0", "R1"]`` is refused here rather than
    reaching :class:`~assay.verdict.Verdict`'s own internal invariant, which
    raises a bare ``ValueError`` no caller catches; the identical reasoning
    applies to a caller that declares evidence it never resolved (or resolves
    evidence it never declared). Deliberately placed here rather than in
    ``cli.py``: this module is in every later producer package's
    ``scope.touch`` (P05, P08, P09, P10...), so the guard self-obsoletes --
    once a package supplies the missing claim or evidence, ``missing`` is
    empty and this never fires for that identity again, with no file only
    this package could touch left to update.

    *mutation_claim* (P12, A-119) is the R2 wiring, the same shape one more
    level over: an optional :class:`~assay.verdict.Claim` -- built by
    :func:`assay.mutation.build_mutation_claim`, this function never
    constructs one itself, matching how *evidence*/*declared_evidence* are
    threaded through without this function owning their internals -- that,
    when given, is appended to *claims* before every check below runs, so a
    caller building ``claims=(r0_claim, r1_claim)`` does not also have to
    remember to fold the R2 claim into that tuple by hand. Passing a
    *mutation_claim* whose own ``rigor`` already appears in *claims* is
    refused the same way a duplicate rigor level is refused anywhere else in
    this project (:class:`~assay.verdict.Verdict`'s own
    ``_check_claims_cover_declared_rigor``) -- constructing the combined
    tuple and letting that existing check catch it, rather than a bespoke
    second one here.

    *judgment* (P16) is the resolved judge policy behind whichever claims
    rendered a real computed judgment -- built entirely by the CALLER (this
    function does not resolve source roots, coverage format, or a
    comparison commit itself) and passed straight through. ``scope`` and
    ``enforcement`` need no such parameter: both are already static *lane*
    attributes, so this function derives them from *lane* on every call,
    the same way ``argv_declared``/``env_declared`` already come from
    *result.plan*. When *claims* (after folding in *mutation_claim*)
    contains an R1 claim carrying a ``coverage`` payload but *judgment*
    supplies no ``r1`` policy, this function refuses
    (``ERROR``/``BAD_LANE_CONFIG``) before construction -- the identical
    reasoning as the missing-claims/missing-evidence guards above: a bare
    ``ValueError`` from :class:`~assay.verdict.Verdict` itself is not an
    ``AssayError`` and no caller catches it.

    The verdict's own ``outcome`` and ``reason_code`` are otherwise DERIVED
    from ``claims`` AND ``evidence`` together via :func:`~assay.verdict.rollup`
    (A-023), never chosen independently -- :class:`~assay.verdict.Verdict`
    would refuse a mismatch anyway, but deriving it here means this function
    cannot construct one. An ``ERROR``/``UNREADABLE_ARTIFACT`` evidence entry
    (a broken attestation, A-110) outranks every claim's own status the same
    way it would if it were a claim -- ``rollup`` does not distinguish which
    array a status came from, matching :class:`~assay.verdict.Verdict`'s own
    ``_check_outcome_agrees_with_rollup``.

    *ended* (P17, O2) overrides ``result.ended`` for the verdict's own
    ``ended`` timestamp -- ``started`` always stays ``result.started``.
    Every caller through P16 leaves it ``None`` (``result.ended`` is R0's
    own, and R0 was the only work done), so behaviour is unchanged for all
    of them. :func:`run_lane` passes the real timestamp taken AFTER R1
    evaluation completes: "verdict timing encloses command plus R1
    judgment" (O2) means the window a consumer sees must cover BOTH steps,
    not just R0's, and R1 has no started/ended of its own in schema v3 to
    carry that separately (there is exactly one ``started``/``ended`` pair
    per verdict) -- widening the ONE pair this function already emits is
    the only way to make that honest without a schema change P16 already
    closed the book on.
    """
    _require_evidence_bound_to_lane(lane, declared_evidence, evidence)
    claims = claims if mutation_claim is None else (*claims, mutation_claim)
    covered = {claim.rigor for claim in claims}
    missing = [level for level in lane.rigor if level not in covered]
    if missing:
        raise AssayError(
            f"lane {lane.name!r} declares rigor {list(lane.rigor)} but this "
            f"assay build only computed claims for {sorted(covered)} -- "
            f"{missing} evaluation lands in a later package. Refusing before "
            f"constructing an incomplete verdict.",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    r1_claim = claim_for(claims, "R1")
    r1_judged = claim_carries(r1_claim, "coverage")
    judgment_r1 = None if judgment is None else judgment.r1
    if r1_judged and judgment_r1 is None:
        raise AssayError(
            f"lane {lane.name!r} rendered an R1 claim carrying a coverage "
            f"payload, but no judgment.r1 policy was supplied -- an "
            f"independent consumer cannot re-derive R1's status from "
            f"coverage alone. Refusing before constructing an incomplete "
            f"verdict.",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    # (B047 item 5) The same guard shape as the two above, for the same
    # reason: `Verdict._check_helpers` raises a bare `ValueError` on a
    # helper with no correspondingly-judged claim, and no caller catches
    # one. Refusing here is LOUD and names the wiring defect. It is
    # deliberately a refusal rather than a filter, and reaching it is a BUG
    # in this module rather than anything a consumer did: the two legitimate
    # ways to end up holding a helper whose claim has been voided both drop
    # the entry themselves, at the site that took the payload away --
    # `_replace_highest_higher_rigor_claim_with_git_failed` for the
    # cleanup-only failure, and `_run_prepared_lane`'s own R1 claim site for
    # a judge that refused after the oracle ran (A-407). A filter HERE would
    # cover both of them and swallow a genuine wiring defect with them,
    # which is the one thing this guard exists to catch.
    unsupported = sorted(
        {
            helper.role
            for helper in helpers
            if helper.role not in supported_helper_roles(claims)
        }
    )
    if unsupported:
        raise AssayError(
            f"lane {lane.name!r} recorded helper role(s) {unsupported} but "
            f"rendered no claim carrying the payload each requires -- a "
            f"helpers[] entry exists because it produced a claim payload, so "
            f"this pairing describes work that judged nothing. Refusing "
            f"before constructing an incomplete verdict.",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    statuses = [claim.status for claim in claims]
    statuses.extend(item.status for item in evidence)
    outcome = rollup(statuses)
    reason_code = None
    if outcome is not Outcome.PASS:
        reason_code = next(
            item.reason_code for item in (*claims, *evidence) if item.status is outcome
        )
    plan = result.plan
    return Verdict(
        lane=lane.name,
        commit=commit,
        outcome=outcome,
        reason_code=reason_code,
        started=result.started,
        ended=result.ended if ended is None else ended,
        assay_version=assay_version,
        judge_provenance=judge_provenance,
        declared_rigor=lane.rigor,
        declared_evidence=declared_evidence,
        argv_declared=plan.argv_declared,
        argv_appended=plan.argv_appended,
        argv_effective=plan.argv_effective,
        env_declared=plan.env_declared,
        env_effective=plan.env_effective,
        env_passthrough=plan.env_passthrough,
        env_effective_incomplete=env_effective_incomplete,
        scope=lane.scope,
        enforcement=lane.enforcement,
        result_stdout_tail=result.stdout_tail,
        result_stderr_tail=result.stderr_tail,
        result_stdout_dropped_bytes=result.stdout_dropped_bytes,
        result_stderr_dropped_bytes=result.stderr_dropped_bytes,
        judgment=judgment,
        claims=claims,
        evidence=evidence,
        # (B047 item 5, A-230a) OMISSION is the empty case: a run that
        # invoked no helper has no `helpers` key at all, never `helpers: []`.
        # Every non-Go lane in this build lands here, which is what keeps
        # `test_cli_run.py`'s `"helpers" not in document` control true
        # (A-395) while the Go lane's parallel test asserts the opposite.
        helpers=helpers or None,
        snapshot_policy=_verdict_snapshot_policy(lane),
        worktree_integrity=worktree_integrity,
        # (B043) Straight from the loaded lane, at the SINGLE verdict
        # construction site every producer path funnels through -- normal
        # completion, `refuse_lane`, and every CLI refusal branch alike. A
        # lane that declared no cwd records none: `None` here is absent on
        # the wire, never `"."` (A-051).
        cwd_declared=lane.cwd,
    )


def _coverage_artifact_is_tracked(
    repo: Path, project_root: Path, artifact: str, *, remaining: git.Remaining | None = None
) -> bool:
    """True when the project-relative *artifact* is already tracked by git
    (P17 work item 3, closing sol finding 6's coverage-artifact half):
    measurement output has no business being committed, and this run is
    about to overwrite it (A-140's own consequence: the declared artifact
    must be git-ignored or absent).

    The symlink/non-regular-destination half of the OLD check is now owned
    by :func:`assay.safeio.reserve_output` itself (P20) -- constructing the
    reservation already refuses those before this function is even called,
    so this is the one remaining fact only git can answer.
    """
    artifact_path = project_root / artifact
    tracked = git.run(repo, "ls-files", "--", str(artifact_path), remaining=remaining)
    return bool(tracked.strip())


def refuse_lane(
    lane: Lane,
    *,
    commit: str,
    status: Outcome,
    reason_code: ReasonCode,
    argv_append: Sequence[str] = (),
    passthrough_source: Mapping[str, str] | None = None,
    project_prefix: PurePosixPath | None = None,
    infrastructure_source: Path | None = None,
    infrastructure_environment: Mapping[str, str] | None = None,
    assay_version: str,
    judge_provenance: JudgeProvenance | None = None,
    evidence: tuple[Evidence, ...] = (),
    declared_evidence: tuple[EvidenceDeclaration, ...] = (),
    clock: Clock = _utc_now,
    detail: RefusalDetail | None = None,
) -> Verdict:
    """Refuse the WHOLE invocation before the lane's own command ever
    starts (work items 3/5): the command's own :class:`CommandPlan` is
    still resolved and recorded (A-036 -- a refused run is not an
    unrecorded one), but *process_runner* is never called. EVERY declared
    rigor level renders the exact SAME ``(status, reason_code)``: one root
    cause stopped the whole run, never several independently-derived
    stories about the same fact -- and none carries a payload, which a
    ``NO_MEASUREMENT`` claim (A-025) and an ``ERROR`` claim (A-136) both
    already require unconditionally.

    The claim set is built from ``lane.rigor`` itself rather than from a
    "which levels did this build wire up" flag (A-139): the ONE thing
    :func:`assemble_verdict` demands is a claim per DECLARED level, so
    deriving the tuple from the declaration is what makes this function
    total -- it can honestly refuse an ``R2``/``R3`` lane this build
    cannot evaluate, which is exactly the terminal path :mod:`assay.cli`
    used to let escape as a bare :class:`~assay.errors.AssayError` with no
    artifact at all even though ``HEAD`` was already known (work item 3's
    "every later terminal path must emit a complete artifact").

    Public, unlike the rest of this module's helpers, because
    :mod:`assay.cli` is the caller that owns the registry-capability
    refusals (work item 2) and must render them as artifacts here rather
    than re-deriving the shape itself.

    *project_prefix* (A-193) is the refusing caller's own repo-relative
    project identity, when it HAS one -- :func:`run_lane`'s direct pre-run
    dirty-tree refusal does, and passes it. It stays ``None`` by default
    precisely for :mod:`assay.cli`'s pre-adapter refusal, which happens
    before repository identity has entered that API at all: an honest
    absence, never an invented ``.``.

    *evidence*/*declared_evidence* (P26/A-213) are bound to
    ``lane.judge.evidence`` BEFORE the plan is even resolved: a refused run
    still owes every declared evidence identity a complete artifact entry.
    """
    _require_evidence_bound_to_lane(lane, declared_evidence, evidence)
    env_effective_incomplete = False
    try:
        plan = resolve_command_plan(
            lane,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=project_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
        )
    except AssayError:
        # (B025) This call exists only to RECORD the attempted plan on an
        # ALREADY-DECIDED refusal (A-036) -- every raise inside
        # `resolve_command_plan` is over its own infrastructure/
        # `env_passthrough` declarations (BAD_LANE_CONFIG), so a failure
        # here means the infrastructure declaration itself, not *status*/
        # *reason_code* above, is what's unresolvable. The caller's own
        # refusal cause must still produce an artifact, so this falls back
        # to what's always safe to record -- argv never touches
        # infrastructure -- and reports env_effective as exactly `lane.env`
        # (the one thing known for certain, never infrastructure or
        # `env_passthrough` values, neither of which could be safely
        # completed), flagged honestly incomplete rather than invented.
        argv_effective = tuple(lane.argv) + tuple(argv_append)
        plan = CommandPlan(
            argv_declared=tuple(lane.argv),
            argv_appended=tuple(argv_append),
            argv_effective=argv_effective,
            env_declared=MappingProxyType(dict(lane.env)),
            env_effective=MappingProxyType(dict(lane.env)),
            env_passthrough=lane.effective_env_passthrough,
            allow_argv_append=lane.allow_argv_append,
            budget_seconds=lane.budget_seconds,
            project_prefix=project_prefix,
        )
        env_effective_incomplete = True
    return _refuse_lane_with_plan(
        lane,
        commit=commit,
        plan=plan,
        env_effective_incomplete=env_effective_incomplete,
        status=status,
        reason_code=reason_code,
        assay_version=assay_version,
        judge_provenance=judge_provenance,
        evidence=evidence,
        declared_evidence=declared_evidence,
        clock=clock,
        detail=detail,
    )


def _refuse_lane_with_plan(
    lane: Lane,
    *,
    commit: str,
    plan: CommandPlan,
    status: Outcome,
    reason_code: ReasonCode,
    assay_version: str,
    judge_provenance: JudgeProvenance | None = None,
    evidence: tuple[Evidence, ...] = (),
    declared_evidence: tuple[EvidenceDeclaration, ...] = (),
    clock: Clock = _utc_now,
    env_effective_incomplete: bool = False,
    detail: RefusalDetail | None = None,
    worktree_integrity: WorktreeIntegrity | None = None,
) -> Verdict:
    """The identical shape :func:`refuse_lane` builds, given an
    ALREADY-RESOLVED *plan* (P23/A-193): the higher-rigor path resolves its
    one immutable plan before any dirt/HEAD/snapshot work, so a pre-baseline
    refusal must record that exact plan rather than resolving a second one
    (O1's "no repeated unit receives lane... as a source of command truth").

    *env_effective_incomplete* (B025) is `refuse_lane`'s own signal that
    *plan* is the degraded fallback built when infrastructure resolution
    itself failed -- always `False` for every OTHER caller, whose *plan* is
    always a real, fully-resolved one.

    *detail* (B053/A-428, A-439) is the refusing error's own sentence,
    already bounded by :func:`~assay.verdict.refusal_detail` -- normally the
    value :func:`announce_refusal` returned to the caller for the SAME error
    whose ``status``/``reason_code`` it is passing here. It goes onto EVERY
    declared level's claim, for the reason this function renders the same
    pair on every level: one root cause stopped the whole run, so one
    sentence explains every tier. It stays ``None`` for the callers that
    refuse from a decided ``(status, reason_code)`` with no refusing error
    behind it -- A-428's "absent when no refusal produced text".
    """
    started = clock()
    ended = clock()
    rigor_levels = tuple(lane.rigor)
    claims = tuple(
        Claim(
            rigor=level,
            source="computed",
            status=status,
            verified_by_assay=True,
            reason_code=reason_code,
            detail=detail.text if detail else None,
            detail_dropped_bytes=detail.dropped_bytes if detail else None,
        )
        for level in rigor_levels
    )
    result = CommandResult(
        plan=plan,
        outcome=status,
        reason_code=reason_code,
        returncode=None,
        started=iso_utc(started),
        ended=iso_utc(ended),
    )
    return assemble_verdict(
        lane=lane,
        commit=commit,
        result=result,
        claims=claims,
        assay_version=assay_version,
        judge_provenance=judge_provenance,
        evidence=evidence,
        declared_evidence=declared_evidence,
        env_effective_incomplete=env_effective_incomplete,
        worktree_integrity=worktree_integrity,
    )


# ---------------------------------------------------------------------------
# P23: exact reexecution integration -- the committed-snapshot state machine
# every lane declaring R1, R2, or R3 uses instead of the direct path above
# (A-189). isolation.py (P22) owns Git-object isolation/refusal; this module
# owns the plan/deadline/scratch seams and R0/R1's own orchestration,
# delegating R2 to mutation.py and R3 to canary.py -- both of which consume
# the ONE shared unit engine, :func:`_execute_snapshot_unit`, below.
# ---------------------------------------------------------------------------


def _resolved_project_prefix(repo_top: Path, project_root: Path) -> PurePosixPath:
    """*project_root*'s own normalized, repo-top-relative POSIX location --
    the ONE conversion the namespace map allows (``.`` at the repository
    root), written once and shared by BOTH dispatch states.

    Reviewer repair: the direct R0-only path resolved its plan without a
    prefix, so its :attr:`CommandPlan.project_prefix` read ``None`` -- the
    spelling A-193 reserves for "repository identity does not exist yet"
    (a pre-adapter :mod:`assay.cli` refusal, or a standalone helper). Direct
    :func:`run_lane` already knows both facts by the time it executes, so
    ``None`` there was a shadowing default in the exact sense AGENTS.md names:
    a literal standing in for a value with an authoritative source. Refusing
    a *project_root* outside its own repository is likewise a real check
    rather than an invented ``.``, and is the same containment the
    higher-rigor state machine's own step 1.2 already applies.
    """
    try:
        relative = project_root.resolve().relative_to(repo_top)
    except ValueError as exc:
        raise AssayError(
            f"the project root {project_root} is not contained by its own "
            f"repository top {repo_top}; a lane's command has no repo-relative "
            f"identity there",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        ) from exc
    return (
        PurePosixPath(".") if relative == Path(".") else PurePosixPath(relative.as_posix())
    )


def _require_exact_source_roots_tracked(
    *,
    repo: Path,
    commit: str,
    project_root: Path,
    project_prefix: PurePosixPath,
    source_roots: Sequence[str] | None,
    remaining: Callable[[], float] | None = None,
) -> None:
    """Refuse exact-file roots absent from the judged commit.

    Both ``assay run`` and ``assay plan`` resolve candidates from the committed
    snapshot. A file root that exists only in an ignored caller worktree would
    disappear there and could turn changed-line selection into a plausible
    zero-candidate result, so both entry points use this same check.
    """
    if source_roots is None:
        return
    for raw_root in source_roots:
        if not (project_root / raw_root).is_file():
            continue
        normalized = PurePosixPath(os.path.normpath(raw_root).replace(os.sep, "/"))
        repo_path = (project_prefix / normalized).as_posix()
        entry = git.tree_entry_info(repo, commit, repo_path, remaining=remaining)
        if entry not in (("100644", "blob"), ("100755", "blob")):
            raise AssayError(
                f"exact-file source root {raw_root!r} must name a tracked regular "
                f"file at judged commit {commit}; commit the file or choose a "
                f"tracked source path",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )


def _resolve_snapshot_worktree_integrity(
    *,
    repo: Path,
    repo_top: Path,
    project_root: Path,
    dirty_ignore: tuple[str, ...],
    allow_dirty: bool,
    remaining: Callable[[], float] | None = None,
) -> WorktreeIntegrity | None:
    """Apply P3's snapshot-only dirty-tree policy.

    ``git.dirty_paths`` is already repo-top-relative, so the project policy
    uses that same namespace. The lane file is always protected: it was loaded
    from the invoking working tree, and allowing a dirty copy would let the
    policy that decides which paths are ignored change after it was read.
    ``allow_dirty`` admits only the remaining unignored paths and records them
    separately; it never changes the commit identity or snapshot contents.
    """
    raw_dirty = git.dirty_paths(repo, remaining=remaining)
    # Git reports an untracked directory once from porcelain (``src/``) and
    # then reports its actual files from the explicit ls-files pass.  The
    # verdict vocabulary is a file/tree path, not a display directory marker;
    # retain the descendants when present and normalize a lone directory
    # marker before glob matching and wire construction.
    dirty = tuple(
        sorted(
            {
                path.rstrip("/")
                for path in raw_dirty
                if not (
                    path.endswith("/")
                    and any(
                        other != path and other.startswith(path)
                        for other in raw_dirty
                    )
                )
            },
            key=lambda path: path.encode("utf-8"),
        )
    )
    if not dirty:
        return None
    protected_path = (project_root / "assay.toml").resolve()
    try:
        protected = protected_path.relative_to(repo_top.resolve()).as_posix()
    except ValueError:
        protected = "assay.toml"
    if protected in dirty:
        raise AssayError(
            f"the loaded lane file {protected!r} is uncommitted; assay refuses "
            f"to judge a snapshot using a working-tree policy that may have "
            f"changed. Commit or stash it, then re-run",
            outcome=Outcome.NO_MEASUREMENT,
            reason_code=ReasonCode.DIRTY_TREE,
        )
    ignored = tuple(
        sorted(
            (
                path
                for path in dirty
                if any(fnmatch.fnmatchcase(path, pattern) for pattern in dirty_ignore)
            ),
            key=lambda path: path.encode("utf-8"),
        )
    )
    ignored_set = set(ignored)
    unignored = tuple(path for path in dirty if path not in ignored_set)
    if unignored and not allow_dirty:
        raise AssayError(
            f"{len(unignored)} unignored uncommitted file(s) in {repo} -- a "
            f"snapshot lane refuses to measure a tree whose changes are not "
            f"covered by isolation.dirty_ignore. Commit or stash them, or "
            f"re-run with --allow-dirty to record an explicit override. "
            f"Affected: {', '.join(unignored)}",
            outcome=Outcome.NO_MEASUREMENT,
            reason_code=ReasonCode.DIRTY_TREE,
        )
    overridden = tuple(sorted(unignored, key=lambda path: path.encode("utf-8")))
    return WorktreeIntegrity(
        ignored_dirty_paths=ignored,
        overridden_dirty_paths=overridden,
    )


def _snapshot_policy_for_lane(lane: Lane) -> IsolationConfig | None:
    """(B006a/A-269 WI-2, §3.3 item 1) The R0/R1+ isolation conditional,
    re-enforced HERE at the runner boundary.

    ``config.py``'s loader already enforces this identical rule
    (``_load_isolation_for_lane``) for every TOML-sourced lane; this is the
    SAME rule checked again because a caller may construct a public
    :class:`~assay.config.Lane` directly, bypassing the loader entirely
    (§3.5's own "a public directly-constructed Lane violates the R0/R1+
    isolation conditional"). Returns ``None`` -- never a fabricated
    repository default -- for a valid R0-only/no-isolation pair; returns
    ``lane.isolation`` BY IDENTITY (never copied or renormalised) for a
    valid R1+/isolation pair; raises ``ERROR``/``BAD_LANE_CONFIG`` for
    either impossible direct-constructor pairing.

    Called by :func:`run_lane` before it chooses between the direct R0-only
    path and :func:`_run_higher_rigor_lane`, and (WI-4) by
    ``assemble_verdict`` -- ONE helper, so the runner and the verdict
    producer can never disagree about which policy a lane carries.
    """
    higher_rigor = any(level != "R0" for level in lane.rigor)
    if higher_rigor:
        if lane.isolation is None:
            raise AssayError(
                f"lane {lane.name!r} declares rigor {list(lane.rigor)} but "
                f"isolation is None; R1/R2/R3 requires an explicit "
                f"snapshot_policy, and this runner never invents a "
                f"repository default for one",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        return lane.isolation
    if lane.isolation is not None:
        raise AssayError(
            f"lane {lane.name!r} declares rigor {list(lane.rigor)} (R0-only) "
            f"but isolation is {lane.isolation!r}; an R0-only lane runs no "
            f"snapshot and must not declare a policy for one",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )
    return None


def _verdict_snapshot_policy(lane: Lane) -> SnapshotPolicy | None:
    """(B006(a)/A-269 WI-4, §5.2) The WIRE ``snapshot_policy`` for *lane* --
    ``None`` exactly when :func:`_snapshot_policy_for_lane` returns
    ``None`` (an R0-only lane), and the closed-enum copy of
    ``lane.isolation`` otherwise. Called by :func:`assemble_verdict`, which
    is the SINGLE construction site every producer path -- normal
    completion, ``refuse_lane``, the attestation-timeout/adapter-refusal
    CLI branches, dirty-tree/HEAD-drift refusals, and the generic
    ``except AssayError`` mapping -- already funnels through, so this is
    the one place the runner and the verdict producer can never disagree
    about which policy a lane carries (the identical "one helper, not two
    copies that could drift" reasoning :func:`_snapshot_policy_for_lane`'s
    own docstring already gives).
    """
    policy = _snapshot_policy_for_lane(lane)
    if policy is None:
        return None
    return SnapshotPolicy(
        selection=policy.snapshot_selection,
        unsafe_symlink_omissions=(
            policy.unsafe_symlink_omissions
            if policy.snapshot_selection == "repository-minus-unsafe-symlinks"
            else None
        ),
        # (B041(b)) Omitted, never empty (A-051). A verdict carrying a
        # non-empty `link_paths` is stating that its snapshot was NOT purely
        # committed objects; a verdict carrying `[]` would be saying the same
        # thing as one carrying nothing, twice.
        link_paths=policy.link_paths or None,
    )


def _refuse_coverage_artifact_omission_collision(
    *,
    lane: Lane,
    snapshot_policy: IsolationConfig,
    project_prefix: PurePosixPath,
) -> None:
    """(B006a/A-269 WI-3, §3.4) **Public-API defence-in-depth** -- NOT a
    loadable-TOML preflight. A lane loaded from a real ``assay.toml`` cannot
    normally reach this branch at all: ``config._load_coverage`` already
    refuses a coverage artifact whose OWN spelling escapes the project root
    through a live symlink, at load time, long before any snapshot exists.
    This function exists for the shape that check cannot see -- a caller
    that builds the public frozen :class:`~assay.config.Lane` dataclass
    directly, bypassing the loader entirely, the same reachability §3.4
    grants ``_snapshot_policy_for_lane`` immediately above.

    Refuses ``ERROR``/``BAD_LANE_CONFIG`` when *lane*'s declared coverage
    artifact, converted to a repo-top-relative :class:`~pathlib.PurePosixPath`
    (never a string prefix, never a local :meth:`~pathlib.Path.resolve`
    against a commit namespace -- both would compare the wrong namespace or
    trust a filesystem fact this snapshot's own commit does not own), is
    equal to or beneath a declared unsafe-symlink omission. Without this
    check, B006(b)'s own missing-parent-chain creation could silently
    replace an omitted committed symlink with a generated ordinary
    directory the very first time the command's coverage artifact is
    reserved -- exactly the "ancestor of the coverage-artifact path" row
    §3.6's own outcome matrix names.

    Called ONCE per lane, by :func:`_run_higher_rigor_lane`, after
    ``isolation.prepare_snapshot`` has already returned (so every omission
    compared here already survived P22's own commit-tree validation: an
    unreadable declared target still fails ``GIT_FAILED`` and a declaration
    that turns out not to be a real unsafe symlink still fails
    ``BAD_LANE_CONFIG``, both from *inside* ``prepare_snapshot`` itself,
    never from this function) but BEFORE the first
    ``prepared.materialize()`` -- this is deliberately the very first thing
    that runs once a prepared snapshot exists, before any unit (baseline,
    mutant, or either canary half) ever touches a filesystem.

    A no-op in repository mode (there are no declared omissions to collide
    with) and for a lane with no declared coverage artifact at all -- an
    R2- or R3-only lane never reserves one.
    """
    if snapshot_policy.snapshot_selection != "repository-minus-unsafe-symlinks":
        return
    if lane.judge is None or lane.judge.coverage is None:
        return
    artifact_repo_path = PurePosixPath(
        (project_prefix / lane.judge.coverage.artifact).as_posix()
    )
    for omitted in snapshot_policy.unsafe_symlink_omissions:
        omitted_path = PurePosixPath(omitted)
        if artifact_repo_path.is_relative_to(omitted_path):
            raise AssayError(
                f"lane {lane.name!r}'s coverage artifact "
                f"{lane.judge.coverage.artifact!r} resolves to "
                f"{artifact_repo_path.as_posix()!r}, which is equal to or "
                f"beneath the declared unsafe-symlink omission {omitted!r}; "
                f"B006(b)'s coverage-artifact parent-directory creation "
                f"must never be allowed to silently replace an omitted "
                f"committed symlink with a generated directory",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )


def _relocate_source_roots(
    lane: Lane, *, project_root: Path, scratch_project_root: Path
) -> Lane:
    """*lane* with :attr:`~assay.config.JudgeConfig.source_root_paths`
    respelled against *scratch_project_root* instead of *project_root*
    (A-149) -- the ONE written copy of this respelling, shared by this
    module's own baseline/R2-target-discovery use and by
    :mod:`assay.canary`'s control/transform halves, rather than two
    independently drifting copies.

    ``source_root_paths`` are RESOLVED, ABSOLUTE directories or regular files
    under the CONSUMER's own project root; every judgement made inside a snapshot
    compares them against paths under THAT snapshot's own project root.
    Only ``source_root_paths`` needs respelling: every other path-bearing
    field a snapshot is judged through is already project-relative and
    resolved against whichever project root it is handed, and ``judge.base``
    is a revision, not a path.
    """
    judge = lane.judge
    relocated = tuple(
        scratch_project_root / root.relative_to(project_root)
        for root in judge.source_root_paths
    )
    return replace(lane, judge=replace(judge, source_root_paths=relocated))


@record
class SnapshotUnitResult:
    """One executed higher-rigor unit (P23): the real :class:`CommandResult`,
    the post-run Git-state verdict (``None`` when the snapshot is still
    clean and still names its own commit), and -- only when coverage was
    requested -- either the freshly parsed profile or the
    :class:`~assay.errors.AssayError` its own reservation/consume/parse
    raised.

    *baseline_equivalence*/*equivalence_error* (P34/§3.6) are the identical
    shape one field over, for R2's declared ``equivalence_artifact`` -- only
    populated when a caller passed one in. Unlike coverage's *profile_error*
    (which can be a parse failure among other things), *equivalence_error*
    is set for exactly ONE fact this dataclass's own producer distinguishes
    from a genuine consume failure: the baseline declared the artifact and
    its own command did not write it (A-279's "never a comparison against
    None" -- :func:`~assay.mutation.run_mutation` refuses that outright, so
    this is where the caller must resolve real bytes or stop before it).
    """

    result: CommandResult
    post_reason: ReasonCode | None
    profile: CoverageProfile | None
    profile_error: AssayError | None
    #: (B053/DA-R8) The FACTS behind ``post_reason``, carried out beside it for
    #: exactly the reason *profile_error* is: the refusal is composed where the
    #: fact is known and announced where the diagnostics stream is in scope,
    #: and this producer has the fact while :func:`_run_prepared_lane` has the
    #: stream. Empty/``None`` whenever ``post_reason`` is ``None``.
    post_dirty: tuple[str, ...] = ()
    post_observed_head: str | None = None
    baseline_equivalence: bytes | None = None
    equivalence_error: AssayError | None = None
    #: (B046) The raw bytes of an INGESTED mutation report, read through the
    #: same single-owner reservation the coverage artifact uses, or ``None``
    #: when the lane declared no ``judge.mutation.format``. Raw rather than
    #: parsed: parsing needs the lane's scope, which this layer does not have,
    #: and the reservation lives here, which the ingesting layer does not.
    mutation_report_bytes: bytes | None = None
    #: (B046/B555) ``ERROR``/``UNREADABLE_ARTIFACT`` when the command wrote no
    #: report at all, or whatever the reservation's own consume raised.
    mutation_report_error: AssayError | None = None
    #: (B245 U5a) The directory-artifact handle of a ``cargo-mutants-outcomes``
    #: lane, or ``None`` for every other lane. Its four-state value is read
    #: after the run by the R2 ingest; the run itself already consumed it.
    directory_report: _DirectoryReportHandle | None = None


def _execute_snapshot_unit(
    *,
    plan: CommandPlan,
    snapshot: "isolation.Snapshot",
    deadline: LaneDeadline,
    wants_coverage: bool,
    coverage_artifact: str | None,
    coverage_format: str | None,
    coverage_producer: str | None,
    process_runner: ProcessRunner,
    clock: Clock,
    coverage_normalizer: Callable[[str], str] | None = None,
    create_missing_parents: bool = False,
    #: (B078, round-1 blocker 1) The lane's opt-in structured-report
    #: declaration, or ``None`` -- and ``None`` is the default precisely
    #: because this function is the shared engine for three roles. The lane's
    #: own baseline R0 command is the only one B078 governs, so
    #: :func:`_run_prepared_lane`'s baseline call site is the only caller that
    #: passes this; :mod:`assay.canary`'s control/transform halves and
    #: :mod:`assay.mutation`'s candidates keep the default and are unchanged
    #: by construction. Deliberately NOT derived from a `Lane` here: this
    #: function never sees one, and giving it one so it could read the field
    #: itself is exactly how "only the R0 command" would stop being auditable
    #: from the call sites.
    result_report: ResultReportConfig | None = None,
    equivalence_artifact: str | None = None,
    kill_signal_artifact: str | None = None,
    mutation_artifact: str | None = None,
    #: (B245 U5a) The lane's ``judge.mutation.format``: only used to pick the
    #: artifact kind of *mutation_artifact* (``directory`` for cargo-mutants).
    mutation_format: str | None = None,
    #: (B064) The lane-wide progress stream, or ``None``. Passed ONLY by the
    #: lane's own baseline unit: :mod:`assay.canary`'s control/transform
    #: halves share this engine and deliberately stay silent, because R3
    #: per-attempt progress is B007's per-attempt identity to define (B064's
    #: own entry says so) and inventing a second one here would be the
    #: duplicate that entry exists to prevent.
    progress: "mutation.ProgressStream | None" = None,
    progress_heartbeat_seconds: float | None = None,
    progress_phase: str = "baseline",
    classify_resource_contention: bool = False,
    classify_r0_termination: bool = False,
) -> SnapshotUnitResult:
    """Run *plan* once inside *snapshot* -- the ONE engine the lane's own
    baseline, :mod:`assay.canary`'s control/transform halves, and (with its
    own copy of the post-run dirt/HEAD check, since a mutant additionally
    needs P22's replacement seam mid-flight) :mod:`assay.mutation`'s own
    workers all consume.

    Mirrors the direct path's own ordering one level down: reserve -> arm ->
    execute -> post-run dirt/HEAD check -> consume/parse. Reservation
    construction or a tracked-artifact check are PREREQUISITE failures and
    are RAISED -- the caller decides what "this unit could never even be
    attempted" means for its own claim scope. A post-run Git-state violation
    is reported via ``post_reason`` rather than raised, because only the
    caller knows whether an already-produced REAL R0 result (the lane's own
    baseline) must be preserved despite it (A-195, mirroring P20's own
    direct-path claim precedence one level down).

    *create_missing_parents* (B006(b)) defaults to ``False`` and is threaded
    straight to :func:`assay.safeio.reserve_output`'s own identically-named,
    identically-defaulted parameter -- this function's own default is never
    the thing that decides whether *snapshot*'s tracked-only checkout gets a
    generated parent directory. Every caller of this function DOES run
    entirely inside an ephemeral P22 snapshot (there is no other caller), so
    every one of them passes ``True`` explicitly; the default stays ``False``
    here anyway, rather than flipping it, so this function's own contract --
    read on its own, with no caller in view -- still says "does not create"
    until a caller affirmatively asks otherwise. A consumer's REAL worktree
    is never reachable through this function at all: *snapshot* is always
    :mod:`assay.isolation`'s own private, owned checkout.

    *equivalence_artifact*/*kill_signal_artifact* (P34/§3.6/§3.7) are the
    R2 baseline's own SQL-only artifact declarations, ``None`` for every
    other lane (identical disposition to *coverage_artifact* under
    ``wants_coverage``). Both get the SAME tracked-by-git refusal the
    coverage artifact already gets (§3.7's "either artifact tracked ...
    -> `runner._execute_snapshot_unit`"), checked here because a git-tracked
    status is a fact about the COMMIT, invariant across every later mutant's
    own single-blob-replacement snapshot of it -- one check at baseline time
    covers all of them. Only *equivalence_artifact* is reserved/armed/
    consumed: the baseline command is the lane's own ``apply && dump &&
    test`` run once (A-279), so its OWN dump is read here exactly like
    coverage's profile one field over; *kill_signal_artifact* names a file a
    PASSING baseline has no reason to write, so it gets the tracked check
    only, never a reservation.
    """
    # (B043) The commit-bound half of `cwd`'s contract, and the FIRST thing
    # checked -- before any reservation is constructed, because a lane whose
    # declared working directory is not in the snapshot cannot run at all and
    # reserving an output for it would be work done on behalf of a command
    # that will never start.
    #
    # `assay.config._load_lane_cwd` already proved the directory exists in the
    # INVOKING checkout; that says nothing about the resolved commit, and the
    # two genuinely differ -- an ignored or merely-untracked directory is
    # present there and absent from a snapshot built by `git read-tree`. This
    # is the check that can name the commit, so it is the one that does.
    #
    # Checked ONCE, here, for every unit this function runs: every later
    # snapshot a lane materialises (each R2 mutant's, each R3 canary half's)
    # is built from the SAME commit, so tracked-ness is invariant across them
    # -- the identical reasoning the tracked-artifact checks below already
    # state for themselves.
    # The question is answered from the COMMIT'S OWN TREE
    # (:attr:`isolation.Snapshot.tracked_directories`, the manifest that
    # `_plant_link_paths`' rule 2 already consults), never from the
    # filesystem. A filesystem test was the shipped implementation and was
    # WRONG: `link_paths` plants real symlinks into this tree after
    # `_verify` (A-370), so a lane declaring both `cwd = "deps"` and
    # `link_paths = ["deps"]` over an untracked, gitignored `deps/` made
    # `(project_root / "deps").is_dir()` answer True by following the link
    # back into the INVOKING CHECKOUT -- and the command then ran in the
    # consumer's real working tree, writing to it for real. The manifest
    # cannot be fooled that way: it is derived from the tree the commit
    # names and knows nothing about what is on disk.
    if plan.cwd_declared is not None:
        run_cwd = resolve_run_cwd(snapshot.project_root, plan)
        # `cwd_declared` is PROJECT-relative (A-145) and the manifest is
        # repo-top-relative, so the declared spelling is re-anchored here
        # rather than the two grammars being compared across each other.
        declared_in_tree = (
            plan.project_prefix or PurePosixPath(".")
        ) / plan.cwd_declared
        if declared_in_tree not in snapshot.tracked_directories:
            raise AssayError(
                f"the declared lane cwd {plan.cwd_declared!r} is not a "
                f"directory in the tree of commit {snapshot.commit} -- the "
                f"snapshot holds committed objects only (A-161), so a working "
                f"directory that exists in the checkout but is not tracked at "
                f"the resolved commit cannot be entered here. This is decided "
                f"from the commit's own manifest, so a path standing there in "
                f"the snapshot for some other reason (an isolation.link_paths "
                f"symlink, say) does not make it committed. Commit it, or drop "
                f"the cwd declaration.",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        # Defense in depth, and the enforcement of an already-STATED contract
        # clause ("symlink components are refused") that nothing was actually
        # checking. Unreachable by construction today -- a tracked directory
        # materialises as a real directory, and `_plant_link_paths` refuses to
        # link a tracked path at all -- which is exactly why it is cheap to
        # keep: if either of those two facts ever stops holding, the escape
        # this whole check exists to close comes back silently.
        if run_cwd.is_symlink():
            raise AssayError(
                f"the declared lane cwd {plan.cwd_declared!r} is a SYMLINK in "
                f"the snapshot of commit {snapshot.commit}; a lane's working "
                f"directory must be the committed directory itself, because a "
                f"link can point at content the commit does not name -- "
                f"including back into the invoking checkout.",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )

    reservation: safeio.OutputReservation | None = None
    if wants_coverage:
        assert coverage_artifact is not None and coverage_format is not None
        reservation = safeio.reserve_output(
            snapshot.project_root,
            coverage_artifact,
            limit=coverage.MAX_COVERAGE_ARTIFACT_BYTES,
            create_missing_parents=create_missing_parents,
        )
        if _coverage_artifact_is_tracked(
            snapshot.root, snapshot.project_root, coverage_artifact,
            remaining=deadline.remaining,
        ):
            reservation.close()
            raise AssayError(
                f"the declared coverage artifact {coverage_artifact!r} is "
                f"tracked by git inside the prepared snapshot -- "
                f"measurement output must not be committed",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        reservation.arm()

    equivalence_reservation: safeio.OutputReservation | None = None
    if equivalence_artifact is not None:
        equivalence_reservation = safeio.reserve_output(
            snapshot.project_root,
            equivalence_artifact,
            limit=mutation.MAX_EQUIVALENCE_ARTIFACT_BYTES,
            create_missing_parents=create_missing_parents,
        )
        if _coverage_artifact_is_tracked(
            snapshot.root, snapshot.project_root, equivalence_artifact,
            remaining=deadline.remaining,
        ):
            equivalence_reservation.close()
            if reservation is not None:
                reservation.close()
            raise AssayError(
                f"the declared equivalence_artifact {equivalence_artifact!r} "
                f"is tracked by git inside the prepared snapshot -- "
                f"measurement output must not be committed",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        equivalence_reservation.arm()

    # (B046) The INGESTED mutation report, reserved exactly as the coverage
    # artifact is and for the identical reason: the reservation is what makes
    # "the lane's own command wrote this, in this snapshot, during this run"
    # true by construction rather than by hope. Without it a report committed
    # into the repository, or left behind by an earlier run, would satisfy the
    # declared path and be judged as evidence -- which is the stale-artifact
    # hole `safeio.reserve_output` exists to close for coverage (P20/A-174).
    mutation_reservation: safeio.OutputReservation | None = None
    # (B245 U5a) A directory-kind format (cargo-mutants' `<out>/mutants.out`)
    # reserves a DIRECTORY artifact instead, below; the file path is unchanged.
    directory_kind = (
        mutation_artifact is not None
        and mutation_format is not None
        and mutation_parsers.MUTATION_FORMAT_REGISTRY[mutation_format].artifact_kind
        == "directory"
    )
    if mutation_artifact is not None and not directory_kind:
        mutation_reservation = safeio.reserve_output(
            snapshot.project_root,
            mutation_artifact,
            limit=mutation_parsers.MAX_MUTATION_REPORT_BYTES,
            create_missing_parents=create_missing_parents,
        )
        if _coverage_artifact_is_tracked(
            snapshot.root, snapshot.project_root, mutation_artifact,
            remaining=deadline.remaining,
        ):
            mutation_reservation.close()
            if equivalence_reservation is not None:
                equivalence_reservation.close()
            if reservation is not None:
                reservation.close()
            raise AssayError(
                f"the declared judge.mutation.artifact {mutation_artifact!r} "
                f"is tracked by git inside the prepared snapshot -- "
                f"measurement output must not be committed, and a COMMITTED "
                f"mutation report is one assay would read as evidence of a "
                f"run that never happened",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        mutation_reservation.arm()

    directory_report: _DirectoryReportHandle | None = None
    if directory_kind:
        assert mutation_artifact is not None
        directory_reservation = safeio.reserve_directory_output(
            snapshot.project_root,
            mutation_artifact,
            child="mutants.out",
            rotated="mutants.out.old",
            report_name="outcomes.json",
            report_limit=mutation_parsers.MAX_MUTATION_REPORT_BYTES,
            member_limit=DIRECTORY_ARTIFACT_MEMBER_LIMIT,
            max_members=DIRECTORY_ARTIFACT_MAX_MEMBERS,
            max_total_bytes=DIRECTORY_ARTIFACT_MAX_TOTAL_BYTES,
            create_missing_parents=True,
        )
        if _coverage_artifact_is_tracked(
            snapshot.root, snapshot.project_root, mutation_artifact,
            remaining=deadline.remaining,
        ):
            directory_reservation.close()
            if equivalence_reservation is not None:
                equivalence_reservation.close()
            if reservation is not None:
                reservation.close()
            raise AssayError(
                f"the declared judge.mutation.artifact {mutation_artifact!r} "
                f"is tracked by git inside the prepared snapshot -- "
                f"measurement output must not be committed, and a COMMITTED "
                f"mutation report is one assay would read as evidence of a "
                f"run that never happened",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        directory_reservation.arm()
        directory_report = _DirectoryReportHandle(directory_reservation)

    if kill_signal_artifact is not None and _coverage_artifact_is_tracked(
        snapshot.root, snapshot.project_root, kill_signal_artifact,
        remaining=deadline.remaining,
    ):
        if directory_report is not None:
            directory_report.close()
        if mutation_reservation is not None:
            mutation_reservation.close()
        if equivalence_reservation is not None:
            equivalence_reservation.close()
        if reservation is not None:
            reservation.close()
        raise AssayError(
            f"the declared kill_signal_artifact {kill_signal_artifact!r} is "
            f"tracked by git inside the prepared snapshot -- measurement "
            f"output must not be committed",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
        )

    # (B064) The lane's command is the long pole -- the nine silent minutes
    # the entry was filed about -- so it is bracketed by a phase pair and
    # ticked while it runs.
    if progress is not None:
        _LANE_PHASE.set("progress emission")
        progress.emit(
            {
                "event": "command_started",
                "phase": progress_phase,
                "argv": list(plan.argv_effective),
            }
        )
    _LANE_PHASE.set("lane command")
    with _command_heartbeat(
        progress, interval_seconds=progress_heartbeat_seconds, phase=progress_phase
    ):
        result = execute_plan(
            plan,
            cwd=snapshot.project_root,
            timeout=deadline.remaining(),
            process_runner=process_runner,
            clock=clock,
            # (B078, round-1 blocker 1) Forwarded, never derived. This engine
            # runs three different KINDS of unit -- the lane's own baseline R0
            # command, R2 candidate re-executions, and R3's canary halves --
            # and only the first is the command B078 is about. Reading
            # `result_report` off the lane here would silently extend the
            # tiebreak to all three; taking it from the caller keeps "only the
            # lane's own R0 command opts in" auditable by reading call sites.
            result_report=result_report,
            # (B078) `True` is contractually legitimate HERE and nowhere else
            # on this feature's paths: B006(b) reserves it for a call site
            # that KNOWS it owns an ephemeral, assay-managed snapshot, which
            # this is. A snapshot is a tracked-only checkout, so an untracked
            # output directory never exists in it -- without this, a lane
            # declaring `path = ".assay/report.json"` would fall back to
            # A-073 on every single run rather than only the first.
            result_report_create_missing_parents=True,
            classify_resource_contention=classify_resource_contention,
            classify_r0_termination=classify_r0_termination,
            directory_report=directory_report,
        )
    if progress is not None:
        _LANE_PHASE.set("progress emission")
        progress.emit(_command_finished_event(result, phase=progress_phase))

    _LANE_PHASE.set("artifact collection")
    # (B053/DA-R8) One `dirty_paths` call and `head_rev` ONLY on the clean
    # branch -- the A-178 observation order is unchanged. What changed is that
    # both facts are KEPT instead of evaluated for truthiness and dropped, so
    # `_run_prepared_lane` can say which paths, or which two revisions.
    post_reason: ReasonCode | None = None
    post_dirty = git.dirty_paths(snapshot.root, remaining=deadline.remaining)
    post_observed_head: str | None = None
    if post_dirty:
        post_reason = ReasonCode.DIRTY_TREE
    else:
        post_observed_head = git.head_rev(snapshot.root, remaining=deadline.remaining)
        if post_observed_head != snapshot.commit:
            post_reason = ReasonCode.HEAD_CHANGED

    profile: CoverageProfile | None = None
    profile_error: AssayError | None = None
    if post_reason is None and wants_coverage:
        assert reservation is not None
        try:
            raw = reservation.consume()
            profile = coverage.parse_coverage_artifact(
                raw,
                declared_format=coverage_format,
                producer=coverage_producer,
                normalizer=coverage_normalizer,
            )
        except AssayError as exc:
            profile_error = exc
        if progress is not None:
            _LANE_PHASE.set("progress emission")
            # (B064) R1 lanes only -- `wants_coverage` is exactly the
            # `r1_declared` disposition one layer up, so a lane with no
            # coverage judge never emits a phase it does not have. Emitted
            # whether the parse succeeded or refused: "the artifact was
            # read and rejected" is a phase boundary a reader needs just as
            # much as a clean parse, and it is the difference between a
            # stalled lane and one that is already deciding.
            progress.emit(
                {
                    "event": "coverage_parsed",
                    "phase": progress_phase,
                    "parsed": profile is not None,
                    "reason_code": (
                        profile_error.reason_code.value
                        if profile_error is not None
                        and profile_error.reason_code is not None
                        else None
                    ),
                }
            )
            _LANE_PHASE.set("artifact collection")
    if reservation is not None:
        reservation.close()

    baseline_equivalence: bytes | None = None
    equivalence_error: AssayError | None = None
    if post_reason is None and equivalence_reservation is not None:
        try:
            baseline_equivalence = equivalence_reservation.consume()
        except AssayError as exc:
            equivalence_error = exc
        else:
            if baseline_equivalence is None:
                # A-279: never a comparison against None. The baseline
                # declared this artifact and its own command did not write
                # it -- no mutant is even attempted (§3.7's own row).
                equivalence_error = AssayError(
                    f"the baseline declared judge.mutation.equivalence_artifact "
                    f"{equivalence_artifact!r} but its own command did not "
                    f"write it -- R2 needs the baseline's own bytes to prove "
                    f"any mutant equivalent, so no mutant can even be "
                    f"attempted",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.EXEC_FAILED,
                )
    if equivalence_reservation is not None:
        equivalence_reservation.close()

    # (B046) Consumed like the coverage profile above, except that `None`
    # bytes ("the command wrote no report at all") are, like an unreadable
    # report, ERROR/UNREADABLE_ARTIFACT (B555): `verify` rejects a payload-free
    # NO_MEASUREMENT/EMPTY_COVERAGE R2 claim. Parsing is deferred to the ingesting layer,
    # which is the only place that knows the lane's scope; what happens here
    # is the READ, because the reservation lives here.
    mutation_report_bytes: bytes | None = None
    mutation_report_error: AssayError | None = None
    if post_reason is None and mutation_reservation is not None:
        try:
            mutation_report_bytes = mutation_reservation.consume()
        except AssayError as exc:
            mutation_report_error = exc
        else:
            if mutation_report_bytes is None:
                mutation_report_error = AssayError(
                    f"the lane declared judge.mutation.artifact "
                    f"{mutation_artifact!r} but its own command did not write "
                    f"it. An ingested R2 lane's whole evidence IS that report: "
                    f"there is nothing here to judge, and a lane that reports "
                    f"PASS on a mutation run that produced no report would be "
                    f"the silent green this project exists to remove.",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.UNREADABLE_ARTIFACT,
                )
    if mutation_reservation is not None:
        mutation_reservation.close()
    if post_reason is None and directory_report is not None:
        # (B245 U5a) The directory artifact was already consumed ONCE, inside
        # `execute_plan`; this only reads the stored four-state value. The
        # artifact itself stays on `directory_report.state` for the R2 reader.
        mutation_report_error = _directory_report_error(
            directory_report.state, mutation_artifact
        )

    _LANE_PHASE.set("cleanup")
    return SnapshotUnitResult(
        result=result,
        post_reason=post_reason,
        post_dirty=post_dirty,
        post_observed_head=post_observed_head,
        profile=profile,
        profile_error=profile_error,
        baseline_equivalence=baseline_equivalence,
        equivalence_error=equivalence_error,
        mutation_report_bytes=mutation_report_bytes,
        mutation_report_error=mutation_report_error,
        directory_report=directory_report,
    )


def _run_with_receipt_capture(
    capture: ReceiptCapture | None,
    operation: Callable[..., Any],
    **kwargs: Any,
) -> tuple[Any, dict[str, Any] | None]:
    """Run one command and finish its optional private receipt capture."""
    receipt = None
    try:
        result = operation(**kwargs)
    finally:
        if capture is not None:
            receipt = capture.finish()
    return result, receipt


def _read_prepared_source_text(
    prepared: "isolation.SnapshotRepository", path: str, *, deadline: LaneDeadline
) -> str:
    """Read one repo-top-relative mutation-target source file through the
    prepared P22 seed (never a consumer/snapshot disk path, per the
    handoff's own "read source only through prepared.read_regular_file"),
    applying the identical 8 MiB ceiling and strict UTF-8 decode
    :func:`_read_bounded_source_text` already applies to the direct path.
    """
    raw = prepared.read_regular_file(PurePosixPath(path), timeout=deadline.remaining())
    if len(raw) > MAX_SOURCE_FILE_BYTES:
        raise AssayError(
            f"source file {path!r} is {len(raw)} bytes, exceeding the "
            f"{MAX_SOURCE_FILE_BYTES}-byte bound for mutation target resolution",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        )
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AssayError(
            f"source file {path!r} is not valid UTF-8 and could not be read "
            f"for mutation target resolution: {exc}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        ) from exc


def _schedule_options(config: Any) -> "_schedule.ScheduleOptions":
    """(B207) The candidate-scheduling inputs a native R2 lane config carries:
    the runtime admission budget, the class factors and the operator medians."""
    return _schedule.ScheduleOptions(
        memory_budget_bytes=config.memory_budget_bytes,
        high_factor=(
            config.schedule_high_factor
            if config.schedule_high_factor is not None
            else _schedule.DEFAULT_HIGH_FACTOR
        ),
        low_factor=(
            config.schedule_low_factor
            if config.schedule_low_factor is not None
            else _schedule.DEFAULT_LOW_FACTOR
        ),
        prediction_wall_seconds=config.prediction_wall_seconds,
        prediction_rss_bytes=config.prediction_rss_bytes,
    )


def _test_selection_omissions(
    *,
    plan: "CommandPlan",
    prepared: "isolation.SnapshotRepository",
    snapshot: "isolation.Snapshot",
    snapshot_repo_top: Path,
    project_prefix: PurePosixPath,
    source_root_paths: Sequence[Path],
    targets: Sequence["mutation.MutationTarget"],
    deadline: "LaneDeadline",
    strict: bool,
) -> tuple[selection_check.Omission, ...]:
    """(B525) Every test file of the judged commit under the lane's project
    directory that imports one of *targets* while the argv's own explicit
    file selection neither names it nor declares it with ``--ignore``.

    Everything here reads the PREPARED SEED, never the consumer's disk: the
    manifest decides what counts (so a test file the lane's command created
    cannot enter the answer), and the bytes come through
    :meth:`~assay.isolation.SnapshotRepository.read_regular_file`, which is
    fail-closed on a non-regular leaf. This walks only files under
    *project_prefix*, which is why no ``tests/`` layout is assumed.
    """
    if not targets:
        # A changed-lines run whose diff resolved no target has nothing whose
        # omission it could name -- never a claim it cannot substantiate.
        return ()
    selectors = selection_check.pytest_selectors(plan.argv_effective)
    if selectors is None:
        if strict:
            # The loader refuses this for a declared argv; an appended token
            # reaches only here, and strict never passes unchecked.
            raise LaneConfigError(
                "judge.mutation.strict_test_selection = true, but assay "
                "cannot read the pytest options of this argv, so it cannot "
                f"check the selection: {list(plan.argv_effective)!r}"
            )
        return ()
    if not selection_check.has_file_selector(selectors):
        return ()
    # pytest resolves a relative `--ignore` against the directory the command
    # runs in, which is the declared cwd joined under the lane's project
    # prefix -- the same spelling `_execute_snapshot_unit` validates against
    # the commit's own tracked directories.
    cwd = plan.project_prefix or PurePosixPath(".")
    if plan.cwd_declared is not None:
        cwd = cwd / plan.cwd_declared
    ignored = selection_check.file_ignores(plan.argv_effective, cwd=cwd)
    paths = prepared.paths_under(project_prefix)
    tracked = frozenset(paths)
    package_dirs = frozenset(
        directory
        for directory in snapshot.tracked_directories
        if (directory / "__init__.py") in tracked
    )
    source_roots: list[PurePosixPath] = []
    for root in source_root_paths:
        # Relocated under the snapshot's own project root, so always inside it.
        relative_root = root.relative_to(snapshot_repo_top)
        source_roots.append(PurePosixPath(relative_root.as_posix()))
    target_modules = tuple(
        (
            target.path,
            selection_check.module_names(
                target.path,
                project_prefix=project_prefix,
                source_roots=source_roots,
                package_dirs=package_dirs,
            ),
        )
        for target in targets
    )
    omissions: list[selection_check.Omission] = []
    for path in paths:
        if any(
            part.startswith(".")
            for part in path.relative_to(project_prefix).parts
        ):
            continue
        if not selection_check.is_test_file(path.name):
            continue
        name = path.as_posix()
        if selection_check.names_file(
            selectors,
            name,
            cwd=cwd,
            excluded=selection_check.excluded_from_directories(
                plan.argv_effective, name, cwd=cwd
            ),
        ):
            continue
        if name in ignored:
            continue
        timeout = deadline.remaining()
        try:
            raw = prepared.read_regular_file(path, timeout=timeout)
        except AssayError as exc:
            if exc.outcome is Outcome.BUDGET_EXCEEDED:
                # The lane ran out of time: that says nothing about the file.
                raise
            omissions.append(
                selection_check.Omission(
                    test_file=name,
                    problem=selection_check.UNREADABLE_READ,
                )
            )
            continue
        if len(raw) > MAX_SOURCE_FILE_BYTES:
            omissions.append(
                selection_check.Omission(
                    test_file=name,
                    problem=selection_check.UNREADABLE_READ,
                )
            )
            continue
        try:
            imported = selection_check.imported_modules(raw)
        except SyntaxError:
            omissions.append(
                selection_check.Omission(
                    test_file=name,
                    problem=selection_check.UNREADABLE_SYNTAX,
                )
            )
            continue
        except (ValueError, RecursionError, MemoryError):
            # ``ast.parse`` can refuse a file with these too: the file is
            # reported as unreadable and the run goes on.
            omissions.append(
                selection_check.Omission(
                    test_file=name,
                    problem=selection_check.UNREADABLE_PARSE,
                )
            )
            continue
        for target_path, modules in target_modules:
            if not selection_check.names_mutated_module(imported, modules):
                continue
            omissions.append(
                selection_check.Omission(test_file=name, target=target_path)
            )
            break
    return tuple(omissions)


def _with_selection_warning(claim: Claim, warning: str | None) -> Claim:
    """(B525) *claim* with the selection warning appended to its ``detail``.

    A detail the claim already has stays first, and the join is re-bounded
    through the one helper the model uses; bytes that detail had already
    dropped stay counted. A ``PASS`` claim cannot carry a detail (schema and
    verifier forbid it), so a passing run keeps the warning on the diagnostics
    stream only. Both fields change in ONE ``replace`` because
    ``Claim.__post_init__`` re-runs and refuses one without the other.
    """
    if warning is None or claim.status is Outcome.PASS:
        return claim
    bounded = selection_check.with_existing_detail(claim.detail, warning)
    return replace(
        claim,
        detail=bounded.text,
        detail_dropped_bytes=(claim.detail_dropped_bytes or 0)
        + bounded.dropped_bytes,
    )


class _ReplayableContextSources:
    """(B526) A context-source stream that can be read again.

    Each iteration reads the prepared files afresh, so the bounded collection
    and the over-cap count each stream the sources and neither retains their
    text.
    """

    def __init__(self, read: Callable[[], Iterator[tuple[str, str]]]) -> None:
        self._read = read

    def __iter__(self) -> Iterator[tuple[str, str]]:
        return self._read()


def _mutation_context_sources(
    *,
    prepared: "isolation.SnapshotRepository",
    snapshot_repo_top: Path,
    source_root_paths: Sequence[Path],
    adapter: LanguageAdapter,
    deadline: LaneDeadline,
    target_source_identities: frozenset[str] = frozenset(),
) -> Iterable[tuple[str, str]] | None:
    """Read non-target adapter sources under declared roots for cross-file rules.

    Candidate selection controls which files may produce mutants. It cannot
    narrow facts needed to decide whether a candidate is safe: for example,
    an unchanged migration may attach a unique index declared in another file.
    Selected targets already carry their exact snapshot text, so excluding
    them here avoids reading and retaining each full source twice. Context
    bytes come only from the prepared commit manifest.
    """
    if not (
        callable(getattr(adapter, "prepare_mutation_context", None))
        or callable(getattr(adapter, "prepare_mutation_context_with_sources", None))
    ):
        return None

    roots: set[PurePosixPath] = set()
    for root in source_root_paths:
        deadline.remaining()
        try:
            relative = root.relative_to(snapshot_repo_top)
        except ValueError as exc:
            raise AssayError(
                f"mutation source root {root} is outside the prepared repository "
                f"{snapshot_repo_top}; cross-file context cannot be established",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            ) from exc
        roots.add(PurePosixPath(relative.as_posix()))

    paths = {
        path
        for path in prepared.iter_paths_under_any(
            roots, check_deadline=deadline.remaining
        )
        if any(
            fnmatch.fnmatch(path.as_posix(), pattern)
            for pattern in adapter.source_globs
        )
        and not adapter.is_test_path(path.as_posix())
        and path.as_posix() not in target_source_identities
        and not any(
            part in adapter.excluded_dir_names for part in path.parts[:-1]
        )
    }

    def read_context() -> Iterator[tuple[str, str]]:
        for path in sorted(paths):
            source_path = path.as_posix()
            yield (
                source_path,
                _read_prepared_source_text(
                    prepared, source_path, deadline=deadline
                ),
            )

    return _ReplayableContextSources(read_context)

def _mutation_targets_from_diff(
    added: diff.AddedLines,
    *,
    prepared: "isolation.SnapshotRepository",
    deadline: LaneDeadline,
    adapter: LanguageAdapter,
    snapshot_repo_top: Path,
    source_root_paths: Sequence[Path],
    source_root_files: Sequence[str] = (),
) -> tuple[mutation.MutationTarget, ...]:
    """R2's per-file candidate list, from P18's own landed
    :func:`~assay.mutation.resolve_mutation_targets` -- the SAME four gates
    the direct path applied before P23 (under a declared source root, not
    inside one of the adapter's excluded directories, matching one of its
    ``source_globs``, and not one of its test paths).

    P23 changes only WHERE the bytes come from: *read_source_text* is bound
    to the prepared P22 seed (:func:`_read_prepared_source_text`) instead of
    the consumer's work tree, so the "never reopen a consumer path" rule
    holds while the selection policy stays exactly the landed one.

    Reviewer repair (phase 2). This function previously applied ONLY the
    source-root containment gate, on the reasoning that the other three were
    "R1's which-files-are-considered-for-coverage policy". They are not:
    :func:`~assay.mutation.resolve_mutation_targets`'s own docstring names
    the ``is_test_path`` exclusion as an ADDITION to R1's ``_is_considered``,
    made specifically for R2. Dropping them produced two reproduced defects
    on ordinary repositories:

    * a changed non-Python file under a declared source root (a ``src/
      NOTES.md``, a ``.json`` fixture, a ``.pyi`` stub) reached
      ``PythonAdapter.generate_mutation_sites``, which raises
      ``MutationDiscoveryError`` on unparseable text -- collapsing the whole
      verdict to ``ERROR``/``MUTATION_DISCOVERY_FAILED`` for a repository
      that measured normally before P23; and
    * a changed ``test_*.py`` under a declared source root became a real
      mutant identity in the R2 payload, so the suite "killed" a mutant by
      having its own test broken -- a false measurement, not a caught bug.

    Both are the false-refusal / false-evidence shapes A-016/A-035 name, and
    neither was reachable from the locked packet (whose only multi-file
    fixture is a single ``.py``).
    """

    def read_source_text(path: str) -> str:
        return _read_prepared_source_text(prepared, path, deadline=deadline)

    return mutation.resolve_mutation_targets(
        added,
        repo_top=snapshot_repo_top,
        source_root_paths=source_root_paths,
        source_root_files=source_root_files,
        adapter=adapter,
        read_source_text=read_source_text,
    )


def _mutation_targets_whole(
    *,
    prepared: "isolation.SnapshotRepository",
    snapshot_repo_top: Path,
    project_prefix: PurePosixPath,
    deadline: "LaneDeadline",
    adapter: LanguageAdapter,
    source_root_paths: Sequence[Path],
    targets: Sequence[str],
    allow_test_path_targets: bool = False,
) -> tuple[mutation.MutationTarget, ...]:
    """Build whole-file R2 targets from the lane's declared target list.

    Every containment gate REFUSES ``ERROR``/``BAD_LANE_CONFIG`` naming the
    target and the gate it failed -- never a silent ``continue`` (B033/
    A-325). This is R1's own rule, one tier down: :func:`assay.evaluate.
    _resolve_whole_target` refuses the identical shapes, and its docstring
    states why -- "a directory target expanding to N files of which only one
    is measured would PASS while leaving the rest unjudged, which is
    precisely the vacuity hole this whole mode exists to close". R2 narrowing
    the same declaration silently is that hole reopened: ``judgment.r2``
    carries no ``targets`` field at all, so from the artifact alone a target
    that was judged and clean is indistinguishable from one that was never
    mutated. A partially-narrowed target set renders a real PASS/FAIL over
    scope the consumer never agreed to.

    The gates run in R1's own order -- symlink, then containment, then
    existence, then excluded directory, then source globs, then test path --
    so a consumer who moves one lane from R1 to R2 sees the same failure
    named first. The symlink gate is R2's own, not a delegation to
    :meth:`assay.isolation.SnapshotRepository.read_regular_file` one layer
    down (round-2 review): that layer does refuse a symlink, but as
    ``ERROR``/``GIT_FAILED``, which reads as a repository failure when the
    actual mistake is in the lane's own declaration.

    A duplicate spelling is the one thing still collapsed rather than
    refused: two identical entries request exactly the same work, so
    de-duplicating narrows nothing.

    **(B074) *allow_test_path_targets* reaches this gate too, on exactly
    R1's terms.** This function's whole contract is "R1's own rule, one tier
    down" over the SAME declared ``judge.targets`` list, so a flag that
    relaxes R1's sixth gate and not this one would make the two tiers
    disagree about a single declaration -- and would leave B074's own
    motivating consumer (deployed harness library code under ``tests/``)
    coverage-gradeable but never mutation-gradeable, an incomplete fix for
    the one case the entry exists for. There is no safety asymmetry to
    justify the split: mutation happens in an ephemeral snapshot, never in
    the consumer's tree or a deployed artifact.

    The relaxation is the same shape, half for half: only the DIRECTORY
    half of the adapter's convention is overridable, and a target whose own
    FILENAME is a test filename is refused with or without the flag
    (:func:`assay.evaluate._is_test_filename`, imported rather than
    re-derived so the two tiers cannot drift apart). The SWEEP-side sites
    are untouched and unreachable from here --
    :func:`assay.mutation.resolve_mutation_targets` (the changed-line R2
    path, one function up) takes no such parameter at all.
    """
    resolved: list[mutation.MutationTarget] = []
    seen: set[str] = set()
    for raw_target in targets:
        path = (project_prefix / raw_target).as_posix()
        if path in seen:
            continue
        seen.add(path)
        candidate = snapshot_repo_top / path
        # Checked BEFORE anything that resolves, exactly as R1 does:
        # `is_symlink` never raises for a non-existent path, and `.resolve()`
        # below would silently follow the link and then report gates about
        # the TARGET's location rather than the declared entry's.
        if candidate.is_symlink():
            raise AssayError(
                f"mutation target {raw_target!r} is a symlink; a "
                f"whole-target entry must be a real, ordinary source file",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        abs_path = candidate.resolve()
        if not any(abs_path.is_relative_to(root) for root in source_root_paths):
            raise AssayError(
                f"mutation target {raw_target!r} is outside judge.source_roots "
                f"{[str(root) for root in source_root_paths]}",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        if not abs_path.is_file():
            raise AssayError(
                f"mutation target {raw_target!r} does not exist as a regular "
                f"file at the judged commit (looked for {path!r} inside the "
                f"snapshot); a whole-target entry is always a regular file, "
                f"never a directory and never absent",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        if any(part in adapter.excluded_dir_names for part in PurePosixPath(path).parts[:-1]):
            raise AssayError(
                f"mutation target {raw_target!r} sits inside an excluded "
                f"directory ({sorted(adapter.excluded_dir_names)})",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        if not any(fnmatch.fnmatch(path, pattern) for pattern in adapter.source_globs):
            raise AssayError(
                f"mutation target {raw_target!r} is not adapter-recognised "
                f"source ({list(adapter.source_globs)})",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
        if adapter.is_test_path(path):
            # B074, R1's own three-way split reproduced here: WHY the adapter
            # called it a test path decides whether a declared target can
            # override it. Both messages name the flag, because a refusal
            # that does not tell a correctly-configured consumer which knob
            # exists is the shape this project keeps having to re-close.
            if not allow_test_path_targets:
                raise AssayError(
                    f"mutation target {raw_target!r} is a test path per the "
                    f"adapter's own convention. If this file is library code "
                    f"that merely LIVES under a test directory, declare "
                    f"judge.allow_test_path_targets = true on this lane -- it "
                    f"relaxes this gate and R1's twin of it together, so one "
                    f"declaration covers both tiers",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
            if _is_test_filename(adapter, path):
                raise AssayError(
                    f"mutation target {raw_target!r} is a test path by its "
                    f"own FILENAME per the adapter's convention, which "
                    f"judge.allow_test_path_targets does not override: that "
                    f"flag asserts a claim about a repository's LAYOUT "
                    f"('this directory holds library code'), never about a "
                    f"file that names itself a test. Mutating a test file to "
                    f"see whether the suite notices grades the suite against "
                    f"itself",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
        text = _read_prepared_source_text(prepared, path, deadline=deadline)
        # Every line the file actually has. A trailing newline TERMINATES the
        # last line rather than starting another, so `count("\n") + 2` (the
        # shipped spelling) claimed one line that does not exist for the
        # newline-terminated files essentially every source file is.
        line_count = text.count("\n") + (0 if text.endswith("\n") else 1)
        lines = frozenset(range(1, line_count + 1))
        resolved.append(mutation.MutationTarget(path=path, text=text, lines=lines))
    return tuple(resolved)


@record
class _PreparedOutcome:
    """The raw materials :func:`_run_higher_rigor_lane` needs to build the
    final :class:`~assay.verdict.Verdict` -- kept separate from an actually
    constructed ``Verdict`` so a cleanup-only failure AFTER an otherwise
    normal result can still replace exactly the highest declared
    higher-rigor claim/judgment tier (A-193/A-194's "outer scratch cleanup
    alone fails" rule) without re-deriving anything from a serialized
    artifact.
    """

    result: CommandResult
    command_plan: CommandPlan
    claims: tuple[Claim, ...]
    judgment: Judgment | None
    ended: str
    #: (B047 item 5) every external helper an adapter actually invoked while
    #: producing *claims*. Carried here rather than turned into
    #: :class:`~assay.verdict.Helper` entries at the point of invocation for
    #: the same reason ``judgment`` is: a cleanup-only failure can still void
    #: the claim a helper produced, and the record has to be voidable with it.
    helpers: tuple[Helper, ...] = ()
    worktree_integrity: WorktreeIntegrity | None = None


def resolve_base_declaration(lane: Lane, request_base: str | None) -> str | None:
    """(B019/A-328) WHICH comparison ref this run judges against, before any
    Git call -- the lane's own ``judge.base``, or the one the invoking gate
    request supplied, or ``None`` when no tier here reads a base at all.

    ``judge.base_source`` is the lane's declaration of WHO owns that identity,
    and the two owners are mutually exclusive by construction. Every
    disagreement between them is refused by name rather than resolved by a
    precedence rule, for A-062's reason: whichever side lost a precedence
    contest would be config that nothing reads, and therefore config that
    cannot fail loudly if it is wrong. The migration is one line either way,
    and the message says which line.

    A missing request base on a lane that delegated is a configuration
    refusal, never a fallback to ``HEAD`` or any other invented value -- the
    single rule B019 exists to install (A-018's "no invented values", at the
    request boundary rather than the file boundary).
    """
    judge = lane.judge
    declared = judge.base if judge is not None else None
    delegates = judge is not None and judge.base_source == "request"

    if delegates:
        if request_base is None:
            raise LaneConfigError(
                f"lane {lane.name!r} declares judge.base_source = 'request', "
                f"so the invoking gate request owns the comparison base and "
                f"must supply it with --request-base. None was given. assay "
                f"does not fall back to HEAD, to a default branch, or to any "
                f"other invented value: a changed-line judgment whose base "
                f"was guessed is not a changed-line judgment."
            )
        return request_base

    if request_base is not None:
        if declared is not None:
            raise LaneConfigError(
                f"--request-base {request_base!r} was supplied, but lane "
                f"{lane.name!r} declares its own judge.base {declared!r} and "
                f"does not delegate. Exactly one of the two can be judged "
                f"against, so accepting either silently would leave the other "
                f"inert (A-062). Declare judge.base_source = 'request' and "
                f"delete judge.base to let the request own it, or drop "
                f"--request-base."
            )
        raise LaneConfigError(
            f"--request-base {request_base!r} was supplied, but lane "
            f"{lane.name!r} reads no comparison base at all -- it declares "
            f"neither R1 nor R2, or it declares judge.mode = 'whole_target', "
            f"whose scope replaces the diff at every tier. A base supplied "
            f"here would be recorded against a comparison that never runs."
        )
    return declared


def _lane_delegates_base(lane: Lane) -> bool:
    """(B552) True exactly when the lane declared ``judge.base_source =
    "request"``: its comparison base is the exact ref the invoking gate named
    (``--request-base``), which a merge-commit ``HEAD`` must not override."""
    judge = lane.judge
    return judge is not None and judge.base_source == "request"


def _resolve_declared_base(
    repo: Path,
    base: str | None,
    *,
    delegated: bool = False,
    remaining: git.Remaining | None = None,
) -> str | None:
    """*base* resolved all the way to its MERGE-BASE commit against the
    CONSUMER's real repository (:func:`assay.git.resolve_base`), or ``None``
    when the lane declares none.

    A P22 snapshot carries only the reachable-commit CLOSURE of the resolved
    lane commit, never a branch/tag REF and never a DIVERGED commit's own
    unique history -- ``judge.base`` is commonly a symbolic name (a branch),
    and that branch's own tip may not be an ancestor of the resolved commit
    at all (a real fork-point comparison). Resolving all the way to the
    merge-base HERE, once, against the consumer's own full repository, is
    what makes the result an ANCESTOR of the resolved commit by construction
    -- and therefore always present inside the snapshot's own closure.
    Snapshot-side guards -- R1, R2's own diff, and both R3 canary halves --
    consume this OID directly through
    :func:`~assay.measurability.check_resolved_base_is_head` (B101 P1); the
    declaration is never re-resolved after P22 has removed symbolic refs,
    and the first-parent rule for a merge ``HEAD`` (not applied to a
    *delegated* base, B552) is decided HERE, where
    ``HEAD``'s parents are certainly visible, never inside a snapshot whose
    seed may cut them off.
    """
    if base is None:
        return None
    return git.resolve_base(repo, base, delegated=delegated, remaining=remaining)


# CD18: public for assay_analysis.
resolve_declared_base = _resolve_declared_base


def _produce_changed_diff(
    lane: Lane,
    *,
    snapshot: "isolation.Snapshot",
    project_root: Path,
    workspace_root: Path,
    resolved_base: str | None,
    scratch_root: Path,
    deadline: LaneDeadline,
) -> ChangedDiffHandoff:
    """(B245 U5b, D7) Produce the changed-lines patch for the
    ``{assay.changed_diff}`` placeholder and write it OUTSIDE the snapshot.

    The patch is ``git diff base head`` inside *snapshot*, anchored on the
    cargo *workspace_root* (``--relative``, omitted at the repository top) and
    restricted to the lane's source roots (§7.6): cargo-mutants resolves the
    diff's paths against its own workspace root, so a cwd-relative diff would
    match nothing. An empty diff is still written -- the tool prints that the
    diff is empty and the lane ends INCONCLUSIVE/NO_MUTANTS (D3), never PASS.
    ``base == head`` is the existing ``BASE_IS_HEAD`` refusal, raised before
    any diff exists. Explicit prefixes and ``--no-renames`` keep the shape
    independent of the repository's ``diff.noprefix``/``mnemonicPrefix``/
    ``diff.renames`` settings.
    """
    assert resolved_base is not None
    resolved = measurability.check_resolved_base_is_head(
        snapshot.root, resolved_base, remaining=deadline.remaining
    )
    relative_to = workspace_root.relative_to(snapshot.root).as_posix()
    relocated = _relocate_source_roots(
        lane, project_root=project_root, scratch_project_root=snapshot.project_root
    )
    assert relocated.judge is not None
    # Repository-top-relative, as git's pathspecs are with ``--relative``
    # (measured); ``git.py`` runs every command with literal pathspecs.
    pathspecs = _request_base_diff_pathspecs(
        relocated,
        repo_top=snapshot.root,
        project_root=snapshot.project_root,
    )
    patch = git.run_bytes(
        snapshot.root,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--no-renames",
        *([f"--relative={relative_to}"] if relative_to != "." else []),
        resolved.base_rev,
        resolved.head_rev,
        *(("--", *pathspecs) if pathspecs else ()),
        remaining=deadline.remaining,
    )
    directory = scratch_root / "changed-diff"
    path = directory / "in-diff.patch"
    try:
        os.mkdir(directory, 0o700)
        descriptor = os.open(
            path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(patch)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise AssayError(
            f"the changed-lines diff could not be written for "
            f"'{vocabulary.ARGV_PLACEHOLDER_CHANGED_DIFF}': {exc.strerror or exc}",
            outcome=Outcome.ERROR,
            reason_code=ReasonCode.UNREADABLE_ARTIFACT,
        ) from exc
    return ChangedDiffHandoff(
        path=path,
        sha256=hashlib.sha256(patch).hexdigest(),
        size=len(patch),
        base_rev=resolved.base_rev,
        head_rev=resolved.head_rev,
        relative_to=relative_to,
    )


def _changed_diff_tamper_error(handoff: ChangedDiffHandoff) -> AssayError | None:
    """(B245 U5b review) ``None`` when the handoff file still holds exactly the
    bytes the verdict's ``judgment.r2.changed_diff`` claims, else the refusal.

    The command runs as the same user and can rewrite, truncate, replace or
    delete the file by name; ``judgment.r2.changed_diff.sha256`` would then
    attest bytes the tool never read. The file is re-read after the unit that
    consumed it (``O_NOFOLLOW`` through :mod:`assay.safeio`, ``size + 1``
    bytes at most) and compared to the recorded size and digest.
    """
    try:
        current = safeio.read_bounded_file(
            handoff.path.parent, handoff.path.name, limit=handoff.size + 1
        )
    except AssayError as exc:
        reason = f"could not be re-read safely ({exc})"
    else:
        if current is None:
            reason = "is missing"
        elif (
            len(current) != handoff.size
            or hashlib.sha256(current).hexdigest() != handoff.sha256
        ):
            reason = "no longer holds the bytes that were produced"
        else:
            return None
    return AssayError(
        f"the changed-lines diff handed to the command {reason}; the "
        "recorded judgment.r2.changed_diff would not describe what the tool read",
        outcome=Outcome.ERROR,
        reason_code=ReasonCode.UNREADABLE_ARTIFACT,
    )


def _run_prepared_lane(
    lane: Lane,
    *,
    plan: CommandPlan,
    deadline: LaneDeadline,
    prepared: "isolation.SnapshotRepository",
    project_root: Path,
    project_prefix: PurePosixPath,
    adapter: LanguageAdapter | None,
    process_runner: ProcessRunner,
    clock: Clock,
    rigor_levels: tuple[str, ...],
    r1_declared: bool,
    r2_declared: bool,
    r3_declared: bool,
    resolved_base: str | None,
    base_resolution: str | None = None,
    resume: bool = False,
    shard_index: int | None = None,
    shard_count: int | None = None,
    candidate_selection: frozenset[str] | None = None,
    expected_selection_sha256: str | None = None,
    #: (B091/D-23, P7 A5) Straight through to `mutation.run_mutation` --
    #: see its own docstring. Empty for every call site that never asked.
    rejudge_ids: frozenset[str] = frozenset(),
    rejudge_outcomes: frozenset[str] = frozenset(),
    #: (B529-B531) flexible-campaign inputs; see `mutation.FlexOptions`.
    flex: "mutation.FlexOptions | None" = None,
    reuse_source: Any = None,
    progress_stream: "mutation.ProgressStream | None" = None,
    progress_heartbeat_seconds: float | None = None,
    state_dir: Path | None = None,
    state_root_fd: int | None = None,
    state_root_guard: Callable[[], None] | None = None,
    liveness_dir: Path | None = None,
    #: (B245 U5b) The lane's scratch root: the changed-diff handoff file lives
    #: beneath it, outside every snapshot tree.
    scratch_root: Path | None = None,
    expected_plan_sha256: str | None = None,
    campaign_deadline_sha256: str | None = None,
    cold_witness: bool = False,
    r2_manifest: Path | None = None,
    witness_dir: Path | None = None,
    diagnostics: "TextIO | None" = None,
) -> _PreparedOutcome:
    """Baseline, then R1/R2/R3 as declared -- entirely inside *prepared*'s
    still-live seed. Never lets an :class:`~assay.errors.AssayError` escape
    uncaught: every declared later claim is paid for one way or another
    before this returns, so the caller's own try/except around the whole
    ``prepared_snapshot``/scratch-root context exists only for a STRUCTURAL
    failure in one of those two context managers, never for anything this
    function does.
    """
    coverage_artifact = lane.judge.coverage.artifact if r1_declared else None
    coverage_format = lane.judge.coverage.format if r1_declared else None
    # B045: the DECLARED producer travels with the format all the way to the
    # parser, because for `coverage-istanbul-json` the two together decide
    # what `branchMap` means (A-344). Same `r1_declared` disposition as the
    # format itself -- a lane with no R1 declares no coverage at all.
    coverage_producer = lane.judge.coverage.producer if r1_declared else None
    # P34/§3.6: `None` for every lane that does not declare R2 or whose
    # `judge.mutation` does not name them (every Python/Go lane through this
    # build, A-227) -- identical disposition to `coverage_artifact` above,
    # which is what makes the undeclared lane's baseline unit byte-identical
    # to before this item (O8).
    equivalence_artifact = (
        lane.judge.mutation.equivalence_artifact if r2_declared else None
    )
    kill_signal_artifact = (
        lane.judge.mutation.kill_signal_artifact if r2_declared else None
    )
    # (B046) The INGESTED-lane discriminator, threaded exactly like the two
    # above. `judge.mutation.format`'s PRESENCE selects the ingested path --
    # never the lane's language, never the artifact's content (A-007) -- and
    # the loader has already guaranteed that `format` and `artifact` are
    # both present or both absent.
    r2_ingested = r2_declared and lane.judge.mutation.is_ingested
    mutation_artifact = lane.judge.mutation.artifact if r2_ingested else None
    # Native R2's baseline, cold witness, non-liveness candidates, and canary
    # calls share one isolation boundary. Keep injected test runners intact;
    # the installed CLI uses this wrapper around the real process boundary.
    lane_process_runner = process_runner
    if r2_declared and not r2_ingested and process_runner is default_process_runner:
        lane_process_runner = ProcessTreeProcessRunner(
            sensitive_values=_plan_passthrough_values(plan)
        )
    # (B091/D-23/RW-33) Liveness applies ONLY to a native (non-ingested) R2
    # python lane. `plan` is shadowed for the REST of this function -- the
    # baseline call below and the R2 dispatch further down both read this
    # same rebound name, exactly like the pre-existing shared-plan behaviour
    # this session's BRIEF-1 found (baseline and every R2 candidate already
    # ran the identical `CommandPlan`; this only changes WHAT that plan is,
    # never introduces a second one). `liveness_injected` gates whether the
    # R2 dispatch below hands candidates a `liveness.LivenessRunner` instead
    # of the lane's own `process_runner` -- the baseline keeps using
    # `process_runner` unchanged either way (`ASSAY_LIVENESS_EXIT` is never
    # set for it; see `liveness.py`'s own docstring).
    liveness_injected = False
    # (B091/RW-36) A real string always -- never `None` -- so
    # `judgment.r2.liveness.reason`/the `plan` event's own copy are never a
    # bare `active: false` with no explanation. Overwritten below only when
    # this lane actually reaches `inject_liveness_plugin`. `r2_ingested` is
    # never true here (the ingested path never reaches `run_mutation`/
    # `_build_judgment_r2` at all -- `_build_ingested_judgment_r2` handles
    # that branch and never sets `liveness`, which is exactly "forbidden
    # under producer = ingested"), so the only live reason this default
    # ever actually reports is "language-not-python".
    liveness_reason: str = "language-not-python" if r2_declared else "not-applicable"
    liveness_plugin_path: str | None = None
    if r2_declared and not r2_ingested and adapter is not None and adapter.name == "python":
        liveness_injection = liveness.inject_liveness_plugin(
            plan,
            liveness_dir=(
                liveness_dir
                if liveness_dir is not None
                else project_root / ".assay" / "liveness"
            ),
            diagnostics=diagnostics,
            liveness_policy=lane.judge.mutation.liveness,
        )
        plan = liveness_injection.plan
        liveness_injected = liveness_injection.active
        liveness_reason = liveness_injection.reason
        liveness_plugin_path = liveness_injection.plugin
    coverage_facts = None
    coverage_proof_failure = None
    r2_facts = None
    r2_plan = None
    r2_command_payload: R2Command | None = None
    r2_manifest_node_ids: tuple[str, ...] = ()
    if cold_witness:
        if witness_dir is None:
            raise mutation.R2CommandProofError(
                "cold witness: the lane-run plugin directory is unavailable"
            )
        liveness_plugin = (
            Path(liveness_plugin_path) if liveness_plugin_path is not None else None
        )
        injected = inject_witness_plugin(
            plan,
            plugin_dir=witness_dir,
            liveness_plugin_path=liveness_plugin,
        )
        if not injected.active:
            raise mutation.R2CommandProofError(
                "cold witness: the coverage command cannot load the trusted "
                "pytest receipt plugin"
            )
        plan = injected.plan
        frozen_cli_appended = (
            plan.argv_appended
            if plan.cli_argv_appended is None
            else plan.cli_argv_appended
        )
        transformed_argv = r2_command.transform_argv(plan.argv_declared)
        r2_appended = plan.argv_appended + r2_command.R2_APPENDED
        r2_plan = replace(
            plan,
            argv_declared=transformed_argv,
            argv_appended=r2_appended,
            argv_effective=transformed_argv + r2_appended,
            cli_argv_appended=frozen_cli_appended,
        )
    # B031/A-320. This used to be an UNCONDITIONAL
    # `Path(".assay") / f"{lane.name}.progress.jsonl"` for every R2 lane --
    # a CWD-relative path in the CONSUMER's live worktree, built by
    # interpolating an unvalidated lane name. Three defects in one line: it
    # broke B006(b)/A-292's "never the consumer's real worktree" rule (an R2
    # lane passed once and then refused forever with
    # `NO_MEASUREMENT`/`DIRTY_TREE`, reproduced), it let a lane named
    # `"../../../pwned/esc"` write NDJSON outside the repository, and it was
    # relative to the invoking CWD rather than to anything the verdict could
    # name. Progress is now OPT-IN and consumer-directed: `assay run
    # --progress PATH` (the same contract `--verdict-json` already has), and
    # `None` -- write nothing at all -- is the default for every lane.
    #
    # (B064) That opt-in is now a WHOLE-LANE stream rather than an R2-only
    # one. This line used to read `progress_path = progress_artifact if
    # r2_declared else None`, which is precisely what made `--progress` inert
    # on the R0/R1 lanes B064 was filed about: a lane that looks hung for
    # nine minutes got an empty file. The stream is opened once, by
    # `run_lane`/`cli`, and reaches every tier; the mutation sweep is handed
    # the same object rather than re-opening the path behind its own back.
    # B006(b): `baseline_snapshot` is always an ephemeral, assay-owned P22
    # checkout -- never the consumer's real worktree -- so this is exactly
    # the "snapshot-running call site" that is allowed to opt in explicitly.
    #
    # (B091/RW-33, P7 A3/A4 shared prerequisite) The baseline runs the SAME
    # plugin every candidate does (RW-33's materialized module is on
    # `PYTHONPATH`/`-p` for the whole lane, injected once above), but never
    # got `ASSAY_LIVENESS_EVENTS` -- so it wrote no side file at all, fully
    # INERT, exactly A2's own contract (`ASSAY_LIVENESS_EXIT` is NEVER set
    # for it, unchanged here). Wiring `ASSAY_LIVENESS_EVENTS` (never
    # `_EXIT`) onto the baseline's OWN env -- a plan copy used ONLY for this
    # one call, never mutating the shared `plan` the R2 dispatch below still
    # reads -- lets `expect_next_event_within_s` be computed from what the
    # baseline's tests actually measured (`slowest_test_s`) instead of
    # always falling back to `baseline_s / 4`.
    liveness_baseline_events_path: Path | None = None
    # (B091/D-23, P7 A4) The lane's own PERSISTENT candidates-events
    # directory -- named here, ONCE, so both the `LivenessRunner`
    # construction further down (the WRITER) and the `run_mutation` call
    # just below it (the READER, for `tests_completed`) use the identical
    # value, never two independently-typed-out paths that could drift.
    liveness_candidates_dir: Path | None = None
    baseline_plan = plan
    changed_diff_handoff: ChangedDiffHandoff | None = None
    reuse_sequential_supported: bool | None = None
    if liveness_injected:
        liveness_baseline_events_path = (
            liveness_dir
            if liveness_dir is not None
            else project_root / ".assay" / "liveness"
        ) / "baseline.ndjson"
        liveness_baseline_events_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            liveness_baseline_events_path.unlink()
        except FileNotFoundError:
            pass
        liveness_candidates_dir = liveness_baseline_events_path.parent / "candidates"
        baseline_plan = replace(
            plan,
            env_effective=MappingProxyType(
                {
                    **plan.env_effective,
                    liveness.ASSAY_LIVENESS_EVENTS_ENV: str(liveness_baseline_events_path),
                }
            ),
        )
    _LANE_PHASE.set("workspace")
    with prepared.materialize(timeout=deadline.remaining()) as baseline_snapshot:
        _LANE_PHASE.set("baseline setup")
        # (B245 U5a review) A directory-kind ingested lane anchors the tool's
        # own file paths on the cargo workspace root, which is read from the
        # committed manifests. It is resolved HERE, before the command runs,
        # so an unusable manifest is a lane-level BAD_LANE_CONFIG refusal
        # (like a tracked `<out>`) and never an R2 error beside a passing R0.
        cargo_workspace_root: Path | None = None
        if (
            r2_ingested
            and mutation_parsers.MUTATION_FORMAT_REGISTRY[
                lane.judge.mutation.format
            ].artifact_kind
            == "directory"
        ):
            cargo_workspace_root = _cargo_workspace_root(
                resolve_run_cwd(baseline_snapshot.project_root, plan),
                baseline_snapshot.root,
                prepared,
                timeout=deadline.remaining(),
            )
        if vocabulary.ARGV_PLACEHOLDER_CHANGED_DIFF in plan.argv_declared:
            # (B245 U5b, D7) The placeholder is legal only on an ingested
            # cargo-mutants changed_lines lane (config.py), whose workspace
            # root was just resolved. The diff exists BEFORE the baseline
            # unit, which is the only command that receives it. An error here
            # is a lane-level refusal, exactly like the workspace-root one.
            assert cargo_workspace_root is not None and scratch_root is not None
            changed_diff_handoff = _produce_changed_diff(
                lane,
                snapshot=baseline_snapshot,
                project_root=project_root,
                workspace_root=cargo_workspace_root,
                resolved_base=resolved_base,
                scratch_root=scratch_root,
                deadline=deadline,
            )
            baseline_plan = replace(baseline_plan, changed_diff=changed_diff_handoff)
        if cold_witness:
            assert r2_plan is not None
            r2_cwd = resolve_run_cwd(baseline_snapshot.project_root, r2_plan)
            if not supports_sequential_pytest(
                r2_plan.argv_effective,
                cwd=r2_cwd,
                env=r2_plan.env_effective,
            ):
                raise AssayError(
                    "cold witness is not eligible: not a sequential pytest command",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
        if reuse_source is not None:
            # Inspect the same committed snapshot whose baseline is about
            # to run. The invoking worktree can contain allowed dirty
            # paths, so it cannot be the source of pytest configuration.
            reuse_sequential_supported = supports_sequential_pytest(
                plan.argv_effective,
                cwd=resolve_run_cwd(baseline_snapshot.project_root, plan),
                env=plan.env_effective,
            )
        if progress_stream is not None:
            _LANE_PHASE.set("progress emission")
            progress_stream.emit(
                {
                    "event": "snapshot_materialized",
                    "phase": "baseline",
                    "commit": baseline_snapshot.commit,
                }
            )
        _LANE_PHASE.set("baseline setup")
        coverage_receipt_capture = None
        if cold_witness:
            coverage_receipt_capture = ReceiptCapture()
            baseline_plan = make_attempt_plan(
                baseline_plan,
                receipt_fd=coverage_receipt_capture.write_fd,
                target_node_id=None,
            )
        unit, coverage_receipt = _run_with_receipt_capture(
            coverage_receipt_capture,
            _execute_snapshot_unit,
            plan=baseline_plan,
            snapshot=baseline_snapshot,
            deadline=deadline,
            wants_coverage=r1_declared,
            coverage_artifact=coverage_artifact,
            coverage_format=coverage_format,
            coverage_producer=coverage_producer,
            coverage_normalizer=(
                adapter.normalize_coverage_text if r1_declared and adapter is not None else None
            ),
            process_runner=lane_process_runner,
            clock=clock,
            create_missing_parents=True,
            # (B078, round-1 blocker 1) THE fix for RG-45's actual lane.
            # `ui_unit` -- the confirmed live reproduction -- declares
            # `rigor = ["R0", "R1"]`, so it never reaches `run_lane`'s direct
            # R0-only branch: it comes through here, and the `CommandResult`
            # this baseline unit returns is what `build_r0_claim` (two lines
            # below) turns into the R0 claim. Wiring only the direct branch
            # shipped a feature that passed every test and did nothing for the
            # case it was built for.
            #
            # This is the BASELINE call site, and the only one that passes
            # this. `_execute_snapshot_unit`'s other two roles -- R2 candidate
            # re-executions and R3's canary halves -- take the default.
            result_report=lane.result_report,
            equivalence_artifact=equivalence_artifact,
            kill_signal_artifact=kill_signal_artifact,
            mutation_artifact=mutation_artifact,
            mutation_format=lane.judge.mutation.format if r2_ingested else None,
            progress=progress_stream,
            progress_heartbeat_seconds=progress_heartbeat_seconds,
            classify_r0_termination=True,
            classify_resource_contention=_gate_contention_attribution_enabled(),
        )
        _LANE_PHASE.set("descendant handling")
        result = unit.result
        _announce_r0_pressure(result, diagnostics=diagnostics)
        _LANE_PHASE.set("artifact collection")
        if cold_witness:
            coverage_facts = receipt_facts(coverage_receipt)
            coverage_proof_failure = survivor_proof_failure(
                coverage_receipt,
                process_exit_status=result.returncode,
                expected=coverage_facts,
                command="declared",
            )
        if coverage_proof_failure is not None:
            if (
                diagnostics is not None
                and "unsupported pytest hook configuration" in coverage_proof_failure
            ):
                print(
                    "assay: cold witness: coverage baseline "
                    + unsupported_hook_diagnostic(coverage_receipt),
                    file=diagnostics,
                )
            coverage_facts = None
        r0_claim = build_r0_claim(result)
        # (B091/RW-33, P7 A3) Computed here, once, right beside the baseline
        # measurement A1's own `budget_per_candidate_derived_s` already
        # reads (`mutation.baseline_wall_seconds`, the SAME function, never
        # a second derivation of "how long did the baseline take") -- fed to
        # the R2 dispatch's `LivenessRunner` further down, which never
        # recomputes it either. `None` when liveness was never injected
        # (`LivenessRunner` is never constructed in that case, so nothing
        # reads this).
        #
        # (B091 round-1 B2) ONE call, returning the whole calibration --
        # both bounds AND the two raw measurements the `plan` progress event
        # discloses (`worst_gap_s`, `slowest_test_s`). Previously this was
        # two calls parsing the same file for two halves of one answer;
        # collapsing them removes the seam entirely (B088's "two
        # derivations drift").
        liveness_calibration: liveness.LivenessCalibration | None = (
            liveness.compute_liveness_calibration(
                liveness_baseline_events_path,
                mutation.baseline_wall_seconds(result),
                idle_floor_s=lane.judge.mutation.liveness_idle_floor_s,
            )
            if liveness_injected
            else None
        )
        liveness_cpu_window_s = (
            lane.judge.mutation.liveness_cpu_window_s
            if lane.judge.mutation.liveness_cpu_window_s is not None
            else liveness._HUNG_CPU_WINDOW_S
        ) if liveness_injected else None
        liveness_idle_floor_s = (
            liveness_calibration.idle_floor_s
            if liveness_calibration is not None
            else None
        )

        if unit.post_reason is not None:
            # (B053/DA-R8) Say WHY, once, before the claims are built --
            # `diagnostics` is in scope here and is not in
            # `_execute_snapshot_unit`, which is why the facts travel on
            # `SnapshotUnitResult` rather than the sentence.
            post_detail = announce_refusal(
                post_command_refusal(
                    unit.post_reason,
                    where=baseline_snapshot.root,
                    recorded_commit=baseline_snapshot.commit,
                    dirty=unit.post_dirty,
                    observed_head=unit.post_observed_head,
                ),
                diagnostics=diagnostics,
            )
            # A-195, mirroring P20's own direct-path claim precedence: the
            # REAL R0 claim stands; every OTHER declared level becomes the
            # unchanged payload-free pair.
            #
            # (B053/A-439) Payload-free, but no longer sentence-free: ONE
            # refusal genuinely refuses every declared level above R0, and
            # the same sentence explains each of them. The R0 claim keeps
            # none -- it is the real measurement, not a refusal.
            claims = tuple(
                r0_claim
                if level == "R0"
                else Claim(
                    rigor=level,
                    source="computed",
                    status=Outcome.NO_MEASUREMENT,
                    verified_by_assay=True,
                    reason_code=unit.post_reason,
                    detail=post_detail.text if post_detail else None,
                    detail_dropped_bytes=(
                        post_detail.dropped_bytes if post_detail else None
                    ),
                )
                for level in rigor_levels
            )
            _LANE_PHASE.set("cleanup")
            return _PreparedOutcome(
                result=result,
                command_plan=plan,
                claims=claims,
                judgment=None,
                ended=iso_utc(clock()),
            )

        claims: tuple[Claim, ...] = (r0_claim,)
        # (B047 item 5) Filled by `evaluate_r1`'s `on_helper_invoked` channel
        # below, read after the snapshot is gone -- same shape and same reason
        # as `r2_early_claim`/`ingested_r2` above.
        helpers_seen: list[Helper] = []
        judgment_r1: JudgmentR1 | None = None
        added: diff.AddedLines | None = None
        targets: tuple[mutation.MutationTarget, ...] | None = None
        r2_early_claim: Claim | None = None
        # (B525) The composed selection warning, carried out of the snapshot
        # for the ONE place that can append it to a non-PASS R2 claim.
        r2_selection_omissions: tuple[selection_check.Omission, ...] = ()
        r2_selection_warning: str | None = None
        # (B053/DA-R4) The refusal behind `r2_early_claim` when -- and only
        # when -- that claim was built before the lane's own command outcome
        # was known, so its announcement can be deferred to the point where
        # the surviving claim is chosen. `None` on every other path.
        r2_deferred_early_error: AssayError | None = None
        # (B046) Filled inside this `with` block on an ingested lane, read
        # after it. Declared here beside `r2_early_claim` for its reason: both
        # carry a decision made while the snapshot was alive out to the claim
        # assembly that happens once it is gone.
        ingested_r2: "mutation.IngestedMutationResult | None" = None
        ingested_r2_error: AssayError | None = None
        relocated_lane_r2: Lane | None = None
        if unit.equivalence_error is not None:
            # A-279: the baseline declared `equivalence_artifact` and its
            # own command did not write it -- ERROR/EXEC_FAILED, before any
            # mutant. Set HERE, before diff/target resolution below, so that
            # work is skipped entirely rather than merely discarded (the
            # `r2_early_claim is None` guard on that block).
            #
            # (B053/DA-R4) NOT announced here. This is the one early-R2
            # refusal decided BEFORE the lane's own command outcome is known,
            # and if that command failed the claim assembly below discards
            # this claim in favour of `build_mutation_claim(result, None)` --
            # so announcing it here prints a sentence about a refusal the
            # verdict does not carry, which a consumer cannot reconcile with
            # the document in its hand. The announcement is deferred to the
            # point where the final R2 claim is CHOSEN (see
            # `r2_deferred_early_error` at the `elif r2_early_claim is not
            # None` branch). Deferred for THIS site only -- no general buffer:
            # every other early-R2 refusal below is set inside the
            # `result.outcome is Outcome.PASS` guard and therefore cannot be
            # superseded.
            r2_deferred_early_error = unit.equivalence_error
            # (B053/A-439) The one site whose `detail` cannot come from
            # `announce_refusal`'s return, because the announcement is
            # deferred and this claim may be discarded before it happens. It
            # comes from `refusal_detail(str(exc))` -- which is literally the
            # expression `announce_refusal` evaluates, on this same error --
            # so the byte copy holds either way: if this claim survives, the
            # deferred announcement prints the same `str(exc)` this line
            # bounded.
            equivalence_detail = refusal_detail(str(unit.equivalence_error))
            r2_early_claim = Claim(
                rigor="R2",
                source="computed",
                status=unit.equivalence_error.outcome,
                verified_by_assay=True,
                reason_code=unit.equivalence_error.reason_code,
                detail=equivalence_detail.text if equivalence_detail else None,
                detail_dropped_bytes=(
                    equivalence_detail.dropped_bytes if equivalence_detail else None
                ),
            )

        if r1_declared:
            if unit.profile_error is not None:
                # (B053/A-409) Announced HERE and not where the error was
                # caught (`_read_prepared_artifacts`): on a lane that does
                # not declare R1 the coverage read's failure never becomes a
                # claim at all, and announcing a refusal the verdict does not
                # carry would be a line with no document behind it.
                profile_claim = Claim(
                    rigor="R1",
                    source="computed",
                    status=unit.profile_error.outcome,
                    verified_by_assay=True,
                    reason_code=unit.profile_error.reason_code,
                )
                r1_claim = _r1_after_r0(profile_claim, result.termination)
                if r1_claim is profile_claim:
                    profile_detail = announce_refusal(
                        unit.profile_error, diagnostics=diagnostics
                    )
                    r1_claim = replace(
                        profile_claim,
                        detail=profile_detail.text if profile_detail else None,
                        detail_dropped_bytes=(
                            profile_detail.dropped_bytes if profile_detail else None
                        ),
                    )
                claims += (r1_claim,)
            else:
                relocated_lane = _relocate_source_roots(
                    lane,
                    project_root=project_root,
                    scratch_project_root=baseline_snapshot.project_root,
                )
                resolved_base_holder: list[str] = []
                added_holder: list[diff.AddedLines] = []
                r1_claim = evaluate_r1(
                    relocated_lane,
                    repo=baseline_snapshot.root,
                    project_root=baseline_snapshot.project_root,
                    # B101 P1: the carried pre-snapshot resolution is what
                    # R1 consumes; nothing is re-resolved inside the
                    # snapshot. `base` is only evaluate_r1's fallback for a
                    # direct (non-snapshot) caller and is never read when
                    # `resolved_base` is supplied. The effective
                    # declaration (possibly request-supplied, B019) is not
                    # known at this layer, so the resolved OID -- a valid
                    # spelling of itself -- stands in rather than
                    # `judge.base`, which is None for a request-owned lane.
                    base=resolved_base,
                    adapter=adapter,
                    resolved_base=resolved_base,
                    profile=unit.profile,
                    diagnostics=diagnostics,
                    sensitive_values=_plan_passthrough_values(plan),
                    on_base_resolved=resolved_base_holder.append,
                    on_added_resolved=added_holder.append,
                    remaining=deadline.remaining,
                    on_helper_invoked=_record_statement_position_helper(
                        helpers_seen
                    ),
                )
                r1_claim = _r1_after_r0(r1_claim, result.termination)
                claims += (r1_claim,)
                if r1_claim.coverage is None:
                    # (A-407) The judge refused AFTER the oracle ran, so the
                    # payload the helper produced went with it. `evaluate_r1`
                    # catches its own `AssayError` and renders a payload-free
                    # claim, which is the whole point of the R1 seam -- the
                    # refusal is REPORTED, not raised past the verdict. But
                    # `helpers_seen` was appended to the instant
                    # `statement_blocks` returned, one layer down in
                    # `_attribute_statements_for_lane`, so the entry outlives
                    # the claim that justified it and `assemble_verdict`'s
                    # B047-item-5 guard then refuses the whole run: the
                    # consumer is told about assay's `helpers[]` WIRING
                    # instead of about the stale profile or the `//line` file
                    # that is actually wrong, and `run_lane` never returns, so
                    # `--verdict-json` is never written.
                    #
                    # The entry is dropped HERE, at the site that took the
                    # payload away -- exactly the move
                    # `_replace_highest_higher_rigor_claim_with_git_failed`
                    # already makes for the cleanup-failure path -- so
                    # `assemble_verdict`'s guard stays a true assertion about
                    # wiring rather than becoming the message a consumer gets
                    # instead of the real refusal. Filtering inside that guard
                    # was the rejected alternative: it would swallow a genuine
                    # wiring defect too, which is the one thing the guard
                    # exists to catch.
                    #
                    # `supported_helper_roles` is the SINGLE definition of the
                    # correspondence rule (`verdict.py`, read by
                    # `Verdict._check_helpers` as well), so this adds no
                    # second copy of the table that could disagree with it.
                    #
                    # It is asked about the R1 claim ALONE, and that is exact
                    # rather than convenient: `helpers_seen` is created a few
                    # lines above and its ONLY producer is the
                    # `_record_statement_position_helper` sink handed to
                    # `evaluate_r1`, so every entry it holds at this point was
                    # produced by R1's own work. R2/R3 have not run yet and
                    # could not have contributed one. Should a second helper
                    # channel ever be added -- an `executable-code` entry from
                    # an R2 payload is the obvious candidate, since that role
                    # takes EITHER payload -- it must not share this sink, or
                    # this drop would void an entry whose own claim is still
                    # to come. Its own producer would carry its own drop, at
                    # the site that voids ITS payload; that is the rule, not
                    # this call's argument list.
                    kept = supported_helper_roles((r1_claim,))
                    helpers_seen[:] = [
                        helper for helper in helpers_seen if helper.role in kept
                    ]
                # wave-1 §6/A-264: R1 records its policy whenever R1 was
                # ATTEMPTED -- one case wider than "rendered a coverage
                # payload", mirroring A-183's identical R2 widening for
                # MUTATION_UNSUPPORTED. Without this, BRANCH_UNAVAILABLE and
                # TARGET_NOT_MEASURED could not record which target was
                # attempted or which floor was asked for.
                r1_attempted = r1_claim.coverage is not None or r1_claim.reason_code in (
                    ReasonCode.BRANCH_UNAVAILABLE,
                    ReasonCode.TARGET_NOT_MEASURED,
                )
                if r1_attempted:
                    # (P33/A-223f) `judgment.resolved.base` is the
                    # PRE-SNAPSHOT resolution against the consumer's own
                    # repository, and the base R1 actually diffed against
                    # must EQUAL it. Since B101 P1, R1 no longer re-resolves
                    # inside the snapshot -- it consumes that same carried
                    # OID (`evaluate_r1(resolved_base=...)`) -- so this is
                    # an invariant check rather than a reconciliation: if a
                    # future path ever hands R1 a different commit, the
                    # divergence between the commit assay measured and the
                    # one it recorded must be loud rather than silently
                    # resolved in favour of whichever value was assigned
                    # last.
                    # wave-1 §5/A-260: a whole-target R1 never resolves a
                    # base at all (`on_base_resolved` is never called on
                    # that path, evaluate_r1's own docstring), so
                    # `resolved_base_holder` stays empty for it -- this
                    # comparison is therefore skipped, never a forced
                    # IndexError, whenever R1 resolved no base of its own.
                    if resolved_base_holder and resolved_base_holder[0] != resolved_base:
                        raise AssayError(
                            f"the comparison commit resolved inside the "
                            f"snapshot ({resolved_base_holder[0]}) differs "
                            f"from the one resolved against the consumer "
                            f"repository ({resolved_base}); a verdict cannot "
                            f"record one base for a diff measured against "
                            f"another",
                            outcome=Outcome.ERROR,
                            reason_code=ReasonCode.GIT_FAILED,
                        )
                    r1_effective_mode = (
                        lane.judge.mode if lane.judge.mode is not None else "changed_lines"
                    )
                    r1_effective_require_branch = (
                        lane.judge.require_branch
                        if lane.judge.require_branch is not None
                        else False
                    )
                    judgment_r1 = JudgmentR1(
                        coverage_format=lane.judge.coverage.format,
                        # B045 (schema v9): the DECLARED producer, straight
                        # from the loaded lane -- `None` when the lane
                        # declared none, which `config` permits for every
                        # format outside
                        # `COVERAGE_PRODUCER_REQUIRED_FORMATS`. Wired in the
                        # same commit the field is added so it is never
                        # declared-but-never-populated: the parser has
                        # consumed this value since Wave B commit 4, and
                        # until now the verdict could not say which producer
                        # that was.
                        coverage_producer=lane.judge.coverage.producer,
                        coverage_artifact=lane.judge.coverage.artifact,
                        fail_under=lane.judge.fail_under,
                        allow_excluded=lane.judge.allow_excluded,
                        mode=r1_effective_mode,
                        # The lane preserves target declaration order for
                        # execution; the verdict model requires the wire
                        # tuple in Python's lexical order. Keep those two
                        # contracts separate at the producer boundary.
                        targets=(
                            tuple(sorted(lane.judge.targets))
                            if lane.judge.targets is not None
                            else None
                        ),
                        require_branch=r1_effective_require_branch,
                        # B074: the EFFECTIVE opt-out, recorded the same way
                        # `require_branch` beside it is. Emitted into the
                        # artifact only when true (`JudgmentR1.to_dict`), so a
                        # verdict from a lane that did not opt in is
                        # byte-identical to one this field never existed for.
                        allow_test_path_targets=(
                            lane.judge.allow_test_path_targets
                            if lane.judge.allow_test_path_targets is not None
                            else False
                        ),
                    )
                if added_holder:
                    added = added_holder[0]
            ended = iso_utc(clock())

        if r2_declared and result.outcome is Outcome.PASS and r2_early_claim is None:
            whole_file_r2 = (
                lane.judge.mode == "whole_target"
                and lane.judge.targets is not None
            )
            relocated_lane_r2 = _relocate_source_roots(
                lane,
                project_root=project_root,
                scratch_project_root=baseline_snapshot.project_root,
            )
            if added is None and not whole_file_r2:
                try:
                    # B101 P1: consume the carried pre-snapshot resolution;
                    # never re-resolve inside the snapshot.
                    resolved = measurability.check_resolved_base_is_head(
                        baseline_snapshot.root,
                        resolved_base,
                        remaining=deadline.remaining,
                    )
                    diff_text = git.run(
                        baseline_snapshot.root,
                        *_request_base_diff_args(
                            relocated_lane_r2,
                            repo_top=baseline_snapshot.root,
                            project_root=baseline_snapshot.project_root,
                            base_rev=resolved.base_rev,
                            head_rev=resolved.head_rev,
                        ),
                        remaining=deadline.remaining,
                    )
                    added = diff.parse_added_lines(diff_text)
                except AssayError as exc:
                    detail = announce_refusal(exc, diagnostics=diagnostics)
                    r2_early_claim = Claim(
                        rigor="R2",
                        source="computed",
                        status=exc.outcome,
                        verified_by_assay=True,
                        reason_code=exc.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    )
            if r2_ingested:
                # (B046) The ingested path needs the lane's relocated source
                # roots -- to prove every file the report names is one the
                # lane declared -- and, under `changed_lines`, the diff
                # computed just above. It needs NO `targets`: candidate
                # DISCOVERY is what the foreign tool already did, and running
                # assay's own site generation here would be assay computing a
                # candidate list it then throws away (and, for `javascript`,
                # would reach `generate_mutation_sites`, which is
                # `UNSUPPORTED` by design -- that is what makes this the
                # ingested path).
                pass
            elif whole_file_r2:
                try:
                    targets = _mutation_targets_whole(
                        prepared=prepared,
                        snapshot_repo_top=baseline_snapshot.root,
                        project_prefix=project_prefix,
                        deadline=deadline,
                        adapter=adapter,
                        source_root_paths=relocated_lane_r2.judge.source_root_paths,
                        targets=lane.judge.targets or (),
                        # (B074) The SAME declaration R1 resolved, so the same
                        # effective policy -- absent means False, resolved
                        # here exactly as `evaluate_r1` resolves it for its
                        # own twin of this gate.
                        allow_test_path_targets=(
                            lane.judge.allow_test_path_targets
                            if lane.judge.allow_test_path_targets is not None
                            else False
                        ),
                    )
                except AssayError as exc:
                    # B033/A-325: the verdict stays as closed as it was --
                    # `judgment.r2` has no `targets` field and gains none
                    # (A-138/A-170) -- so WHICH declared target failed WHICH
                    # gate is written to the caller's diagnostics stream,
                    # exactly as A-322 does for a probe refusal. Without
                    # this, a whole-target R2 refusal is a bare
                    # `BAD_LANE_CONFIG` and the consumer has to guess which
                    # of N declared targets it names.
                    #
                    # (B053/A-409) That line is now the ONE emitter's line,
                    # so B033's diagnosis and every other refusal's are the
                    # same sentence in the same format. The lane and the
                    # step stay -- as a SECOND, indented context line, never
                    # a second copy of the message, which is how two
                    # spellings of one refusal drift apart.
                    detail = announce_refusal(exc, diagnostics=diagnostics)
                    if diagnostics is not None:
                        print(
                            f"  in lane {lane.name!r}, resolving R2 "
                            f"whole-target mutation targets",
                            file=diagnostics,
                        )
                    # (B053/A-439) The wire carries the ONE line's message,
                    # not the indented context line below it: `detail` is a
                    # copy of the refusal's own sentence, and the lane/step
                    # context is already on the document as `lane` and the
                    # claim's own `rigor`.
                    r2_early_claim = Claim(
                        rigor="R2",
                        source="computed",
                        status=exc.outcome,
                        verified_by_assay=True,
                        reason_code=exc.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    )
            elif added is not None:
                relocated_lane_r2 = _relocate_source_roots(
                    lane,
                    project_root=project_root,
                    scratch_project_root=baseline_snapshot.project_root,
                )
                try:
                    targets = _mutation_targets_from_diff(
                        added,
                        prepared=prepared,
                        deadline=deadline,
                        adapter=adapter,
                        snapshot_repo_top=baseline_snapshot.root,
                        source_root_paths=relocated_lane_r2.judge.source_root_paths,
                        source_root_files=_source_root_file_keys(
                            relocated_lane_r2.judge.source_roots,
                            repo_top=baseline_snapshot.root,
                            project_root=baseline_snapshot.project_root,
                        ),
                    )
                except AssayError as exc:
                    detail = announce_refusal(exc, diagnostics=diagnostics)
                    r2_early_claim = Claim(
                        rigor="R2",
                        source="computed",
                        status=exc.outcome,
                        verified_by_assay=True,
                        reason_code=exc.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    )

            # (B046) The ingested read happens HERE, inside the `with`, and
            # not beside the native `run_mutation` call below -- because
            # `baseline_snapshot` is torn down the moment this block ends, and
            # ingestion is entirely about that snapshot: the report's
            # `projectRoot` is compared against the directory the command ran
            # in, and every file key is resolved against the snapshot's repo
            # top. Doing it below would compare against paths that no longer
            # exist.
            #
            # Note what is NOT here: no executor, no per-mutant snapshot, no
            # deadline arithmetic. The lane's own argv already ran the
            # mutation tool ONCE, inside this snapshot, as part of the R0
            # command -- so R2 costs nothing beyond reading a file the run has
            # already produced, and the commit binding is the snapshot's,
            # exactly as it is for coverage (A-161).
            if r2_ingested and r2_early_claim is None:
                ingested_r2_error = unit.mutation_report_error
                # (B245 U5c) The zero-mutant shape: R0 PASSED by exit code
                # (this block is reached only on a PASS, and an `Absent`
                # report cannot decide R0), the tool wrote no report, and
                # the lane is a changed_lines lane whose placeholder diff
                # was handed over -- the tool was told to mutate only the
                # diff, and the diff selected nothing. Every other absent
                # state (no handoff, i.e. whole_target) keeps its
                # fail-closed refusal.
                zero_mutant = (
                    unit.directory_report is not None
                    and isinstance(unit.directory_report.state, _DirectoryAbsent)
                    and changed_diff_handoff is not None
                )
                if zero_mutant:
                    ingested_r2_error = None
                if ingested_r2_error is None and changed_diff_handoff is not None:
                    ingested_r2_error = _changed_diff_tamper_error(
                        changed_diff_handoff
                    )
                if ingested_r2_error is None and zero_mutant:
                    assert relocated_lane_r2 is not None and added is not None
                    ingested_r2 = mutation.synthesize_zero_mutant_result(
                        added,
                        repo_top=baseline_snapshot.root,
                        source_root_paths=relocated_lane_r2.judge.source_root_paths,
                    )
                elif ingested_r2_error is None:
                    assert relocated_lane_r2 is not None
                    raw_report: bytes | safeio.DirectoryArtifact
                    if unit.directory_report is not None:
                        # (B245 U5a) `unit.mutation_report_error` is None only
                        # for a usable Present state (`_directory_report_error`).
                        present = unit.directory_report.state
                        assert isinstance(present, _DirectoryPresent)
                        raw_report = present.artifact
                    else:
                        assert unit.mutation_report_bytes is not None
                        raw_report = unit.mutation_report_bytes
                    try:
                        ingested_r2 = _ingest_r2_report(
                            raw_report,
                            lane=lane,
                            relocated_lane=relocated_lane_r2,
                            plan=plan,
                            snapshot=baseline_snapshot,
                            prepared=prepared,
                            deadline=deadline,
                            added=added,
                            project_prefix=project_prefix,
                            workspace_root=cargo_workspace_root,
                        )
                    except AssayError as exc:
                        ingested_r2_error = exc
        # (B525) The selection check runs LAST inside the snapshot, and only
        # on a recognised native pytest lane: `targets` is then resolved and
        # `prepared`'s manifest is still alive, which is exactly what the
        # check reads. `r2_selection_warning` is carried out of the `with`
        # like `r2_early_claim`, because the claim assembly that needs it
        # happens once the baseline snapshot is closed.
        if (
            r2_declared
            and not r2_ingested
            and r2_early_claim is None
            and adapter is not None
            and adapter.name == "python"
            and targets is not None
        ):
            try:
                r2_selection_omissions = _test_selection_omissions(
                    plan=plan,
                    prepared=prepared,
                    snapshot=baseline_snapshot,
                    snapshot_repo_top=baseline_snapshot.root,
                    project_prefix=project_prefix,
                    source_root_paths=relocated_lane_r2.judge.source_root_paths,
                    targets=targets,
                    deadline=deadline,
                    strict=lane.judge.mutation.strict_test_selection,
                )
            except AssayError as exc:
                # A walk that ran out of lane time, or a strict lane whose
                # argv cannot be read, is R2's own refusal, announced and
                # carried exactly like every other one; nothing is guessed
                # from a partial walk.
                detail = announce_refusal(exc, diagnostics=diagnostics)
                r2_early_claim = Claim(
                    rigor="R2",
                    source="computed",
                    status=exc.outcome,
                    verified_by_assay=True,
                    reason_code=exc.reason_code,
                    detail=detail.text if detail else None,
                    detail_dropped_bytes=(detail.dropped_bytes if detail else None),
                )
            if r2_selection_omissions:
                r2_selection_warning = selection_check.compose_warning(
                    r2_selection_omissions
                )
                if lane.judge.mutation.strict_test_selection:
                    strict_error = LaneConfigError(
                        f"lane {lane.name!r} declares "
                        f"judge.mutation.strict_test_selection = true and its "
                        f"explicit test-file selection omits tests of the "
                        f"mutated code: {r2_selection_warning}"
                    )
                    detail = announce_refusal(strict_error, diagnostics=diagnostics)
                    r2_early_claim = Claim(
                        rigor="R2",
                        source="computed",
                        status=strict_error.outcome,
                        verified_by_assay=True,
                        reason_code=strict_error.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    )
                elif diagnostics is not None:
                    print(r2_selection_warning, file=diagnostics)
        _LANE_PHASE.set("cleanup")

    judgment_r2: JudgmentR2 | None = None
    #: Reviewer repair: an :class:`~assay.errors.AssayError` ESCAPING
    #: :func:`~assay.mutation.run_mutation` is an ORCHESTRATION fault -- a P22
    #: worker failure, or a mutant that left its own snapshot dirty/moved
    #: (A-195) -- not a judged R2 outcome. The handoff's terminal table stops
    #: the lane on both ("P22 worker failure ... no R3"; "unit writes
    #: Git-visible support state ... no later unit"), so the pair is carried
    #: forward to every declared LATER level rather than letting R3 start two
    #: more snapshot units and render a judged canary verdict beside an R2
    #: claim that says the lane could not be measured. A judged R2 FAIL
    #: (MUTANTS_SURVIVED), an INCONCLUSIVE, a discovered-deadline
    #: LANE_TIMEOUT payload, or the max+1 sentinel are NOT such faults: they
    #: are real measurements and R3 still runs after them.
    r2_orchestration_fault: AssayError | None = None
    if r2_declared:
        if result.outcome is not Outcome.PASS:
            claims += (mutation.build_mutation_claim(result, None),)
        elif r2_early_claim is not None:
            # (B053/DA-R4) The early claim SURVIVED into the document, so the
            # deferred refusal above is now a refusal the verdict really
            # carries and owes its one line. Announced exactly once, here,
            # because this branch is reached exactly once.
            if r2_deferred_early_error is not None:
                announce_refusal(r2_deferred_early_error, diagnostics=diagnostics)
            claims += (r2_early_claim,)
        elif r2_ingested:
            # (B046) The read already happened inside the snapshot's own
            # `with` block above; this is only the JUDGMENT.
            if ingested_r2_error is not None:
                # (B053/A-409) Both producers of this error land here -- the
                # unread/absent report (`unit.mutation_report_error`) and
                # `ingest_mutation_report`'s own refusal -- so one call
                # announces both, exactly once.
                ingested_detail = announce_refusal(
                    ingested_r2_error, diagnostics=diagnostics
                )
                claims += (
                    Claim(
                        rigor="R2",
                        source="computed",
                        status=ingested_r2_error.outcome,
                        verified_by_assay=True,
                        reason_code=ingested_r2_error.reason_code,
                        detail=ingested_detail.text if ingested_detail else None,
                        detail_dropped_bytes=(
                            ingested_detail.dropped_bytes if ingested_detail else None
                        ),
                    ),
                )
            else:
                assert ingested_r2 is not None
                assert lane.judge is not None and lane.judge.mutation is not None
                # (B050/A-427, superseding A-379's no-fork note) An ingested
                # R2 claim is still judged by the SAME `judge_mutation` a
                # native one is -- same precedence, same terminals -- but it
                # now supplies the FLOOR it declared. That floor is written
                # onto the wire by `_build_ingested_judgment_r2` from this
                # same `lane.judge.mutation.fail_under`, so the document
                # records exactly the number that judged it, and
                # `verify.py`'s `_check_r2_rederivation` re-derives the
                # status by reading that number back and calling this same
                # function. The v9 property survives the change: the status
                # is still derivable with no external policy input, because
                # the policy is now IN the artifact.
                r2_claim = mutation.build_mutation_claim(
                    result,
                    ingested_r2.mutation,
                    fail_under=lane.judge.mutation.fail_under,
                    # B070/v11: the fifth disposition, from the same object
                    # `_build_ingested_judgment_r2` writes onto the wire two
                    # lines down -- one value, one read, so the number that
                    # judged the claim and the list the document records can
                    # never disagree.
                    discarded=len(ingested_r2.discarded),
                )
                claims += (r2_claim,)
                # `ingested_r2.mutation` is always a concrete `Mutation`:
                # ingest either returns the complete normalized payload or
                # raises a typed refusal above. Unlike native R2's
                # `UNSUPPORTED` capability marker, this branch has no
                # payload-free success shape.
                judgment_r2 = _build_ingested_judgment_r2(
                    lane, ingested_r2, changed_diff=changed_diff_handoff
                )
            ended = iso_utc(clock())
        else:
            assert targets is not None
            # (B091/D-23) The three closed shapes `judge.mutation.
            # budget_per_candidate` can now take, resolved HERE -- the one
            # place that both reads the raw declaration and prints a WARN a
            # human can see. `None`/`"auto"` (an omitted key defaults to
            # "auto", config.py's own doc on `MutationConfig.
            # budget_per_candidate`) asks `run_mutation` to derive the bound
            # itself from the measured baseline; `"none"` is the explicit
            # opt-out B090 could previously only reach by SILENCE, so it gets
            # a WARN here rather than passing through unremarked; anything
            # else is an explicit duration, parsed exactly as before.
            declared_budget_per_candidate = lane.judge.mutation.budget_per_candidate
            budget_per_candidate_auto = declared_budget_per_candidate in (
                None,
                MUTATION_BUDGET_PER_CANDIDATE_AUTO,
            )
            budget_per_candidate_none = (
                declared_budget_per_candidate == MUTATION_BUDGET_PER_CANDIDATE_NONE
            )
            explicit_budget_per_candidate_seconds: float | None = None
            if not budget_per_candidate_none and not budget_per_candidate_auto:
                assert declared_budget_per_candidate is not None
                explicit_budget_per_candidate_seconds = parse_duration(
                    declared_budget_per_candidate
                )
            # (B091/D-23/RW-33) Candidates ONLY get the liveness-stamping
            # runner -- constructed fresh per lane run, never reused across
            # lanes -- so `ASSAY_LIVENESS_EXIT=1` is set for every candidate
            # while the baseline just above (already executed by this point,
            # via `process_runner` unchanged) never sees it. When liveness
            # was not injected into `plan` (non-pytest argv, non-python
            # language, or an ingested lane), `process_runner` is used
            # verbatim -- byte-for-byte the pre-B091 candidate path.
            # (P4/S3) The plan-time eligibility decision is disclosed by
            # `plan.progress_bound` on the progress stream only. It is not a
            # verdict field. CPU readability cannot be known until a
            # candidate starts, so an unreadable first CPU series demotes
            # that candidate at runtime and records the evidence decision
            # `budget-expired-watch-unarmed` instead:
            #
            #   * liveness was injected (the plugin is in the plan), AND
            #   * the BASELINE's own events file carries plugin records (the
            #     plugin really ran, so a candidate's progress is observable),
            #     AND
            #   * the candidate's process-tree CPU is readable at runtime
            #     (checked at its first successful `/proc` read; if it never
            #     is, `LivenessRunner` falls back to a binding budget).
            #
            # Every other run -- non-pytest argv, non-Python language, an
            # ingested lane, a plugin that never wrote anything -- keeps its
            # per-candidate budget EXACTLY as declared. Nothing is refused by
            # name here: design §3.1's rule is that a cap is removed only where
            # a watch exists, and this is the per-run form of it.
            watch_armed = liveness_injected and liveness.plugin_events_observed(
                liveness_baseline_events_path
            )
            progress_watch_reason = (
                "armed"
                if watch_armed
                else (
                    "liveness-not-injected:" + liveness_reason
                    if not liveness_injected
                    else "baseline-produced-no-plugin-events"
                )
            )
            if budget_per_candidate_none and diagnostics is not None:
                # (P4 fix 1, item A) Do not call this genuinely unbounded:
                # native R2 still passes the lane's remaining time as the
                # command timeout, and config refuses budget="unbounded"
                # with budget_per_candidate="none". With no per-candidate
                # timeout, though, one candidate may consume all of that
                # remaining lane time. Name why the progress watch is absent
                # so the warning describes the actual last bound.
                if watch_armed:
                    limit = "the progress watch is armed"
                else:
                    limit = (
                        "the progress watch is not armed because "
                        f"{progress_watch_reason}"
                    )
                print(
                    f"assay: WARN: lane {lane.name!r} declares "
                    f"judge.mutation.budget_per_candidate = 'none' -- "
                    f"there is no per-candidate wall timeout; {limit}, "
                    f"so a candidate may use the remaining lane budget",
                    file=diagnostics,
                )
            if liveness_injected:
                assert liveness_calibration is not None
                assert liveness_candidates_dir is not None
                candidate_process_runner: ProcessRunner = liveness.LivenessRunner(
                    events_dir=liveness_candidates_dir,
                    expect_next_event_within_s=(
                        liveness_calibration.expect_next_event_within_s
                    ),
                    pre_first_event_within_s=(
                        liveness_calibration.pre_first_event_within_s
                    ),
                    cpu_window_s=lane.judge.mutation.liveness_cpu_window_s,
                    # (P4/S1,S2) The two CPU progress bounds, from the SAME
                    # calibration that already governs the idle rule: one
                    # measurement, one set of bounds, never a second
                    # derivation of "how long does this suite take".
                    cpu_without_progress_bound_s=(
                        liveness_calibration.cpu_without_progress_bound_s
                        if watch_armed
                        else None
                    ),
                    per_test_cpu_baseline_s=(
                        liveness_calibration.per_test_baseline_s
                        if watch_armed
                        else None
                    ),
                    # (P4/S2) `jobs > 1` runs the suite distributed, where
                    # "exactly one test in flight" is false by construction.
                    per_test_xdist=lane.judge.mutation.jobs > 1,
                    # (P4/S3) The budget is advisory while candidate CPU has
                    # been read and the event stream is intact (one WARN on
                    # first overrun). It binds when candidate CPU was never
                    # readable, or when a previously observed event stream
                    # breaks; a later CPU read failure with an intact stream
                    # leaves it advisory.
                    # CPU/per-test/no-progress bounds stop an intact watched
                    # run; a stream break disarms those bounds.
                    advisory_budget_s=(
                        explicit_budget_per_candidate_seconds
                        if (
                            watch_armed
                            and explicit_budget_per_candidate_seconds is not None
                        )
                        else (
                            # The SAME derivation `run_mutation` makes for the
                            # binding case (`budget_per_candidate_auto`), so the
                            # advisory number and the derived number can never
                            # disagree.
                            mutation.auto_budget_per_candidate_seconds(
                                mutation.baseline_wall_seconds(result)
                            )
                            if watch_armed and budget_per_candidate_auto
                            else None
                        )
                    ),
                )
            else:
                candidate_process_runner = lane_process_runner
            reuse_witnesses: dict[str, tuple[str, str]] = {}
            if reuse_source is not None:
                from .reuse import eligible_witnesses

                assert reuse_sequential_supported is not None
                if reuse_sequential_supported:
                    reuse_witnesses = eligible_witnesses(
                        reuse_source,
                        sequential_pytest_supported=True,
                    )
                elif diagnostics is not None:
                    print(
                        "assay: --reuse-from witness replay is unsupported for "
                        "this lane command; every current candidate will run "
                        "fully after baseline PASS",
                        file=diagnostics,
                    )
            if cold_witness:
                assert r2_plan is not None and witness_dir is not None
                if (
                    coverage_facts is None
                    or coverage_facts.duplicates != 0
                    or coverage_facts.runtime_fingerprint_sha256 is None
                ):
                    raise mutation.R2CommandProofError(
                        "cold witness: coverage baseline proof failed: "
                        f"{coverage_proof_failure or 'the collection or runtime facts are incomplete'}"
                    )
                r2_manifest_sidecar = witness_dir / "r2-manifest.txt"
                try:
                    _LANE_PHASE.set("workspace")
                    with prepared.materialize(timeout=deadline.remaining()) as r2_snapshot:
                        _LANE_PHASE.set("baseline setup")
                        r2_cwd = resolve_run_cwd(r2_snapshot.project_root, r2_plan)
                        if not mutation.supports_sequential_pytest(
                            r2_plan.argv_effective,
                            cwd=r2_cwd,
                            env=r2_plan.env_effective,
                        ):
                            raise mutation.R2CommandProofError(
                                "cold witness: the R2 command is not sequential "
                                "under the committed pytest configuration"
                            )
                        r2_injection = inject_witness_plugin(
                            r2_plan,
                            plugin_dir=witness_dir,
                            cwd=r2_cwd,
                            liveness_plugin_path=(
                                Path(liveness_plugin_path)
                                if liveness_plugin_path is not None
                                else None
                            ),
                        )
                        if not r2_injection.active:
                            raise mutation.R2CommandProofError(
                                "cold witness: the R2 baseline cannot load the "
                                "trusted pytest receipt plugin"
                            )
                        r2_receipt_capture = ReceiptCapture()
                        r2_attempt_plan = make_attempt_plan(
                            r2_injection.plan,
                            receipt_fd=r2_receipt_capture.write_fd,
                            target_node_id=None,
                            manifest_path=r2_manifest_sidecar,
                        )
                        r2_unit, r2_receipt = _run_with_receipt_capture(
                            r2_receipt_capture,
                            _execute_snapshot_unit,
                            plan=r2_attempt_plan,
                            snapshot=r2_snapshot,
                            deadline=deadline,
                            wants_coverage=False,
                            coverage_artifact=None,
                            coverage_format=None,
                            coverage_producer=None,
                            process_runner=lane_process_runner,
                            clock=clock,
                            create_missing_parents=True,
                            progress=progress_stream,
                            progress_heartbeat_seconds=progress_heartbeat_seconds,
                            progress_phase="r2-baseline",
                        )
                        if r2_unit.post_reason is not None:
                            post_reason_message = {
                                ReasonCode.DIRTY_TREE: (
                                    "the R2 baseline left a dirty Git worktree after the "
                                    "command ran; its result no longer represents its own commit"
                                ),
                                ReasonCode.HEAD_CHANGED: (
                                    "the R2 baseline changed HEAD after the command ran; "
                                    "its result no longer represents its own commit"
                                ),
                            }[r2_unit.post_reason]
                            raise AssayError(
                                post_reason_message,
                                outcome=Outcome.NO_MEASUREMENT,
                                reason_code=r2_unit.post_reason,
                            )
                        r2_result = r2_unit.result
                        if (
                            r2_result.outcome is Outcome.BUDGET_EXCEEDED
                            and r2_result.reason_code is ReasonCode.LANE_TIMEOUT
                        ):
                            raise mutation.R2BaselineTimeoutError(
                                "cold witness: the no-coverage R2 baseline reached "
                                "the lane deadline"
                            )
                        if r2_result.outcome is not Outcome.PASS:
                            raise mutation.R2CommandProofError(
                                "cold witness: the no-coverage R2 baseline did not pass"
                            )
                        r2_facts = receipt_facts(r2_receipt)
                        r2_proof_failure = survivor_proof_failure(
                            r2_receipt,
                            process_exit_status=r2_result.returncode,
                            expected=r2_facts,
                            command="r2",
                        )
                        if r2_proof_failure is None:
                            assert r2_facts is not None
                            if (
                                r2_facts.collection_count
                                != coverage_facts.collection_count
                                or r2_facts.collection_sha256
                                != coverage_facts.collection_sha256
                            ):
                                r2_proof_failure = (
                                    "the no-coverage R2 baseline test collection "
                                    "differs from the coverage baseline"
                                )
                        if r2_proof_failure is not None:
                            if (
                                diagnostics is not None
                                and "unsupported pytest hook configuration" in r2_proof_failure
                            ):
                                print(
                                    "assay: cold witness: no-coverage R2 baseline "
                                    + unsupported_hook_diagnostic(r2_receipt),
                                    file=diagnostics,
                                )
                            raise mutation.R2CommandProofError(
                                "cold witness: no-coverage R2 baseline proof failed: "
                                f"{r2_proof_failure}"
                            )
                        assert r2_facts is not None
                        try:
                            manifest_bytes = safeio.read_bounded_file(
                                witness_dir,
                                "r2-manifest.txt",
                                limit=MAX_INTERNAL_MANIFEST_BYTES,
                            )
                            if manifest_bytes is None:
                                raise ValueError("manifest is missing")
                            if manifest_bytes and not manifest_bytes.endswith(b"\n"):
                                raise ValueError("manifest is missing its final newline")
                            r2_manifest_node_ids = tuple(
                                line.decode("utf-8", errors="strict")
                                for line in manifest_bytes.splitlines()
                            )
                        except (AssayError, OSError, UnicodeDecodeError, ValueError) as exc:
                            raise mutation.R2CommandProofError(
                                "cold witness: the no-coverage R2 baseline manifest "
                                "is unreadable"
                            ) from exc
                        if (
                            len(r2_manifest_node_ids) != r2_facts.collection_count
                            or r2_command.collection_digest(r2_manifest_node_ids)
                            != r2_facts.collection_sha256
                        ):
                            raise mutation.R2CommandProofError(
                                "cold witness: the no-coverage R2 manifest digest "
                                "does not match its receipt"
                            )
                        relative_cwd = r2_cwd.relative_to(r2_snapshot.root).as_posix()
                        coverage_baseline_facts = R2BaselineFacts(
                            collection_count=coverage_facts.collection_count,
                            collection_sha256=coverage_facts.collection_sha256,
                            duplicates=coverage_facts.duplicates,
                            hook_fingerprint_sha256=coverage_facts.hook_fingerprint_sha256,
                            hook_count=coverage_facts.hook_count,
                            runtime_fingerprint_sha256=coverage_facts.runtime_fingerprint_sha256,
                        )
                        r2_baseline_facts = R2BaselineFacts(
                            collection_count=r2_facts.collection_count,
                            collection_sha256=r2_facts.collection_sha256,
                            duplicates=r2_facts.duplicates,
                            hook_fingerprint_sha256=r2_facts.hook_fingerprint_sha256,
                            hook_count=r2_facts.hook_count,
                            runtime_fingerprint_sha256=r2_facts.runtime_fingerprint_sha256,
                            wall_s=mutation.baseline_wall_seconds(r2_result),
                        )
                        r2_command_payload = R2Command(
                            transform=r2_command.R2_TRANSFORM_ID,
                            argv_declared=tuple(plan.argv_declared),
                            argv_transformed=tuple(
                                r2_command.transform_argv(plan.argv_declared)
                            ),
                            appended=r2_command.R2_APPENDED,
                            cwd=relative_cwd,
                            config_sha256=r2_facts.config_sha256,
                            coverage_baseline=coverage_baseline_facts,
                            r2_baseline=r2_baseline_facts,
                        )
                        _LANE_PHASE.set("cleanup")
                    _LANE_PHASE.set("artifact collection")
                    if r2_manifest is not None:
                        temporary_name = None
                        descriptor = None
                        try:
                            r2_manifest.parent.mkdir(parents=True, exist_ok=True)
                            descriptor, temporary_name = tempfile.mkstemp(
                                prefix=".assay-r2-manifest-",
                                dir=r2_manifest.parent,
                            )
                            with os.fdopen(descriptor, "wb") as stream:
                                descriptor = None
                                stream.write(manifest_bytes)
                                stream.flush()
                            os.replace(temporary_name, r2_manifest)
                            temporary_name = None
                        except OSError as exc:
                            raise mutation.R2ManifestWriteError(
                                f"cold witness: could not atomically write R2 manifest "
                                f"{r2_manifest}: {exc}"
                            ) from exc
                        finally:
                            if descriptor is not None:
                                os.close(descriptor)
                            if temporary_name is not None:
                                try:
                                    os.unlink(temporary_name)
                                except FileNotFoundError:
                                    pass
                except AssayError as exc:
                    if isinstance(exc, mutation.R2BaselineTimeoutError):
                        raise
                    if exc.reason_code is ReasonCode.LANE_TIMEOUT:
                        raise mutation.R2BaselineTimeoutError(
                            f"cold witness: the no-coverage R2 baseline ran out "
                            f"of lane time: {exc}"
                        ) from exc
                    raise
            # (WP1) `candidate_fail_fast` is the lane's opt-in to candidate-only
            # `-x` and no coverage. A cold-witness run already stops at the
            # first verified failure under its own no-coverage command, so the
            # lane key is not applied there (and stays out of the identity).
            candidate_fail_fast = _resolve_candidate_fail_fast(
                lane.judge.mutation.candidate_fail_fast,
                cold_witness=cold_witness,
                diagnostics=diagnostics,
            )
            if candidate_fail_fast:
                _candidate_fail_fast_preflight(
                    prepared=prepared,
                    # The baseline's own plan and runner: the liveness runner
                    # is per-candidate machinery, and the plugin needs the
                    # events path the baseline plan already carries.
                    plan=baseline_plan,
                    deadline=deadline,
                    process_runner=lane_process_runner,
                    clock=clock,
                    baseline_seconds=_baseline_seconds(result),
                    liveness_plugin_path=(
                        Path(liveness_plugin_path)
                        if liveness_plugin_path is not None
                        else None
                    ),
                )
            _LANE_PHASE.set("lane command")
            try:
                mutation_result = mutation.run_mutation(
                    baseline=result,
                    prepared=prepared,
                    candidate_fail_fast=candidate_fail_fast,
                    plan=r2_plan if cold_witness else plan,
                    deadline=deadline,
                    targets=targets,
                    context_sources=_mutation_context_sources(
                        prepared=prepared,
                        snapshot_repo_top=baseline_snapshot.root,
                        source_root_paths=relocated_lane_r2.judge.source_root_paths,
                        adapter=adapter,
                        deadline=deadline,
                        target_source_identities=frozenset(
                            target.path for target in targets
                        ),
                    ),
                    adapter=adapter,
                    jobs=lane.judge.mutation.jobs,
                    schedule=_schedule_options(lane.judge.mutation),
                    max_mutants=lane.judge.mutation.max_mutants,
                    operators=lane.judge.mutation.operators,
                    process_runner=candidate_process_runner,
                    clock=clock,
                    liveness_active=liveness_injected,
                    liveness_reason=liveness_reason,
                    liveness_plugin=liveness_plugin_path,
                    # (B091/D-23, P7 A4) All four `None` for every
                    # non-liveness lane, matching the three fields just
                    # above.
                    liveness_baseline_events_path=liveness_baseline_events_path,
                    liveness_slowest_test_s=(
                        liveness_calibration.slowest_test_s
                        if liveness_calibration is not None
                        else None
                    ),
                    liveness_expect_next_event_within_s=(
                        liveness_calibration.expect_next_event_within_s
                        if liveness_calibration is not None
                        else None
                    ),
                    # (B091 round-1 B2) The two NEW disclosed figures: the
                    # measurement the bound is actually derived from, and
                    # the separate bound governing the window before a
                    # candidate's first event.
                    liveness_worst_gap_s=(
                        liveness_calibration.worst_gap_s
                        if liveness_calibration is not None
                        else None
                    ),
                    liveness_pre_first_event_within_s=(
                        liveness_calibration.pre_first_event_within_s
                        if liveness_calibration is not None
                        else None
                    ),
                    liveness_cpu_window_s=liveness_cpu_window_s,
                    liveness_idle_floor_s=liveness_idle_floor_s,
                    liveness_watch_armed=watch_armed,
                    liveness_watch_reason=progress_watch_reason,
                    # (P4/S3) The two figures the `plan` record discloses, from
                    # the same calibration the runner was built with -- so the
                    # stream and the runner can never describe different
                    # bounds.
                    liveness_cpu_without_progress_bound_s=(
                        liveness_calibration.cpu_without_progress_bound_s
                        if watch_armed and liveness_calibration is not None
                        else None
                    ),
                    liveness_per_test_baseline_s=(
                        liveness_calibration.per_test_baseline_s
                        if watch_armed and liveness_calibration is not None
                        else {}
                    ),
                    liveness_events_dir=liveness_candidates_dir,
                    equivalence_artifact=equivalence_artifact,
                    kill_signal_artifact=kill_signal_artifact,
                    baseline_equivalence=unit.baseline_equivalence,
                    # (B092) One resolved native-R2 identity declaration is
                    # handed to `run_mutation`, which derives the one judge
                    # digest shared by resume reads and state-record writes.
                    identity_exclude=lane.judge.mutation.identity_exclude,
                    budget_per_candidate_seconds=explicit_budget_per_candidate_seconds,
                    budget_per_candidate_auto=budget_per_candidate_auto,
                    progress_stream=progress_stream,
                    # A sharded run needs the same authoritative state root
                    # `run_mutation` requires for `resume` (its own guard:
                    # "an ephemeral snapshot cannot own resume evidence") --
                    # sharding a lane is exactly the long-running case this
                    # exists to make crash-resumable, so a bare `--shard`
                    # with no `--resume` still gets persisted candidate
                    # records, even though this particular invocation never
                    # reads them back.
                    #
                    # (B066) The root is `--state-dir` when the consumer
                    # named one, and otherwise the unchanged default under
                    # the project root -- so an existing consumer's records
                    # are found exactly where they already are.
                    state_root=(
                        (
                            state_dir
                            if state_dir is not None
                            else mutation.default_state_root(project_root)
                        )
                        if (
                            resume
                            or shard_index is not None
                            or candidate_selection is not None
                            or (
                                flex is not None
                                and (flex.reads_other_stores or flex.selection_active)
                            )
                        )
                        else None
                    ),
                    state_root_fd=state_root_fd,
                    state_root_guard=state_root_guard,
                    expected_plan_sha256=expected_plan_sha256,
                    candidate_selection=candidate_selection,
                    expected_selection_sha256=expected_selection_sha256,
                    campaign_deadline_sha256=campaign_deadline_sha256,
                    resume=resume,
                    shard_index=shard_index,
                    shard_count=shard_count,
                    rejudge_ids=rejudge_ids,
                    rejudge_outcomes=rejudge_outcomes,
                    flex=flex,
                    reuse_witnesses=reuse_witnesses,
                    cold_witness=cold_witness,
                    declared_plan=plan if cold_witness else None,
                    r2_facts=r2_facts if cold_witness else None,
                    coverage_facts=coverage_facts if cold_witness else None,
                    r2_baseline_s=(
                        r2_command_payload.r2_baseline.wall_s
                        if cold_witness and r2_command_payload is not None
                        else None
                    ),
                    manifest_node_ids=r2_manifest_node_ids,
                )
            except (
                mutation.InvalidRejudgeIdError,
                mutation.InvalidCandidateSelectionError,
                mutation.CampaignPlanMismatchError,
                mutation.R2CommandProofError,
                mutation.R2ManifestWriteError,
                mutation.R2BaselineTimeoutError,
            ):
                # (B094/A-458) The current candidate set exists only here,
                # after the baseline (and any R1 result) has been measured.
                # Let the existing outer whole-lane refusal render each of
                # these at every declared level, which discards the earlier
                # measurements. For the INPUT errors here (``BAD_LANE_CONFIG``)
                # that is a choice about scope, not verifier policy: `verify`
                # does accept a truthful R2-only ``BAD_LANE_CONFIG`` beside a
                # passing baseline where the producer refuses inside its PASS
                # arm. (B649) It now also accepts an R2-only baseline
                # ``LANE_TIMEOUT`` there; this arm still refuses that shape as
                # a WHOLE-lane refusal, which renders the same pair on every
                # declared level. It does not accept an R2-only manifest
                # write failure beside a passing baseline.
                raise
            except AssayError as exc:
                # (B053/A-409) Announced once, here. The SAME error also
                # refuses R3 below (`r2_orchestration_fault`), and a second
                # announcement there would report one fault twice.
                r2_fault_detail = announce_refusal(exc, diagnostics=diagnostics)
                r2_orchestration_fault = exc
                r2_fault_claim = Claim(
                    rigor="R2",
                    source="computed",
                    status=exc.outcome,
                    verified_by_assay=True,
                    reason_code=exc.reason_code,
                    detail=r2_fault_detail.text if r2_fault_detail else None,
                    detail_dropped_bytes=(
                        r2_fault_detail.dropped_bytes if r2_fault_detail else None
                    ),
                )
                claims += (
                    _with_selection_warning(r2_fault_claim, r2_selection_warning),
                )
            else:
                r2_claim = _with_selection_warning(
                    mutation.build_mutation_claim(result, mutation_result),
                    r2_selection_warning,
                )
                claims += (r2_claim,)
                _LANE_PHASE.set("artifact collection")
                # R2 is attempted on this path even when the adapter reports
                # UNSUPPORTED and the claim therefore has no mutation payload.
                # Verdict verification still needs the policy that governed
                # that attempt; only a payload can carry a baseline-derived
                # per-candidate budget.
                judgment_r2 = _build_judgment_r2(
                    lane,
                    shard_index=shard_index,
                    shard_count=shard_count,
                    budget_per_candidate_derived_s=(
                        r2_claim.mutation.budget_per_candidate_derived_s
                        if r2_claim.mutation is not None
                        else None
                    ),
                    liveness_active=liveness_injected,
                    liveness_reason=liveness_reason,
                    liveness_plugin=liveness_plugin_path,
                    liveness_cpu_window_s=liveness_cpu_window_s,
                    liveness_idle_floor_s=liveness_idle_floor_s,
                    cold_witness_kills=cold_witness,
                    r2_command=(
                        r2_command_payload
                        if r2_claim.mutation is not None
                        else None
                    ),
                    r2_telemetry=(
                        r2_claim.mutation.r2_telemetry
                        if r2_claim.mutation is not None
                        else None
                    ),
                )
        ended = iso_utc(clock())

    judgment_r3: JudgmentR3 | None = None
    if (
        r3_declared
        and r2_orchestration_fault is not None
        and r2_orchestration_fault.reason_code
        is not ReasonCode.CGROUP_OBSERVATION_UNAVAILABLE
    ):
        # No canary unit is started at all: the lane already stopped.
        #
        # (B053/A-439) ONE error, TWO claims, and A-428 puts `detail` on the
        # claim rather than the verdict for exactly this shape: both the R2
        # claim above and this R3 claim carry the same sentence, because the
        # same fault refused both tiers. The ANNOUNCEMENT still happens once,
        # at the R2 site (a second line would report one fault twice) -- so
        # this copy is taken from `refusal_detail(str(exc))` directly, the
        # same expression the announcement evaluated on this same error.
        r3_fault_detail = refusal_detail(str(r2_orchestration_fault))
        claims += (
            Claim(
                rigor="R3",
                source="computed",
                status=r2_orchestration_fault.outcome,
                verified_by_assay=True,
                reason_code=r2_orchestration_fault.reason_code,
                detail=r3_fault_detail.text if r3_fault_detail else None,
                detail_dropped_bytes=(
                    r3_fault_detail.dropped_bytes if r3_fault_detail else None
                ),
            ),
        )
        ended = iso_utc(clock())
    elif r3_declared:
        # Deferred: `assay.canary` imports several names from THIS module at
        # its own module level, so a module-level import here would close a
        # genuine cycle -- the identical reasoning `assay.mutation`'s own
        # module docstring already gives for `execute_plan`.
        from .canary import build_canary_claim, run_isolated_canaries

        canary_cfg = lane.judge.canary
        # B007/A-432: the ONE ordered list either declared spelling denotes,
        # resolved here and never re-derived downstream. A lane that declared
        # the singular `target` yields a one-element list and an ABSENT
        # aggregation, so its rendered judgment is byte-unchanged.
        canary_targets = canary_cfg.declared_targets
        canary_aggregation = canary_cfg.aggregation
        r3_judgment = JudgmentR3(
            mechanism=canary_cfg.mechanism,
            targets=canary_targets,
            aggregation=canary_aggregation,
        )
        if result.outcome is not Outcome.PASS:
            canary_result = _broken_control_canary(
                mechanism=canary_cfg.mechanism,
                targets=canary_targets,
                control_outcome=result.outcome,
                description=(
                    "the lane's baseline command did not PASS -- a canary "
                    "control cannot be a known-good half of a failing lane"
                ),
            )
            claims += (
                build_canary_claim(
                    canary_result, aggregation=canary_aggregation
                ),
            )
            judgment_r3 = r3_judgment
        elif canary_cfg.mechanism == "uncovered-line" and next(
            claim for claim in claims if claim.rigor == "R1"
        ).status is not Outcome.PASS:
            r1_status = next(claim for claim in claims if claim.rigor == "R1").status
            canary_result = _broken_control_canary(
                mechanism=canary_cfg.mechanism,
                targets=canary_targets,
                control_outcome=r1_status,
                description=(
                    "the lane's baseline R1 coverage measurement did not "
                    "PASS -- an uncovered-line canary control has no "
                    "known-good coverage baseline"
                ),
            )
            claims += (
                build_canary_claim(
                    canary_result, aggregation=canary_aggregation
                ),
            )
            judgment_r3 = r3_judgment
        else:
            terminal: AssayError | None = None
            _LANE_PHASE.set("lane command")
            try:
                canary_result, terminal = run_isolated_canaries(
                    lane,
                    prepared=prepared,
                    plan=plan,
                    deadline=deadline,
                    project_root=project_root,
                    resolved_base=resolved_base,
                    mechanism=canary_cfg.mechanism,
                    targets=canary_targets,
                    aggregation=canary_aggregation,
                    adapter=adapter,
                    process_runner=lane_process_runner,
                    clock=clock,
                    progress_stream=progress_stream,
                )
            except AssayError as exc:
                detail = announce_refusal(exc, diagnostics=diagnostics)
                claims += (
                    Claim(
                        rigor="R3",
                        source="computed",
                        status=exc.outcome,
                        verified_by_assay=True,
                        reason_code=exc.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    ),
                )
            else:
                if terminal is None:
                    claims += (
                        build_canary_claim(
                            canary_result, aggregation=canary_aggregation
                        ),
                    )
                else:
                    # A-432: budget exhaustion stays its OWN terminal --
                    # `BUDGET_EXCEEDED`/`LANE_TIMEOUT`, never folded into the
                    # aggregation -- and the untried targets stay visible in
                    # the payload it carries. `Claim`'s own R3 rule already
                    # permits a payload here (only a judged status REQUIRES
                    # one), and `verify.py` re-derives the aggregation for
                    # JUDGED statuses only, for exactly this reason.
                    detail = announce_refusal(terminal, diagnostics=diagnostics)
                    claims += (
                        Claim(
                            rigor="R3",
                            source="computed",
                            status=terminal.outcome,
                            verified_by_assay=True,
                            reason_code=terminal.reason_code,
                            detail=detail.text if detail else None,
                            detail_dropped_bytes=(
                                detail.dropped_bytes if detail else None
                            ),
                            canary=canary_result,
                        ),
                    )
                judgment_r3 = r3_judgment
        ended = iso_utc(clock())

    judgment: Judgment | None = None
    if judgment_r1 is not None or judgment_r2 is not None or judgment_r3 is not None:
        # B033/A-325: "a tier ABOVE R0 ran" is not the same question as "a
        # tier that READS a base ran", and whole-target scope is exactly
        # where the two diverge. A whole-target R1 never resolves a base
        # (`on_base_resolved` is never called on that path), and a
        # whole-target R2 skips both `check_resolved_base_is_head` and the
        # `git diff` -- so on a whole-target lane NEITHER tier compares against a
        # comparison commit, and recording one would be the invented fact
        # `_build_judgment_resolved`'s own docstring forbids.
        whole_target_scope = lane.judge.mode == "whole_target"
        r1_reads_base = judgment_r1 is not None and not whole_target_scope
        r2_reads_base = judgment_r2 is not None and not (
            whole_target_scope and lane.judge.targets is not None
        )
        judgment = Judgment(
            resolved=_build_judgment_resolved(
                lane,
                resolved_base=resolved_base,
                base_resolution=base_resolution,
                compares_a_base=r1_reads_base or r2_reads_base,
            ),
            r1=judgment_r1,
            r2=judgment_r2,
            r3=judgment_r3,
        )

    _LANE_PHASE.set("cleanup")
    return _PreparedOutcome(
        result=result,
        command_plan=plan,
        claims=claims,
        judgment=judgment,
        ended=ended,
        helpers=tuple(helpers_seen),
    )


def _broken_control_canary(
    *,
    mechanism: str,
    targets: tuple[str, ...],
    control_outcome: Outcome,
    description: str,
) -> CanaryResult:
    """(P19, generalised by B007/A-432) the R3 payload for a lane whose own
    baseline is not a known-good control.

    No probe is materialised at all here: the lane already told us the
    control half fails, which :func:`assay.canary.judge_attempt` renders
    ``INCONCLUSIVE``/``CANARY_INCONCLUSIVE`` -- and an ``INCONCLUSIVE``
    attempt is TERMINAL in both aggregation modes (A-432). So the FIRST
    declared target carries the baseline's own outcome and every later one
    is recorded ``not_attempted``/``earlier_target_terminal``, which is both
    the true bookkeeping and exactly what ``verify.py`` re-derives. Recording
    the broken control against every target instead would assert N control
    runs that never happened; truncating ``judgment.r3.targets`` to the
    first would hide what the lane declared.
    """
    skipped = (
        f"attempt 0 ({targets[0]}) was INCONCLUSIVE -- the lane's own "
        f"baseline is not a known-good control, which ends the claim in "
        f"both aggregation modes"
    )
    attempts: tuple[CanaryAttempt, ...] = (
        CanaryAttempt(
            target=targets[0],
            description=description,
            control_outcome=control_outcome,
        ),
    ) + tuple(
        CanaryAttempt(
            target=target,
            description=skipped,
            disposition="not_attempted",
            not_attempted_reason="earlier_target_terminal",
        )
        for target in targets[1:]
    )
    return CanaryResult(mechanism=mechanism, attempts=attempts)


def _build_judgment_resolved(
    lane: Lane,
    *,
    resolved_base: str | None,
    base_resolution: str | None = None,
    compares_a_base: bool,
) -> JudgmentResolved:
    """(P33/V5-1) the lane facts every computed tier above R0 consumes.

    Both provenance rules A-223(f) fixes are visible here:

    * ``source_roots`` comes from ``lane.judge``, the DECLARED
      project-relative spelling (A-049) -- never from the relocated lane
      ``_relocate_source_roots`` builds for a snapshot run, whose roots are
      absolute scratch paths (A-149). A consumer reading ``/tmp/...`` learns
      nothing about the project, and two prior packages got a copy-based
      orchestration wrong about paths in a way no fixture could see.
    * ``base`` is the PRE-SNAPSHOT resolution against the consumer's own
      repository, and it is present exactly when a tier that reads one is
      (A-223a/A-227). An ``R0,R3`` lane genuinely has no comparison commit:
      ``JUDGE_FIELDS_BY_RIGOR`` gives R3 none, so recording one would be an
      invented fact rather than a missing one. The same is true of a
      ``mode = "whole_target"`` lane at EVERY rigor (B033/A-325): whole-target
      scope replaces the diff outright, so neither R1 nor R2 reads a base
      there and ``judge.base`` is refused as inert config at load.
    """
    return JudgmentResolved(
        language=lane.judge.language,
        source_roots=lane.judge.source_roots,
        base=resolved_base if compares_a_base else None,
        base_resolution=base_resolution if compares_a_base else None,
    )


#: (B245 U5a review) Upper bound on one committed ``Cargo.toml`` read to find
#: the workspace root. A real manifest is a few KiB; the bound keeps a
#: pathological committed blob out of the TOML parser.
_MAX_CARGO_MANIFEST_BYTES: Final = 1024 * 1024


def _cargo_workspace_root(
    run_cwd: Path,
    repo_top: Path,
    repository: "isolation.SnapshotRepository",
    *,
    timeout: float,
) -> Path:
    """(B245 U5a, design 8 item 2) The cargo workspace root of a lane that ran
    in *run_cwd*: the first directory from *run_cwd* up to *repo_top* whose
    ``Cargo.toml`` holds a ``[workspace]`` table, else *run_cwd* itself when it
    is a lone package. It is the anchor of the tool's own ``file`` values, so
    it is what the parser's ``ParseContext.run_cwd`` must be, not the lane cwd.

    Every manifest is read from the COMMITTED blob through *repository*, the
    same API the parser binds mutants with, and never from the materialised
    snapshot: the lane's own command could have edited a file there, and the
    anchor must not move with it. Only a ``[workspace]`` TABLE names a
    workspace (a bare ``workspace = true`` key does not).

    ``BAD_LANE_CONFIG`` when no manifest names a workspace and *run_cwd* has no
    package manifest of its own, when a manifest is not a regular tracked file
    (a symlink), is larger than :data:`_MAX_CARGO_MANIFEST_BYTES` or cannot be
    parsed. :func:`_run_prepared_lane` calls this BEFORE the lane's command
    runs, so an unusable manifest is a whole-lane input refusal rather than an
    R2-only claim beside a measured baseline: this is a lane-configuration
    error, and the whole-lane spelling deliberately discards the earlier
    measurements. (`verify` does accept a truthful R2-only
    ``BAD_LANE_CONFIG`` beside a passing R0 -- B525's ``strict_test_selection``
    refusal renders one -- so the choice here is about scope, not verifier
    policy.)"""
    start = PurePosixPath(run_cwd.relative_to(repo_top).as_posix())
    own_package = False
    for directory in (start, *start.parents):
        manifest = directory / "Cargo.toml"
        if not repository.paths_under(manifest):
            continue
        own_package = own_package or directory == start
        if not repository.has_regular_file(manifest):
            raise LaneConfigError(
                f"the committed cargo manifest {manifest} is not a regular "
                f"tracked file (a symlink?); the workspace root cannot be read "
                f"from it"
            )
        blob = repository.read_regular_file(manifest, timeout=timeout)
        if len(blob) > _MAX_CARGO_MANIFEST_BYTES:
            raise LaneConfigError(
                f"the committed cargo manifest {manifest} is {len(blob)} "
                f"bytes, over the {_MAX_CARGO_MANIFEST_BYTES}-byte bound for "
                f"finding the workspace root"
            )
        try:
            parsed = tomllib.loads(blob.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise LaneConfigError(
                f"cannot parse the committed cargo manifest {manifest} to "
                f"find the workspace root: {exc}"
            ) from exc
        if isinstance(parsed.get("workspace"), dict):
            return repo_top / directory
    if own_package:
        return run_cwd
    raise LaneConfigError(
        f"no cargo workspace root (a committed Cargo.toml with [workspace], or "
        f"the lane cwd's own package Cargo.toml) was found from {start} up to "
        f"the repository top; cargo-mutants' file paths cannot be anchored"
    )


def _ingest_r2_report(
    raw: "bytes | safeio.DirectoryArtifact",
    *,
    lane: Lane,
    relocated_lane: Lane,
    plan: CommandPlan,
    snapshot: "isolation.Snapshot",
    prepared: "isolation.SnapshotRepository",
    deadline: LaneDeadline,
    added: diff.AddedLines | None,
    project_prefix: PurePosixPath,
    workspace_root: Path | None = None,
) -> "mutation.IngestedMutationResult":
    """(B046) Decode, parse and INGEST the report the lane's own command
    wrote, entirely against *snapshot*.

    Three layers, three refusals, deliberately not collapsed: undecodable
    bytes are ``ERROR``/``UNREADABLE_ARTIFACT`` here; a document that does not
    match its declared format's signature is ``ERROR``/``FORMAT_MISMATCH``
    from the registry (A-007); a well-formed document assay cannot judge is
    ``ERROR``/``UNREADABLE_ARTIFACT`` from the parser or the ingester, always
    naming the member at fault. This is
    :func:`assay.coverage.parse_coverage_artifact`'s own three-way split one
    rigor tier up, and it is the same split for the same reason.

    *prepared* is the SnapshotRepository this very block materialised
    *baseline_snapshot* from, threaded in for B052/DA-D5's content tier:
    :func:`assay.mutation.ingest_mutation_report` reads each measured file's
    committed blob back through
    :meth:`~assay.isolation.SnapshotRepository.read_regular_file` and compares
    it with the report's embedded ``source``. It is the repository and not the
    snapshot's on-disk tree deliberately, and for the reason the handoff
    already gave :func:`_read_prepared_source_text`: the committed OBJECT is
    what the verdict is about, and a file read off the materialised checkout
    could have been rewritten by the lane's own command between then and now
    -- which is one of the three causes this check exists to name.
    """
    # Decode FIRST, before anything about the lane or snapshot is consulted:
    # undecodable bytes are a refusal that needs neither (a directory read
    # has no decode; its bytes are the parser's own).
    text: str | None = None
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AssayError(
                f"mutation report is not valid UTF-8: {exc}",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.UNREADABLE_ARTIFACT,
            ) from exc
    assert lane.judge is not None and lane.judge.mutation is not None
    assert lane.judge.mutation.format is not None
    spec = mutation_parsers.MUTATION_FORMAT_REGISTRY[lane.judge.mutation.format]
    directory_kind = spec.artifact_kind == "directory"
    # (B043/A-367) The directory the command actually ran in -- the one join,
    # `resolve_run_cwd`, over the very `CommandPlan` that ran. For a directory
    # kind the anchor of the tool's own `file` values is the cargo workspace
    # root instead (design 8 item 2), above or equal to that directory.
    run_cwd = resolve_run_cwd(snapshot.project_root, plan)
    if directory_kind:
        # Resolved by `_run_prepared_lane` BEFORE the command ran (a refusal
        # found here would come after R0 passed and could not verify).
        assert workspace_root is not None
        run_cwd = workspace_root
        # (B245 U5a) No UTF-8 decode: the artifact is a directory read. The
        # parser anchors on the cargo WORKSPACE root, not the lane cwd
        # (design 8 item 2), and binds each mutant's content to the committed
        # blobs itself (the per-mutant-diff tier below).
        assert isinstance(raw, safeio.DirectoryArtifact)
        report = mutation_parsers.load_mutation_directory(
            raw,
            declared_format=lane.judge.mutation.format,
            context=mutation_parsers.ParseContext(
                run_cwd=run_cwd,
                repo_top=snapshot.root,
                repository=prepared,
                read_timeout=deadline.remaining(),
            ),
        )
    else:
        assert text is not None
        report = mutation_parsers.load_mutation_report(
            text, declared_format=lane.judge.mutation.format
        )
    assert relocated_lane.judge is not None
    # `judge.targets` is PROJECT-relative (A-145) and every wire path is
    # repo-top-relative, so the declared targets are re-spelled here rather
    # than compared across two grammars.
    declared_targets = (
        tuple(
            sorted(
                (project_prefix / target).as_posix()
                for target in (lane.judge.targets or ())
            )
        )
        if lane.judge.mode == "whole_target"
        else None
    )
    return mutation.ingest_mutation_report(
        report,
        run_cwd=run_cwd,
        repo_top=snapshot.root,
        source_root_paths=relocated_lane.judge.source_root_paths,
        source_root_files=_source_root_file_keys(
            relocated_lane.judge.source_roots,
            repo_top=snapshot.root,
            project_root=snapshot.project_root,
        ),
        mode=lane.judge.mode or "changed_lines",
        added=added,
        targets=declared_targets,
        repository=prepared,
        read_timeout=deadline.remaining(),
        spec=spec,
        content_tier="per-mutant-diff" if directory_kind else None,
    )


def _build_ingested_judgment_r2(
    lane: Lane,
    ingested: "mutation.IngestedMutationResult",
    *,
    changed_diff: ChangedDiffHandoff | None = None,
) -> JudgmentR2:
    """(B046) The ``judgment.r2`` of an INGESTED lane.

    Every field assay's own policy would have filled is ABSENT, and that is
    the whole point (A-360): assay chose no operators, no concurrency and no
    ceiling for a run it did not orchestrate, so an honestly empty policy
    field is left empty rather than backfilled from the report. What IS
    recorded is what assay genuinely knows -- who produced the evidence, and
    the four facts assay derived FROM it.

    ``kill_attribution`` is ``"unattributed"`` and cannot be anything else
    here: a killed mutant in an ingested report proves that the foreign tool's
    own test command failed, not that it failed for the reason the mutant
    created, and assay declared no kill-signal mechanism for a run it did not
    perform. That is the honest, visible weakness the field exists to state
    (A-220/V5-4).
    """
    assert lane.judge is not None and lane.judge.mutation is not None
    return JudgmentR2(
        producer="ingested",
        producer_tool=ingested.producer_tool,
        survived_uncovered=ingested.survived_uncovered,
        discarded=ingested.discarded,
        lines_without_candidates=ingested.lines_without_candidates,
        report_absent=ingested.report_absent,
        # B050/A-427 (schema v10): the floor the ingested judgment applied,
        # read from the lane rather than assumed to be 100.0 -- which is the
        # whole point of the field. It is REQUIRED under `ingested` and
        # FORBIDDEN under `native`, because a native R2 has no floor at all.
        fail_under=lane.judge.mutation.fail_under,
        kill_attribution="unattributed",
        mode=lane.judge.mode or "changed_lines",
        targets=(
            tuple(sorted(lane.judge.targets))
            if lane.judge.mode == "whole_target"
            and lane.judge.targets is not None
            else None
        ),
        changed_diff=(
            ChangedDiff(
                base_rev=changed_diff.base_rev,
                head_rev=changed_diff.head_rev,
                relative_to=changed_diff.relative_to,
                sha256=changed_diff.sha256,
                bytes=changed_diff.size,
            )
            if changed_diff is not None
            else None
        ),
    )


def _build_judgment_r2(
    lane: Lane,
    *,
    shard_index: int | None = None,
    shard_count: int | None = None,
    #: (B091/D-23) The bound `run_mutation` actually derived from this run's
    #: own measured baseline, or `None` when the lane declared an explicit
    #: duration or the `"none"` opt-out. See `JudgmentR2.
    #: budget_per_candidate_derived_s`'s own docstring.
    budget_per_candidate_derived_s: float | None = None,
    #: (B091/RW-36) The same liveness fact the `plan` progress event carries.
    #: The runner supplies a nonempty reason even when inactive, and this
    #: required argument prevents a direct producer call from emitting an
    #: uninformative `{active: false, reason: null, plugin: null}` record.
    liveness_active: bool = False,
    liveness_reason: str,
    liveness_plugin: str | None = None,
    liveness_cpu_window_s: float | None = None,
    liveness_idle_floor_s: float | None = None,
    cold_witness_kills: bool = False,
    r2_command: R2Command | None = None,
    #: (B203/B206/B207) `Mutation.r2_telemetry`: the run's profile counters,
    #: per-worker-count candidate totals and schedule summary, or `None` when
    #: no candidate was executed or resumed.
    r2_telemetry: Mapping[str, Any] | None = None,
) -> JudgmentR2:
    """(P33/V5-4) the R2 policy, with ``kill_attribution`` DERIVED.

    A-223(b): the single declared source is
    ``judge.mutation.kill_signal_artifact`` -- present means ``declared``,
    absent means ``unattributed``. Never a second declared field, for A-036's
    reason: deriving it removes the whole class of artifact in which the two
    disagree.

    In THIS build the derivation has exactly one reachable answer, and that
    is deliberate rather than a shortcut (A-230d). ``config`` (P34/W4) now
    accepts ``kill_signal_artifact`` on a ``sql`` lane, but
    ``cli._built_in_registry`` does not register the SQL adapter until P34's
    own W6, so no build this package ships can resolve a ``sql`` lane past
    ``registry.get_adapter`` at all -- every real lane THIS build can run is
    still Python or Go, both of which ``config`` still refuses the field for,
    so every one of them still derives ``unattributed``. P33 therefore
    SPECIFIES the rule and enforces it for documents; it does not claim to
    witness it, and no construction seam exists here whose only purpose
    would be to make that claim testable.
    """
    mutation_config = lane.judge.mutation
    kill_signal_artifact = getattr(mutation_config, "kill_signal_artifact", None)
    # B035/A-329: the EFFECTIVE lane scope, resolved here the way
    # `_run_prepared_lane` already resolves it for `judgment.r1` -- the lane
    # file's `judge.mode` is optional and `None` means `"changed_lines"`, so
    # the artifact records what judged rather than what a human typed.
    effective_mode = lane.judge.mode if lane.judge.mode is not None else "changed_lines"
    configured_jobs = mutation_config.jobs if mutation_config.jobs is not None else 1
    telemetry = r2_telemetry or {}
    worker_counts: dict[str, int] = dict(telemetry.get("worker_counts") or {})
    # (B203) The campaign maximum over resumed and executed records; the
    # lane's own selection only while nothing ran or was resumed.
    campaign_jobs = max((int(key) for key in worker_counts), default=configured_jobs)
    profile_counters = telemetry.get("profile") or {}
    return JudgmentR2(
        # B046 (schema v9): stated explicitly rather than left to the
        # dataclass default. This function builds the policy for a run
        # ASSAY'S OWN engine performed, and that is exactly what `"native"`
        # asserts; a reader of this call should not have to open `JudgmentR2`
        # to learn which side of the fork it is on, and a future ingested
        # builder is then a sibling function that says the other word.
        producer="native",
        # run_lane normalizes the one-worker default before reaching this
        # builder; otherwise this is the effective runtime selection.
        jobs=campaign_jobs,
        attribution="serial" if campaign_jobs == 1 else "overlap-conservative",
        worker_counts=dict(sorted(worker_counts.items(), key=lambda item: int(item[0]))),
        profile=observer_windows.summarize(
            profile_counters.get("status_counts") or {},
            profile_counters.get("reason_counts") or {},
            profile_counters.get("modes") or (),
        ),
        schedule=(
            telemetry.get("schedule")
            or _schedule.canonical_verdict_summary(
                jobs=campaign_jobs, memory_budget_bytes=None
            )
        ),
        max_mutants=mutation_config.max_mutants,
        operators=mutation_config.operators,
        kill_attribution=(
            "declared" if kill_signal_artifact is not None else "unattributed"
        ),
        kill_signal_artifact=kill_signal_artifact,
        equivalence_artifact=getattr(mutation_config, "equivalence_artifact", None),
        mode=effective_mode,
        # `judge.targets` is `None` unless the lane is whole-target (config
        # refuses it otherwise), so this is the declared set exactly where
        # `JudgmentR2` requires it and `None` exactly where it forbids it --
        # the same expression `judgment.r1` is built from.
        targets=(
            tuple(sorted(lane.judge.targets))
            if lane.judge.targets is not None
            else None
        ),
        shard_index=shard_index,
        shard_count=shard_count,
        budget_per_candidate_derived_s=budget_per_candidate_derived_s,
        cold_witness_kills=cold_witness_kills,
        r2_command=r2_command,
        liveness={
            "active": liveness_active,
            "reason": liveness_reason,
            "plugin": liveness_plugin,
            "cpu_window_s": liveness_cpu_window_s if liveness_active else None,
            "idle_floor_s": liveness_idle_floor_s if liveness_active else None,
        },
    )


def _replace_highest_higher_rigor_claim_with_git_failed(
    lane: Lane,
    outcome: _PreparedOutcome,
    *,
    status: Outcome = Outcome.ERROR,
    reason_code: ReasonCode = ReasonCode.GIT_FAILED,
    detail: RefusalDetail | None = None,
) -> _PreparedOutcome:
    """A-193/A-194's "outer scratch cleanup alone fails" rule: replace the
    HIGHEST declared higher-rigor claim (R3 if declared, else R2, else R1)
    with the payload-free ``ERROR``/``GIT_FAILED`` pair and remove its
    matching judgment tier; every lower completed claim (including R0)
    remains exactly as it was.

    **(B047 item 5) The helper record is voided with the claim, explicitly.**
    ``helpers[].role`` is bound to a judged payload by
    :meth:`~assay.verdict.Verdict._check_helpers`: a
    ``statement-positions`` entry requires an R1 claim carrying coverage,
    and this function is one of the two places that can take that payload
    away after the helper really ran (the other is
    :func:`_run_prepared_lane`'s R1 claim site, where a judge that refused
    after the oracle ran renders a payload-free claim -- A-407, which
    applies this same rule there rather than generalising either site).
    Dropping the entry here is the same move the
    judgment tier already gets one line down, for the same reason -- the
    alternative, keeping it, produces a verdict that records a helper
    alongside no claim it could have produced, which the schema refuses with
    a ``ValueError`` no caller catches. It is deliberately NOT filtered
    inside :func:`assemble_verdict`: a silent filter there would also
    swallow a genuine wiring defect, whereas this drop is a decision about
    one known state, taken where that state is created.

    Which roles survive is asked of
    :func:`~assay.verdict.supported_helper_roles`, the SAME function
    ``_check_helpers`` validates with, rather than re-derived from a second
    copy of the table here -- a copy would let the two disagree, and the
    disagreement's shape is a verdict this function built and the schema
    then refuses with an uncaught ``ValueError``.

    **(B028/DA-D10) The pair is a parameter, defaulting to the A-193/A-194
    one.** ``ERROR``/``GIT_FAILED`` describes a Git operation that failed;
    when the cleanup failed because the LANE-WIDE DEADLINE expired
    (:meth:`LaneDeadline.remaining` raises ``BUDGET_EXCEEDED``/
    ``LANE_TIMEOUT`` from any of ~16 timing checks, several of which run
    inside snapshot teardown) that is a false cause, and it hides the one
    fact the operator needs to act on: the lane ran out of time. DA-D10's
    words are "cleanup ... is attempted and its failure is recorded via the
    existing cleanup-failure path (never masks the timeout)" — so the path
    is this one, unchanged in shape, carrying the refusing error's own pair.
    Every caller that is not the timeout keeps the default.

    *detail* (B053/A-428, A-439): payload-free is not the same as
    sentence-free. Each of the three callers announced a refusal
    -- ``AssayError``, ``OSError``, ``RuntimeError`` -- and each now hands
    :func:`announce_refusal`'s own return here, so the claim that REPLACED a
    real one says which cleanup failed and how, instead of leaving the
    operator with ``ERROR``/``GIT_FAILED`` and a guess. That was B053's
    original complaint, one rung further in.
    """
    target = next(level for level in ("R3", "R2", "R1") if level in lane.rigor)
    new_claims = tuple(
        Claim(
            rigor=target,
            source="computed",
            status=status,
            verified_by_assay=True,
            reason_code=reason_code,
            detail=detail.text if detail else None,
            detail_dropped_bytes=detail.dropped_bytes if detail else None,
        )
        if claim.rigor == target
        else claim
        for claim in outcome.claims
    )
    new_judgment = outcome.judgment
    if new_judgment is not None:
        remaining = {
            "r1": new_judgment.r1,
            "r2": new_judgment.r2,
            "r3": new_judgment.r3,
        }
        remaining[target.lower()] = None
        new_judgment = None if not any(remaining.values()) else replace(new_judgment, **remaining)
    supported = supported_helper_roles(new_claims)
    return _PreparedOutcome(
        result=outcome.result,
        command_plan=outcome.command_plan,
        claims=new_claims,
        judgment=new_judgment,
        ended=outcome.ended,
        helpers=tuple(
            helper for helper in outcome.helpers if helper.role in supported
        ),
    )


def _run_higher_rigor_lane(
    lane: Lane,
    *,
    commit: str,
    repo: Path,
    project_root: Path,
    adapter: LanguageAdapter | None,
    assay_version: str,
    judge_provenance: JudgeProvenance | None = None,
    argv_append: Sequence[str],
    passthrough_source: Mapping[str, str] | None,
    process_runner: ProcessRunner,
    clock: Clock,
    deadline: LaneDeadline,
    scratch_root_factory: ScratchRootFactory,
    r1_declared: bool,
    r2_declared: bool,
    r3_declared: bool,
    snapshot_policy: IsolationConfig,
    snapshot_limits: isolation.SnapshotLimits = isolation.DEFAULT_SNAPSHOT_LIMITS,
    resume: bool = False,
    shard_index: int | None = None,
    shard_count: int | None = None,
    candidate_selection: frozenset[str] | None = None,
    expected_selection_sha256: str | None = None,
    rejudge_ids: frozenset[str] = frozenset(),
    rejudge_outcomes: frozenset[str] = frozenset(),
    #: (B529-B531) flexible-campaign inputs; see `mutation.FlexOptions`.
    flex: "mutation.FlexOptions | None" = None,
    reuse_source: Any = None,
    evidence: tuple[Evidence, ...] = (),
    declared_evidence: tuple[EvidenceDeclaration, ...] = (),
    infrastructure_source: Path | None = None,
    infrastructure_environment: Mapping[str, str] | None = None,
    progress_stream: "mutation.ProgressStream | None" = None,
    progress_heartbeat_seconds: float | None = None,
    state_dir: Path | None = None,
    state_root_fd: int | None = None,
    state_root_guard: Callable[[], None] | None = None,
    allow_dirty: bool = False,
    dirty_ignore: tuple[str, ...] = (),
    expected_plan_sha256: str | None = None,
    campaign_deadline_sha256: str | None = None,
    cold_witness: bool = False,
    r2_manifest: Path | None = None,
    #: (B019/A-328) `run_lane`'s already-resolved comparison DECLARATION --
    #: the lane's `judge.base` or the gate request's `--request-base`,
    #: whichever the lane's `judge.base_source` named, with every
    #: disagreement between the two already refused. `None` when the lane
    #: reads no base. Passed rather than recomputed so exactly one call to
    #: `resolve_base_declaration` decides it for the whole run.
    base_declaration: str | None = None,
    diagnostics: "TextIO | None" = None,
) -> Verdict:
    """P23's committed-snapshot state machine (A-189): any lane declaring
    R1, R2, or R3 reaches here instead of the direct live-tree path in
    :func:`run_lane` below. One immutable :class:`CommandPlan` (with its
    exact, non-``None`` repo-relative ``project_prefix``) and the ONE
    CLI-started :class:`LaneDeadline` (P26/A-212, already begun before HEAD
    resolution by the caller) are shared across every unit;
    :mod:`assay.isolation` (P22) owns all Git-object isolation and refusal.

    *snapshot_policy* (B006a/A-269 WI-2) is :func:`run_lane`'s own
    ``_snapshot_policy_for_lane(lane)`` result -- always non-``None`` on this
    path, since the caller only reaches here once ``r1_declared or
    r2_declared or r3_declared``, which is exactly the pairing that helper
    never returns ``None`` for. Passed into the ONE :class:`~assay.isolation.
    SnapshotSpec` below BY IDENTITY, never re-derived from *lane* a second
    time here.
    """
    repo_top = git.repo_top(repo, remaining=deadline.remaining)
    project_prefix = _resolved_project_prefix(repo_top, project_root)
    try:
        plan = resolve_command_plan(
            lane,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=project_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
        )
    except AssayError as exc:
        # (B025) An unresolvable infrastructure declaration is refused here,
        # through the same `refuse_lane` every other post-HEAD-resolution
        # refusal in this module already uses (`missing_required`, the
        # bad-`--shard` refusal, adapter resolution) -- rather than
        # propagating uncaught to `main()`'s outer handler with no verdict
        # artifact at all. `refuse_lane`'s own second `resolve_command_plan`
        # call hits this identical failure and falls back to a degraded
        # plan (`env_effective_incomplete=True`, see its own docstring)
        # instead of raising again from inside the refusal path itself.
        infra_detail = announce_refusal(exc, diagnostics=diagnostics)
        return refuse_lane(
            lane,
            commit=commit,
            status=exc.outcome,
            reason_code=exc.reason_code,
            detail=infra_detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=project_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )
    rigor_levels = tuple(lane.rigor)
    worktree_integrity: WorktreeIntegrity | None = None

    def refuse_all(
        status: Outcome,
        reason_code: ReasonCode,
        *,
        detail: RefusalDetail | None = None,
    ) -> Verdict:
        return _refuse_lane_with_plan(
            lane,
            commit=commit,
            plan=plan,
            status=status,
            reason_code=reason_code,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
            detail=detail,
            worktree_integrity=worktree_integrity,
        )

    if cold_witness:
        refusal = cold_shape_refusal(
            plan.argv_declared,
            plan.env_effective,
            appended=plan.argv_appended,
        )
        if refusal is not None:
            error = AssayError(
                f"cold witness is not eligible: {refusal}",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            )
            return refuse_all(
                error.outcome,
                error.reason_code,
                detail=announce_refusal(error, diagnostics=diagnostics),
            )

    # (B053/DA-R3) Both guards compose their sentence HERE, where the fact is
    # known -- which files are uncommitted, which two revisions disagree --
    # and hand it to the ONE emitter. Before DA-R3 these two called
    # `refuse_all` with a bare `(status, reason_code)` literal, so the
    # operator got `NO_MEASUREMENT/DIRTY_TREE` and nothing else: the emitter's
    # contract is a MESSAGE, and a refusal site that has the fact and does
    # not compose it is the same defect B053 filed one layer down.
    try:
        worktree_integrity = _resolve_snapshot_worktree_integrity(
            repo=repo,
            repo_top=repo_top,
            project_root=project_root,
            dirty_ignore=dirty_ignore,
            allow_dirty=allow_dirty,
            remaining=deadline.remaining,
        )
    except AssayError as exc:
        dirty_detail = announce_refusal(
            exc,
            diagnostics=diagnostics,
        )
        return refuse_all(
            exc.outcome, exc.reason_code, detail=dirty_detail
        )
    observed_head = git.head_rev(repo, remaining=deadline.remaining)
    if observed_head != commit:
        head_changed_detail = announce_refusal(
            AssayError(
                f"HEAD moved between the resolution of the commit under "
                f"judgment and the start of this lane: the verdict would be "
                f"labelled {commit} but {repo} is now at {observed_head}. "
                f"Re-run against the current HEAD.",
                outcome=Outcome.NO_MEASUREMENT,
                reason_code=ReasonCode.HEAD_CHANGED,
            ),
            diagnostics=diagnostics,
        )
        return refuse_all(
            Outcome.NO_MEASUREMENT,
            ReasonCode.HEAD_CHANGED,
            detail=head_changed_detail,
        )

    outcome_holder: list[_PreparedOutcome] = []
    phase_token = _LANE_PHASE.set("seed/snapshot")
    try:
        # A P22 snapshot carries the resolved commit's full reachable OBJECT
        # closure, never a branch/tag REF -- a symbolic `judge.base` (the
        # common case) only the CONSUMER's own repository can resolve. The
        # resolved OID is carried into the snapshot-side checks below.
        # Resolved once, here, before any snapshot exists.
        # B019/A-328: ONE effective declaration, decided by
        # `resolve_base_declaration` in `run_lane` before the dispatch, then
        # resolved through exactly the same merge-base contract `judge.base`
        # always went through -- a request-supplied ref is not a second code
        # path, it is a second source for the same argument.
        resolved_base = _resolve_declared_base(
            repo,
            base_declaration,
            delegated=_lane_delegates_base(lane),
            remaining=deadline.remaining,
        )
        # (B008) Sibling to resolved_base, not derived from it -- a lane
        # declaring no base has nothing to classify, and this must reflect
        # HEAD's shape at the SAME pre-snapshot point resolved_base did.
        base_resolution = (
            git.base_resolution_mode(
                repo,
                delegated=_lane_delegates_base(lane),
                remaining=deadline.remaining,
            )
            if base_declaration is not None
            else None
        )
        with scratch_root_factory() as scratch_root:
            spec = isolation.SnapshotSpec(
                repo_top=repo_top,
                commit=commit,
                project_prefix=project_prefix,
                scratch_root=scratch_root,
                snapshot_policy=snapshot_policy,
                resolved_base=resolved_base,
                limits=snapshot_limits,
            )
            _LANE_PHASE.set("workspace")
            workspace_factory = workspace_api.factory_for_lane(lane)
            _LANE_PHASE.set("seed/snapshot")
            with isolation.prepare_snapshot(
                spec,
                timeout=deadline.remaining(),
                workspace=workspace_factory,
            ) as prepared:
                _LANE_PHASE.set("baseline setup")
                mutation_config = (
                    lane.judge.mutation
                    if lane.judge is not None
                    else None
                )
                if (
                    "R2" in lane.rigor
                    and mutation_config is not None
                    and not mutation_config.is_ingested
                    and mutation_config.jobs > 1
                    and not prepared.cheap_clone
                ):
                    raise LaneConfigError(
                        f"lane {lane.name!r}: native R2 --jobs greater than 1 "
                        "requires a cheap_clone snapshot workspace; configure "
                        "the supported btrfs CoW workspace or pass --jobs 1"
                    )
                # (B006a/A-269 WI-3, §3.4) After `prepare_snapshot` has
                # already commit-validated `snapshot_policy`'s declared
                # omissions, but strictly BEFORE the first
                # `prepared.materialize()` call inside `_run_prepared_lane`
                # below -- so B006(b)'s own coverage-artifact parent-chain
                # creation can never get a chance to run first.
                _refuse_coverage_artifact_omission_collision(
                    lane=lane,
                    snapshot_policy=snapshot_policy,
                    project_prefix=project_prefix,
                )
                with ExitStack() as temporary_directories:
                    raw_liveness_dir = temporary_directories.enter_context(
                        scratch_dirs.OwnedTemporaryDirectory("assay-liveness-")
                    )
                    raw_witness_dir = (
                        temporary_directories.enter_context(
                            scratch_dirs.OwnedTemporaryDirectory("assay-witness-")
                        )
                        if cold_witness
                        else None
                    )
                    prepared_outcome = _run_prepared_lane(
                        lane,
                        plan=plan,
                        deadline=deadline,
                        prepared=prepared,
                        project_root=project_root,
                        project_prefix=project_prefix,
                        adapter=adapter,
                        process_runner=process_runner,
                        clock=clock,
                        rigor_levels=rigor_levels,
                        r1_declared=r1_declared,
                        r2_declared=r2_declared,
                        r3_declared=r3_declared,
                        resolved_base=resolved_base,
                        base_resolution=base_resolution,
                        resume=resume,
                        shard_index=shard_index,
                        shard_count=shard_count,
                        candidate_selection=candidate_selection,
                        expected_selection_sha256=expected_selection_sha256,
                        rejudge_ids=rejudge_ids,
                        rejudge_outcomes=rejudge_outcomes,
                        flex=flex,
                        reuse_source=reuse_source,
                        progress_stream=progress_stream,
                        progress_heartbeat_seconds=progress_heartbeat_seconds,
                        state_dir=state_dir,
                        state_root_fd=state_root_fd,
                        state_root_guard=state_root_guard,
                        liveness_dir=Path(raw_liveness_dir),
                        scratch_root=scratch_root,
                        expected_plan_sha256=expected_plan_sha256,
                        campaign_deadline_sha256=campaign_deadline_sha256,
                        cold_witness=cold_witness,
                        r2_manifest=r2_manifest,
                        witness_dir=(
                            Path(raw_witness_dir)
                            if raw_witness_dir is not None
                            else None
                        ),
                        diagnostics=diagnostics,
                    )
                    plan = prepared_outcome.command_plan
                outcome_holder.append(
                    replace(
                        prepared_outcome,
                        worktree_integrity=worktree_integrity,
                    )
                )
                _LANE_PHASE.set("cleanup")
    except workspace_api.WorkspaceCleanupError as exc:
        # (B199) The CoW workspace failed to CLOSE after the measurement had
        # completed: every verdict input exists, so the cleanup problem is an
        # advisory, not a verdict-voiding ERROR. Without a completed
        # measurement there is nothing to keep and it refuses as any other
        # workspace failure does. A leaked-state RuntimeError (below) stays a
        # refusal.
        if not outcome_holder:
            return refuse_all(
                exc.outcome,
                exc.reason_code,
                detail=announce_refusal(exc, diagnostics=diagnostics),
            )
        if diagnostics is not None:
            print(f"assay: advisory: {exc}", file=diagnostics)
        outcome = outcome_holder[0]
    except AssayError as exc:
        # (B053/A-409) Announced on BOTH branches: the error refuses the
        # whole lane on one and replaces the highest higher-rigor claim with
        # GIT_FAILED on the other, and both are refusals whose message the
        # document does not carry.
        cleanup_detail = announce_refusal(exc, diagnostics=diagnostics)
        if outcome_holder:
            # (B028/DA-D10) The lane's own work COMPLETED and only the outer
            # cleanup then failed -- A-193/A-194's rule -- but if it failed
            # because the lane-wide deadline expired, `ERROR`/`GIT_FAILED`
            # names a Git failure that never happened and buries the
            # timeout. The refusing error's own pair is carried instead. This
            # is the ONE outer catch for this entry point, as DA-D10
            # requires: no second handler was added beside it.
            if exc.reason_code is ReasonCode.LANE_TIMEOUT:
                outcome = _replace_highest_higher_rigor_claim_with_git_failed(
                    lane,
                    outcome_holder[0],
                    status=exc.outcome,
                    reason_code=exc.reason_code,
                    detail=cleanup_detail,
                )
            else:
                outcome = _replace_highest_higher_rigor_claim_with_git_failed(
                    lane, outcome_holder[0], detail=cleanup_detail
                )
        else:
            return refuse_all(exc.outcome, exc.reason_code, detail=cleanup_detail)
    except OSError as exc:
        # (B053/DA-R8, SF-2) The third bare, silent refusal R-1 found: an
        # `OSError` with a perfectly good `str()` became
        # `ERROR`/`GIT_FAILED` with no sentence at all. It is not one of
        # DA-R3's five sites, so nothing before this covered it -- but the
        # rule is the same one: a refusal site that HAS the fact and does not
        # compose it leaves the operator with a two-word pair and a guess.
        # Most genuine Git failures reach the branch above as `AssayError`
        # and stay byte-identical there. One raw shape can still arrive here:
        # `_p22_spawn` deliberately re-raises a spawn `OSError` (for example,
        # an executable Git wrapper whose shebang interpreter is missing),
        # and `_p22_git` calls it directly. That spawn failure now gets the
        # richer B556 text; its `GIT_FAILED`, outcome and exit code are
        # unchanged. Every other raw `OSError` here is the non-git lane-block
        # failure B556 is about.
        os_detail = announce_refusal(
            _lane_oserror(exc, phase=_LANE_PHASE.get()),
            diagnostics=diagnostics,
        )
        if outcome_holder:
            outcome = _replace_highest_higher_rigor_claim_with_git_failed(
                lane, outcome_holder[0], detail=os_detail
            )
        else:
            return refuse_all(
                Outcome.ERROR, ReasonCode.GIT_FAILED, detail=os_detail
            )
    except RuntimeError as exc:
        # `prepare_snapshot`'s own programmer-error leak detection. Only a
        # cleanup-time occurrence (after a normal result already exists) is
        # this module's problem; anything else is a genuine bug and must
        # propagate rather than be laundered into a claim.
        #
        # (B053/DA-R15, SF-6) When it IS laundered into a claim, it owes the
        # same sentence the `OSError` branch four lines up owes (A-421): this
        # was the last terminal in this module that replaced a claim with
        # `ERROR`/`GIT_FAILED` and said nothing, so `CHANGES.md`'s "with no
        # exceptions" was one site short of true. The announcement belongs
        # ONLY on this side of the fork -- the `raise` below re-raises a
        # genuine bug to the caller with its traceback intact, and a refusal
        # line printed beside a propagating programmer error would describe a
        # verdict that was never written.
        if outcome_holder:
            leak_detail = announce_refusal(
                AssayError(
                    f"the lane's own work completed, but snapshot cleanup "
                    f"detected leaked state: {exc}",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.GIT_FAILED,
                ),
                diagnostics=diagnostics,
            )
            outcome = _replace_highest_higher_rigor_claim_with_git_failed(
                lane, outcome_holder[0], detail=leak_detail
            )
        else:
            raise
    else:
        outcome = outcome_holder[0]
    finally:
        _LANE_PHASE.reset(phase_token)

    return assemble_verdict(
        lane=lane,
        commit=commit,
        result=outcome.result,
        claims=outcome.claims,
        assay_version=assay_version,
        judge_provenance=judge_provenance,
        evidence=evidence,
        declared_evidence=declared_evidence,
        judgment=outcome.judgment,
        ended=outcome.ended,
        helpers=outcome.helpers,
        worktree_integrity=outcome.worktree_integrity,
    )


def _declared_budget_per_candidate_seconds(lane: Lane) -> float | None:
    """(B065) The lane's EXPLICITLY declared per-candidate bound in seconds,
    or ``None``.

    The progress ``run`` header carries it so a reader knows the bounds the
    run is operating under WITHOUT opening the lane file -- which is the
    whole point of a header on an artifact that travels on its own. Under
    ``budget = "unbounded"`` (B067) it is also the only bound there is.

    **(B091/D-23) ``None`` now covers two different declarations, and this
    function cannot tell them apart -- deliberately.** An omitted key or an
    explicit ``"auto"`` derives its number from the measured baseline
    (:func:`assay.mutation.auto_budget_per_candidate_seconds`), which has not
    run yet at the point this is called (the ``run`` header is emitted
    before HEAD's own command, let alone a baseline); the explicit
    ``"none"`` opt-out has no number at all. Both are honestly ``None``
    here, same as before B091 shipped -- the resolved auto number is
    reported later, once it exists, by the mutation sweep's own ``plan``
    progress event and by ``judgment.r2.budget_per_candidate_derived_s`` in
    the verdict, never guessed early by this function.
    """
    if lane.judge is None or lane.judge.mutation is None:
        return None
    declared = lane.judge.mutation.budget_per_candidate
    if declared is None or declared in (
        MUTATION_BUDGET_PER_CANDIDATE_AUTO,
        MUTATION_BUDGET_PER_CANDIDATE_NONE,
    ):
        return None
    return parse_duration(declared)


def run_lane(
    lane: Lane,
    *,
    commit: str,
    repo: Path,
    project_root: Path,
    adapter: LanguageAdapter | None,
    assay_version: str,
    judge_provenance: JudgeProvenance | None = None,
    argv_append: Sequence[str] = (),
    passthrough_source: Mapping[str, str] | None = None,
    process_runner: ProcessRunner = default_process_runner,
    clock: Clock = _utc_now,
    monotonic: MonotonicClock = time.monotonic,
    scratch_root_factory: ScratchRootFactory = default_scratch_root,
    evidence: tuple[Evidence, ...] = (),
    declared_evidence: tuple[EvidenceDeclaration, ...] = (),
    deadline: LaneDeadline | None = None,
    resume: bool = False,
    shard: str | None = None,
    candidate_selection: frozenset[str] | None = None,
    expected_selection_sha256: str | None = None,
    #: (B091/D-23, P7 A5) `--rejudge`/`--rejudge-outcome`, unparsed --
    #: comma-separated, exactly like *shard*'s own `"INDEX/COUNT"` string.
    #: Parsed and refused (clean `BAD_LANE_CONFIG`, never an uncaught
    #: exception) at the same point *shard* is, just below. `None` (the
    #: default) is "neither flag was given", not "rejudge nothing" spelled
    #: oddly -- an empty string after splitting is refused the same way a
    #: malformed `--shard` is, rather than silently becoming a no-op.
    rejudge: str | None = None,
    rejudge_outcome: str | None = None,
    #: (B529-B531) flexible-campaign inputs; see `mutation.FlexOptions`.
    flex: "mutation.FlexOptions | None" = None,
    infrastructure_source: Path | None = None,
    infrastructure_environment: Mapping[str, str] | None = None,
    progress_artifact: Path | None = None,
    #: (B064) An already-open, lane-wide progress stream. :mod:`assay.cli`
    #: opens it around BOTH this call and its own ``write_verdict``, because
    #: ``verdict_written`` -- the R0/R1 stream's terminal record -- happens
    #: after this function has returned and a writer opened in here could
    #: never emit it. A caller that passes only *progress_artifact* gets an
    #: equivalent stream opened here (see the re-entry at the top of the
    #: body), minus that one terminal record, which is a fact about who
    #: writes the verdict rather than about this stream.
    progress_stream: "mutation.ProgressStream | None" = None,
    progress_heartbeat_seconds: float | None = None,
    #: (B066) Where mutation resume records live. `None` keeps today's
    #: `<project_root>/.assay/mutation-state/`, byte-for-byte. A consumer
    #: whose worktree is ephemeral -- cmru's release transaction, a Mode-B
    #: instance -- points this at a durable directory so `--resume` stops
    #: being inert exactly where budget-capped retries happen most.
    state_dir: Path | None = None,
    state_root_fd: int | None = None,
    state_root_guard: Callable[[], None] | None = None,
    reuse_from: str | Path | None = None,
    #: (B019/A-328) the comparison ref the invoking GATE REQUEST supplies,
    #: for a lane that declared `judge.base_source = "request"`. It is a ref
    #: or an already-resolved commit and goes through the identical merge-base
    #: contract `judge.base` does; `resolve_base_declaration` refuses every
    #: disagreement between the two owners before any Git call.
    request_base: str | None = None,
    snapshot_limits: isolation.SnapshotLimits = isolation.DEFAULT_SNAPSHOT_LIMITS,
    allow_dirty: bool = False,
    dirty_ignore: tuple[str, ...] = (),
    diagnostics: "TextIO | None" = None,
    expected_plan_sha256: str | None = None,
    campaign_deadline_sha256: str | None = None,
    cold_witness: bool = False,
    r2_manifest: Path | None = None,
) -> Verdict:
    """``assay run``'s entry point (P17-P19; P23 two-state split A-189):
    dispatch on declared rigor, then either run the direct R0-only clean-tree
    path below or delegate whole to :func:`_run_higher_rigor_lane`.

    *adapter* is the ALREADY-RESOLVED :class:`~assay.adapters.base.
    LanguageAdapter` for ``lane.judge.language`` at whichever of R1/R2 is
    declared -- this function knows nothing about a
    :class:`~assay.registry.Registry`; resolving which adapter (or refusing
    an unsupported language/rigor pairing outright, before anything here runs
    at all) is :mod:`assay.cli`'s own job (work item 2). *adapter* is
    ``None`` exactly when NEITHER ``"R1"`` nor ``"R2"`` is in ``lane.rigor``.

    **The dispatch is a declared two-state policy, never a fallback
    (A-189).** ``rigor == ("R0",)`` retains this module's original direct
    live-tree execution below: no :mod:`assay.isolation` snapshot. Any lane
    declaring R1, R2 or R3 is instead handed whole to
    :func:`_run_higher_rigor_lane`, which owns the committed-snapshot state
    machine end to end (one resolved :class:`CommandPlan`, one shared
    :class:`LaneDeadline`, one prepared P22 seed, independent fresh
    snapshots per unit) -- see its own docstring and
    :mod:`assay.canary`/:mod:`assay.mutation` for R1/R2/R3's actual
    evaluation. A P22 refusal on that path is final; this function never
    catches it to retry against the live tree.

    **P26/A-212: one deadline, started once, reaches direct R0 too.**
    *deadline* is normally the single :class:`LaneDeadline` :mod:`assay.cli`
    started before HEAD resolution; ``None`` is a library convenience only
    (this function then starts and immediately enforces one from
    ``lane.budget_seconds``) -- never an omission of enforcement. Direct R0
    receives the ALREADY-ELAPSED remainder as its process timeout, never a
    fresh ``lane.budget_seconds``.

    **P26/A-213: evidence is bound to its lane source before any work.**
    *evidence*/*declared_evidence* must be exactly ``lane.judge.evidence``'s
    own ordered identities (empty when the lane declares none); see
    :func:`_require_evidence_bound_to_lane`.

    **P20 (A-175): the post-command repository check precedes the claim.**
    Immediately after the command returns, the whole Git-visible repository
    is compared against the commit this function itself resolved before the
    command ran -- never the caller's *commit* argument, which is an
    identity assay is asked to RECORD rather than one it has verified. The
    pre-run guard proves what existed BEFORE the command; this proves
    nothing was left behind (a tracked test/support file the command
    happened to modify, for instance).

    That comparison is TWO facts, not one (reviewer repair): the tree must
    still be clean, AND ``HEAD`` must still be the resolved pre-run commit.
    Dirt alone is not sufficient, because a command that COMMITS leaves a
    perfectly clean tree while moving what a higher-rigor lane would compare
    against. Dirt keeps precedence over a moved ``HEAD``: a command that both
    committed and left unrelated dirt has the stronger, unusable tree. Assay
    never cleans the consumer's tree to make a claim true.
    """
    if (
        lane.judge is not None
        and lane.judge.mutation is not None
        and not lane.judge.mutation.is_ingested
        and lane.judge.mutation.jobs is None
    ):
        lane = replace(
            lane,
            judge=replace(
                lane.judge,
                mutation=replace(lane.judge.mutation, jobs=1),
            ),
        )
    if progress_stream is None and progress_artifact is not None:
        # (B064) The library-caller path: nobody upstream owns the stream, so
        # open it here for the WHOLE lane and re-enter with it. Before this
        # item the artifact was opened four layers down, inside
        # `mutation.run_mutation`, which is why `--progress` on an R0/R1 lane
        # produced an empty file -- the only producer lived at R2.
        #
        # Re-entry rather than an enclosing `with` around this function's
        # body: the body has a dozen early returns across two dispatch
        # branches, and indenting all of it to gain one context manager buys
        # a large blast radius for no behaviour. `progress_stream` is set on
        # the way back in, so the recursion is exactly one level deep.
        with mutation.progress_writer(Path(progress_artifact)) as raw_write:
            stream = mutation.ProgressStream(raw_write, clock=clock, monotonic=monotonic)
            stream.emit_run_header(
                commit=commit,
                lane=lane.name,
                rigor=lane.rigor,
                budget_s=lane.budget_seconds,
                budget_per_candidate_s=_declared_budget_per_candidate_seconds(lane),
                jobs=(
                    lane.judge.mutation.jobs
                    if lane.judge is not None
                    and lane.judge.mutation is not None
                    and not lane.judge.mutation.is_ingested
                    else None
                ),
                attribution=(
                    "overlap-conservative"
                    if lane.judge is not None
                    and lane.judge.mutation is not None
                    and not lane.judge.mutation.is_ingested
                    and lane.judge.mutation.jobs is not None
                    and lane.judge.mutation.jobs > 1
                    else "serial"
                    if lane.judge is not None
                    and lane.judge.mutation is not None
                    and not lane.judge.mutation.is_ingested
                    else None
                ),
            )
            return run_lane(
                lane,
                commit=commit,
                repo=repo,
                project_root=project_root,
                adapter=adapter,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                process_runner=process_runner,
                clock=clock,
                monotonic=monotonic,
                scratch_root_factory=scratch_root_factory,
                evidence=evidence,
                declared_evidence=declared_evidence,
                deadline=deadline,
                resume=resume,
                shard=shard,
                candidate_selection=candidate_selection,
                expected_selection_sha256=expected_selection_sha256,
                rejudge=rejudge,
                rejudge_outcome=rejudge_outcome,
                flex=flex,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                progress_artifact=None,
                progress_stream=stream,
                progress_heartbeat_seconds=progress_heartbeat_seconds,
                state_dir=state_dir,
                state_root_fd=state_root_fd,
                state_root_guard=state_root_guard,
                reuse_from=reuse_from,
                request_base=request_base,
                expected_plan_sha256=expected_plan_sha256,
                campaign_deadline_sha256=campaign_deadline_sha256,
                snapshot_limits=snapshot_limits,
                allow_dirty=allow_dirty,
                dirty_ignore=dirty_ignore,
                diagnostics=diagnostics,
            )

    _require_evidence_bound_to_lane(lane, declared_evidence, evidence)

    # B019/A-328: resolved HERE, above the R0/higher-rigor dispatch, so an
    # R0-only lane handed a stray --request-base refuses on the same terms a
    # higher-rigor one does. Below the dispatch it would have been reachable
    # only from the snapshot path, and a request-supplied base silently
    # ignored by an R0 lane is the same class of inert input the refusal
    # exists to remove. No Git call happens here -- this is the DECLARATION,
    # and `_resolve_declared_base` still owns turning it into a commit.
    base_declaration = resolve_base_declaration(lane, request_base)

    # (A-253/A-284, W3) The external-tool PATH preflight, at the TOP of this
    # function -- before ANY snapshot, command or Git work -- guarded on
    # *adapter* being resolved. There is no earlier "the adapter was just
    # resolved" position inside this function to slot into: `run_lane`
    # never resolves an adapter itself (see this function's own docstring
    # above -- that is `assay.cli`'s job), so `adapter` arrives already
    # resolved or not at all. `adapter is None` exactly when NEITHER `"R1"`
    # nor `"R2"` is declared, so an R0-only lane never reaches the loop
    # below; every lane that DOES carry an adapter is checked here before
    # either dispatch state (direct R0 or `_run_higher_rigor_lane`) begins,
    # which is the one insertion point that covers both.
    #
    # `refuse_lane` (never a bare `raise`): this function's other pre-work
    # refusals below build a complete refusal artifact the same way, and a
    # bare exception here would propagate past every later terminal path
    # this build already promises emits one (work item 3's "every later
    # terminal path must emit a complete artifact") -- `commit` is already
    # resolved by the time `run_lane` is called, so an un-auditable refusal
    # here would be exactly the shape P17 exists to remove.
    if adapter is not None:
        for tool in adapter.external_tools:
            if shutil.which(tool) is None:
                # (B053/DA-R3) WHICH tool is the only actionable fact in this
                # refusal and it is known exactly here; the bare
                # `NO_MEASUREMENT`/`MISSING_EXTERNAL_TOOL` pair the document
                # carries names none of the adapter's tools.
                tool_detail = announce_refusal(
                    AssayError(
                        f"the {adapter.name!r} adapter needs the external tool "
                        f"{tool!r}, which is not on PATH in this environment "
                        f"-- install it, or run the lane where it is "
                        f"available. Declared tools: "
                        f"{', '.join(adapter.external_tools)}",
                        outcome=Outcome.NO_MEASUREMENT,
                        reason_code=ReasonCode.MISSING_EXTERNAL_TOOL,
                    ),
                    diagnostics=diagnostics,
                )
                return refuse_lane(
                    lane,
                    commit=commit,
                    status=Outcome.NO_MEASUREMENT,
                    reason_code=ReasonCode.MISSING_EXTERNAL_TOOL,
                    detail=tool_detail,
                    argv_append=argv_append,
                    passthrough_source=passthrough_source,
                    infrastructure_source=infrastructure_source,
                    infrastructure_environment=infrastructure_environment,
                    assay_version=assay_version,
                    judge_provenance=judge_provenance,
                    evidence=evidence,
                    declared_evidence=declared_evidence,
                    clock=clock,
                )

    if deadline is None:
        # A library convenience for a non-CLI caller only -- CLI always
        # passes the instance it started before HEAD resolution (A-212).
        deadline = LaneDeadline.start(
            budget_seconds=lane.budget_seconds, monotonic=monotonic
        )

    scratch_dirs.judge_start(lane.budget_seconds)

    # B141: config loading proves that an exact-file root exists in the
    # invoking checkout, but ignored/untracked files are absent from the
    # judged commit snapshot. Apply the same Git-tree check that `assay plan`
    # uses, so its candidate inventory cannot disagree with this run.
    judge = lane.judge
    project_prefix: PurePosixPath | None = None
    if (
        adapter is not None
        and judge is not None
        and judge.source_roots is not None
    ):
        try:
            repo_top = git.repo_top(repo, remaining=deadline.remaining)
            project_prefix = _resolved_project_prefix(repo_top, project_root)
            _require_exact_source_roots_tracked(
                repo=repo,
                commit=commit,
                project_root=project_root,
                project_prefix=project_prefix,
                source_roots=judge.source_roots,
                remaining=deadline.remaining,
            )
        except AssayError as exc:
            file_root_detail = announce_refusal(exc, diagnostics=diagnostics)
            return refuse_lane(
                lane,
                commit=commit,
                status=exc.outcome,
                reason_code=exc.reason_code,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                project_prefix=project_prefix,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                clock=clock,
                detail=file_root_detail,
            )

    # (B010) A lane may declare WHERE its command is meaningful. Run the probe
    # in the INVOKING environment before any repository or snapshot work and
    # refuse loudly on a nonzero exit, rather than surfacing an unrelated
    # suite failure from the wrong dependency closure.
    if lane.environment_command is not None:
        # (B025) This resolution used to never forward *infrastructure_source*/
        # *infrastructure_environment* at all -- unconditionally crashing on
        # any lane pairing `environment_command` with a `derived:` fact,
        # resolvable or not (the one call site in this function that was
        # broken by a missing forward, not just a missing refusal). Both are
        # in scope here already; there is no reason for the probe's own plan
        # to see a different infrastructure world than the real command's.
        try:
            probe_env_effective = resolve_command_plan(
                lane,
                argv_append=(),
                passthrough_source=(
                    os.environ if passthrough_source is None else passthrough_source
                ),
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
            ).env_effective
        except AssayError as exc:
            # An unresolvable infrastructure declaration, refused the same
            # way every other post-HEAD-resolution refusal in this function
            # is -- `project_prefix` stays `None`, matching the
            # MISSING_EXTERNAL_TOOL refusal just above, which resolves no
            # repository identity at this point either.
            probe_infra_detail = announce_refusal(exc, diagnostics=diagnostics)
            return refuse_lane(
                lane,
                commit=commit,
                status=exc.outcome,
                reason_code=exc.reason_code,
                detail=probe_infra_detail,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                clock=clock,
            )
        # B032/A-322: `execute_plan` reads its `timeout=` ARGUMENT, never
        # `plan.budget_seconds` -- so the cap below was dead code and a hung
        # probe consumed the whole lane budget (measured: an
        # `environment_command` of `sleep 45` under `budget = "5m"` ran for
        # 45 s and then PASSED). The SAME value now reaches both, so the cap
        # is enforced where it is actually read.
        probe_timeout = min(PROBE_BUDGET_SECONDS, deadline.remaining())
        probe_plan = CommandPlan(
            argv_declared=tuple(lane.environment_command),
            argv_appended=(),
            argv_effective=tuple(lane.environment_command),
            env_declared=MappingProxyType(dict(lane.env)),
            env_effective=probe_env_effective,
            env_passthrough=lane.effective_env_passthrough,
            allow_argv_append=False,
            budget_seconds=probe_timeout,
            project_prefix=None,
        )
        probe_result = execute_plan(
            probe_plan,
            cwd=project_root,
            timeout=probe_timeout,
            process_runner=process_runner,
            clock=clock,
        )
        if probe_result.outcome is not Outcome.PASS:
            probe_status, probe_reason = _probe_refusal_terminal(probe_result)
            probe_detail = _report_probe_refusal(
                lane,
                probe_result,
                status=probe_status,
                reason_code=probe_reason,
                diagnostics=diagnostics,
                probe_timeout=probe_timeout,
            )
            return refuse_lane(
                lane,
                commit=commit,
                status=probe_status,
                reason_code=probe_reason,
                detail=probe_detail,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                clock=clock,
            )

    # (A-254) The declared-environment precondition, checked BEFORE the
    # higher-rigor delegation below so one insertion point covers both paths.
    #
    # WHY this exists: `resolve_command_plan` copies a passthrough name only
    # `if name in source`, so an ABSENT one is silently dropped and the lane
    # runs anyway. A lane that passes through a provenance or instance
    # identity in order to RECORD it in `env_effective` therefore produces a
    # clean PASS carrying no identity at all when the variable is missing --
    # measured, not theorised: a lane declaring
    # `env_passthrough = ["CIU_IMAGE_REVISION", "CIU_INSTANCE_ID"]` with
    # neither set emits `env_effective` without them and PASSes. That is
    # A-025's rule broken at the environment layer: the absence of a value
    # read as the absence of a requirement.
    #
    # This is a PRE-REPOSITORY refusal -- decided before any Git work -- so
    # `project_prefix=None` is the honest value, which is exactly the case
    # A-193 sanctions for it.
    #
    # `ERROR`/`BAD_LANE_CONFIG` rather than a new reason code: the lane as
    # DECLARED cannot be honoured in this environment, which is what that
    # terminal already means for the tracked-coverage-artifact refusal. A
    # dedicated `NO_MEASUREMENT` code would be marginally more precise, and
    # would cost a closed-enum widening every consumer's schema copy would
    # then reject -- a price A-138/A-170 make deliberate, not incidental.
    missing_required = [
        name for name in lane.env_required
        if name not in (os.environ if passthrough_source is None else passthrough_source)
    ]
    if missing_required:
        # (B053/DA-R3) The variable names are the fact, and they are known
        # only here -- `ERROR`/`BAD_LANE_CONFIG` is shared with a dozen
        # unrelated causes, so without this line the operator cannot tell an
        # unset environment variable from a malformed lane file.
        env_required_detail = announce_refusal(
            AssayError(
                f"lane {lane.name!r} declares env_required "
                f"{missing_required} which "
                f"{'is' if len(missing_required) == 1 else 'are'} not set in "
                f"the invoking environment -- assay refuses to run a lane "
                f"whose declared inputs are absent rather than measure it "
                f"with them missing. Set "
                f"{', '.join(missing_required)}, or drop "
                f"{'it' if len(missing_required) == 1 else 'them'} from "
                f"'env_required'.",
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            ),
            diagnostics=diagnostics,
        )
        return refuse_lane(
            lane,
            commit=commit,
            status=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
            detail=env_required_detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )

    # (B006a/A-269 WI-2, §3.3 item 1) Resolved BEFORE the R0/higher-rigor
    # dispatch below, and unconditionally -- not only on the higher-rigor
    # branch -- so a directly constructed `Lane` that pairs R0-only rigor
    # with a declared isolation policy is refused here too, never silently
    # accepted because its rigor happened to route it past P22 entirely.
    snapshot_policy = _snapshot_policy_for_lane(lane)

    r1_declared = "R1" in lane.rigor
    r2_declared = "R2" in lane.rigor
    r3_declared = "R3" in lane.rigor

    def _refuse_cold_witness(message: str) -> Verdict:
        detail = announce_refusal(
            AssayError(
                message,
                outcome=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
            ),
            diagnostics=diagnostics,
        )
        return refuse_lane(
            lane,
            commit=commit,
            status=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
            detail=detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=project_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )

    if r2_manifest is not None and not cold_witness:
        return _refuse_cold_witness("--r2-manifest requires --cold-witness")
    if cold_witness and not (
        r2_declared
        and adapter is not None
        and adapter.name == "python"
        and lane.judge is not None
        and lane.judge.mutation is not None
        and not lane.judge.mutation.is_ingested
    ):
        return _refuse_cold_witness(
            "--cold-witness requires a native Python R2 lane"
        )

    shard_index: int | None = None
    shard_count: int | None = None
    if shard is not None:
        try:
            raw_index, raw_count = shard.split("/", 1)
            shard_index = int(raw_index)
            shard_count = int(raw_count)
            # Zero-based, matching config.py/the verdict schema/CONSUMERS.md
            # -- never `- 1`. Dry bounds check only (empty candidate tuple);
            # the real selection happens inside `mutation.run_mutation`.
            mutation.select_mutation_shard((), index=shard_index, count=shard_count)
        except (ValueError, AttributeError):
            # A-139: HEAD is already resolved above (this function's own
            # *commit* parameter) -- a bad `--shard` refusal here is one of
            # work item 3's "later terminal paths" and MUST emit a complete
            # artifact exactly like the `missing_required` refusal just
            # above, never an uncaught exception that reaches `main()` with
            # nothing to write.
            #
            # (B053/DA-R3) The spec the operator actually typed is echoed
            # back: `ERROR`/`BAD_LANE_CONFIG` alone gives them nothing to
            # correct, and the offending string is known only here.
            shard_detail = announce_refusal(
                AssayError(
                    f"--shard {shard!r} is not a shard spec: it must be "
                    f"INDEX/COUNT with zero-based integers and "
                    f"0 <= INDEX < COUNT (for example --shard 0/4).",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                ),
                diagnostics=diagnostics,
            )
            return refuse_lane(
                lane,
                commit=commit,
                status=Outcome.ERROR,
                reason_code=ReasonCode.BAD_LANE_CONFIG,
                detail=shard_detail,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                clock=clock,
            )

    reuse_source = None
    if reuse_from is not None:
        def _refuse_reuse(exc: AssayError) -> Verdict:
            detail = announce_refusal(exc, diagnostics=diagnostics)
            return refuse_lane(
                lane,
                commit=commit,
                status=exc.outcome,
                reason_code=exc.reason_code,
                detail=detail,
                argv_append=argv_append,
                passthrough_source=passthrough_source,
                infrastructure_source=infrastructure_source,
                infrastructure_environment=infrastructure_environment,
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                clock=clock,
            )

        if shard is not None:
            return _refuse_reuse(
                AssayError(
                    "--reuse-from cannot be combined with --shard; selective "
                    "reuse produces only a complete unsharded campaign",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
            )
        if (
            not r2_declared
            or lane.judge is None
            or lane.judge.mutation is None
            or lane.judge.mutation.format is not None
        ):
            return _refuse_reuse(
                AssayError(
                    "--reuse-from requires a native R2 mutation lane",
                    outcome=Outcome.ERROR,
                    reason_code=ReasonCode.BAD_LANE_CONFIG,
                )
            )
        from .reuse import load_reuse_source

        try:
            reuse_source = load_reuse_source(reuse_from)
        except AssayError as exc:
            return _refuse_reuse(exc)
        if diagnostics is not None:
            if reuse_source.cold_start:
                print(
                    f"assay: --reuse-from {str(reuse_from)!r} is a "
                    f"v{reuse_source.schema_version} cold "
                    "start; no prior candidates are reusable, so every "
                    "current candidate will run fully after baseline PASS",
                    file=diagnostics,
                )
            elif not reuse_source.complete_unsharded_native:
                print(
                    f"assay: --reuse-from {str(reuse_from)!r} is not a "
                    "complete unsharded native campaign; every current "
                    "candidate will run fully after baseline PASS",
                    file=diagnostics,
                )

    # (B091/D-23, P7 A5) `--rejudge`/`--rejudge-outcome`, parsed and refused
    # HERE -- the same point *shard* is, and the same clean `BAD_LANE_CONFIG`
    # shape (a complete refused verdict, never an uncaught exception) rather
    # than deferring to `mutation.run_mutation`'s own defensive `ValueError`s,
    # which exist for a direct library caller bypassing the CLI, not for an
    # operator's own typo.
    def _refuse_bad_rejudge_config(message: str) -> Verdict:
        detail = announce_refusal(
            AssayError(
                message, outcome=Outcome.ERROR, reason_code=ReasonCode.BAD_LANE_CONFIG
            ),
            diagnostics=diagnostics,
        )
        return refuse_lane(
            lane,
            commit=commit,
            status=Outcome.ERROR,
            reason_code=ReasonCode.BAD_LANE_CONFIG,
            detail=detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )

    rejudge_ids: frozenset[str] = frozenset()
    if rejudge is not None:
        rejudge_ids = frozenset(
            part.strip() for part in rejudge.split(",") if part.strip()
        )
        if not rejudge_ids:
            return _refuse_bad_rejudge_config(
                f"--rejudge {rejudge!r} names no candidate id -- expected a "
                f"comma-separated list, e.g. --rejudge abc123,def456."
            )

    # `"error"` is accepted as a documented alias for the real bucket name
    # `"crashed"` (Outcome.ERROR is what `_classify_mutant_result` maps onto
    # that bucket) -- the handoff's own example spelling
    # (`--rejudge-outcome hung,budget_exceeded,error`) is honoured verbatim
    # at the CLI surface, while `mutation.run_mutation` itself only ever
    # sees canonical `MUTATION_BUCKETS` names.
    _REJUDGE_OUTCOME_ALIASES = {"error": "crashed"}
    rejudge_outcomes: frozenset[str] = frozenset()
    if rejudge_outcome is not None:
        raw_outcomes = frozenset(
            _REJUDGE_OUTCOME_ALIASES.get(token, token)
            for part in rejudge_outcome.split(",")
            if (token := part.strip())
        )
        unknown_outcomes = raw_outcomes - frozenset(mutation.MUTATION_BUCKETS)
        if not raw_outcomes:
            return _refuse_bad_rejudge_config(
                f"--rejudge-outcome {rejudge_outcome!r} names no outcome "
                f"bucket -- expected a comma-separated subset of "
                f"{sorted(mutation.MUTATION_BUCKETS)} (or 'error' as an "
                f"alias for 'crashed')."
            )
        if unknown_outcomes:
            return _refuse_bad_rejudge_config(
                f"--rejudge-outcome {rejudge_outcome!r}: unknown bucket(s) "
                f"{sorted(unknown_outcomes)}; expected a comma-separated "
                f"subset of {sorted(mutation.MUTATION_BUCKETS)} (or 'error' "
                f"as an alias for 'crashed')."
            )
        rejudge_outcomes = raw_outcomes

    if (rejudge_ids or rejudge_outcomes) and not resume:
        return _refuse_bad_rejudge_config(
            "--rejudge/--rejudge-outcome require --resume -- rejudging "
            "drops matching records from the resume store before it is "
            "consulted, which is meaningless when nothing is being resumed."
        )

    if r1_declared or r2_declared or r3_declared:
        # A-189: exact R0 alone stays on the direct live-tree path below;
        # every higher-rigor lane uses P22's committed-snapshot state
        # machine instead, with no live-tree fallback on its refusal.
        # `snapshot_policy` is never `None` here: `_snapshot_policy_for_lane`
        # only returns `None` for an R0-only lane, and this branch is
        # exactly `r1_declared or r2_declared or r3_declared`.
        return _run_higher_rigor_lane(
            lane,
            commit=commit,
            repo=repo,
            project_root=project_root,
            adapter=adapter,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            process_runner=process_runner,
            clock=clock,
            deadline=deadline,
            scratch_root_factory=scratch_root_factory,
            r1_declared=r1_declared,
            r2_declared=r2_declared,
            r3_declared=r3_declared,
            snapshot_policy=snapshot_policy,
            snapshot_limits=snapshot_limits,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            resume=resume,
            shard_index=shard_index,
            shard_count=shard_count,
            candidate_selection=candidate_selection,
            expected_selection_sha256=expected_selection_sha256,
            rejudge_ids=rejudge_ids,
            rejudge_outcomes=rejudge_outcomes,
            flex=flex,
            reuse_source=reuse_source,
            evidence=evidence,
            declared_evidence=declared_evidence,
            progress_stream=progress_stream,
            progress_heartbeat_seconds=progress_heartbeat_seconds,
            state_dir=state_dir,
            state_root_fd=state_root_fd,
            state_root_guard=state_root_guard,
            allow_dirty=allow_dirty,
            dirty_ignore=dirty_ignore,
            base_declaration=base_declaration,
            expected_plan_sha256=expected_plan_sha256,
            campaign_deadline_sha256=campaign_deadline_sha256,
            cold_witness=cold_witness,
            r2_manifest=r2_manifest,
            diagnostics=diagnostics,
        )

    # A-175 / work item 6: the post-command comparison is against the RESOLVED
    # pre-run commit, so that commit is read HERE, from git, at the same point
    # the pre-run cleanliness guard reads the tree -- never taken from the
    # caller's own `commit` label, which is an identity assay is asked to
    # record rather than a fact it has verified.
    pre_run_head = git.head_rev(repo, remaining=deadline.remaining)
    # A-193 (reviewer repair): "Direct `run_lane` already has repo/project
    # identity and must pass its exact prefix; only a pre-repository refusal
    # or standalone helper may honestly retain `None`." Read here, beside the
    # other two pre-run Git facts, so this path's own plan states the same
    # truth the higher-rigor path's does.
    direct_prefix = _resolved_project_prefix(
        git.repo_top(repo, remaining=deadline.remaining), project_root
    )

    direct_dirty = git.dirty_paths(repo, remaining=deadline.remaining)
    if direct_dirty:
        # (B053/DA-R3) The direct-R0 path's own copy of the tree guard
        # (A-189: an R0-only lane never enters the snapshot state machine),
        # and it owes the same sentence the higher-rigor one does. The
        # difference is only in WHY the dirt matters: this path measures the
        # live tree and records `commit` as the identity of what it measured.
        direct_dirty_detail = announce_refusal(
            AssayError(
                f"{len(direct_dirty)} uncommitted file(s) in {repo} -- the "
                f"verdict would be labelled with commit {commit} while the "
                f"tree that ran is not that commit. Commit or stash, then "
                f"re-run. Affected: {', '.join(direct_dirty)}",
                outcome=Outcome.NO_MEASUREMENT,
                reason_code=ReasonCode.DIRTY_TREE,
            ),
            diagnostics=diagnostics,
        )
        return refuse_lane(
            lane,
            commit=commit,
            status=Outcome.NO_MEASUREMENT,
            reason_code=ReasonCode.DIRTY_TREE,
            detail=direct_dirty_detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=direct_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )

    # P26/A-212: direct R0 executes the already-resolved plan with the
    # deadline's CURRENT remainder, never a fresh `lane.budget_seconds` --
    # evidence/HEAD/dirt work already spent from the same singular budget.
    try:
        plan = resolve_command_plan(
            lane,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=direct_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
        )
    except AssayError as exc:
        # (B025) The direct R0-only path's own plan resolution -- the third
        # of the sites an unresolvable infrastructure declaration could
        # crash from, alongside `_run_higher_rigor_lane`'s and
        # `refuse_lane`'s own (see those two sites' identical comments).
        # `docs/CONSUMERS.md`'s own B013 example lane declares `rigor =
        # ["R0"]`, so this is not a rare corner of the dispatch -- it is the
        # documented shape for the feature.
        direct_infra_detail = announce_refusal(exc, diagnostics=diagnostics)
        return refuse_lane(
            lane,
            commit=commit,
            status=exc.outcome,
            reason_code=exc.reason_code,
            detail=direct_infra_detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=direct_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )
    # (B028/DA-D10) THE ONE OUTER CATCH FOR DIRECT R0.
    #
    # `LaneDeadline.remaining()` raises `BUDGET_EXCEEDED`/`LANE_TIMEOUT` the
    # instant the lane-wide budget is spent, and this tail reads it three
    # times: once for the command's own timeout, then twice more in the
    # post-command dirt/HEAD guard below. The command's own overrun is
    # already converted into a `CommandResult` by `execute_command`, so the
    # crash B028 measured was the NEXT read -- `git.dirty_paths(...,
    # remaining=deadline.remaining)` -- raising uncaught past `main()`, which
    # exited 4 having written NOTHING to the reserved `--verdict-json`.
    #
    # One catch around the whole tail, not one per `remaining()` call: DA-D10
    # says so explicitly, and the reason is that the sixteen timing checks in
    # this codebase are a moving target while the two dispatch entry points
    # are not. A wrapper per call site is a rule every future timing check
    # must remember; a boundary is a rule the code enforces.
    #
    # `result_holder` is the state question the entry's own "why this needs a
    # design pass" section raises: what exists at the moment of the timeout.
    # If the command already ran, its result is real evidence -- the argv,
    # the timing, the output tails -- and the verdict keeps it, carrying the
    # refusing pair as the R0 claim. If it did not, there is no result to
    # assemble from and `refuse_lane` builds the complete refusal artifact,
    # exactly as this function's other pre-work refusals do.
    result_holder: list[CommandResult] = []
    try:
        # (B064) The DIRECT R0-only path emits `command_started` /
        # `command_running` / `command_finished` and NOTHING ELSE.
        #
        # It must not emit `snapshot_materialized`: this branch measures the
        # consumer's LIVE tree (A-189) and no snapshot exists anywhere in it.
        # The vocabulary is closed precisely so a reader can trust a phase
        # name, and emitting a phase that did not happen -- to make two
        # dispatch branches look alike -- would be the first lie in an
        # artifact whose only job is to say what is happening right now.
        # `coverage_parsed` is absent for the same reason: an R0-only lane
        # parses no coverage. `verdict_written` still terminates the stream,
        # from `cli`.
        if progress_stream is not None:
            progress_stream.emit(
                {
                    "event": "command_started",
                    "phase": "direct",
                    "argv": list(plan.argv_effective),
                }
            )
        # (Round-1 N3) The heartbeat deliberately uses the REAL monotonic
        # clock at both of its two call sites, rather than this path's
        # injected `monotonic`. `command_elapsed_s` reports wall-clock
        # progress to a human or a watching orchestrator; it is not deadline
        # arithmetic and never feeds a refusal, so a test's frozen or
        # accelerated deadline clock must not silently retime it. The
        # baseline site (`_execute_snapshot_unit`) has no injected clock to
        # pass, and the two sites now agree instead of differing by accident.
        with _command_heartbeat(
            progress_stream,
            interval_seconds=progress_heartbeat_seconds,
            phase="direct",
        ):
            result = execute_plan(
                plan,
                cwd=project_root,
                timeout=deadline.remaining(),
                process_runner=process_runner,
                clock=clock,
                # (B078) The R0-ONLY lane's path. It reaches `execute_plan`
                # directly rather than through `execute_command`, so the
                # design document's own wiring pointer (`execute_command`)
                # would have missed it.
                #
                # It is NOT, however, the path RG-45 reproduces on -- an
                # earlier version of this comment claimed dstdns's `ui_unit`
                # was an R0-only lane, and it is not: it declares
                # `rigor = ["R0", "R1"]`, so `run_lane` dispatches it to
                # `_run_higher_rigor_lane` and it never arrives here. That
                # lane's R0 command runs in `_run_prepared_lane`'s baseline
                # unit, which is wired separately (round-1 blocker 1).
                result_report=lane.result_report,
                classify_resource_contention=_gate_contention_attribution_enabled(),
                classify_r0_termination=True,
            )
        _announce_r0_pressure(result, diagnostics=diagnostics)
        if progress_stream is not None:
            progress_stream.emit(_command_finished_event(result, phase="direct"))
        result_holder.append(result)
        return _finish_direct_r0_lane(
            lane,
            commit=commit,
            repo=repo,
            result=result,
            pre_run_head=pre_run_head,
            deadline=deadline,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
            diagnostics=diagnostics,
        )
    except AssayError as exc:
        detail = announce_refusal(exc, diagnostics=diagnostics)
        if result_holder:
            return assemble_verdict(
                lane=lane,
                commit=commit,
                result=result_holder[0],
                claims=(
                    Claim(
                        rigor="R0",
                        source="computed",
                        status=exc.outcome,
                        verified_by_assay=True,
                        reason_code=exc.reason_code,
                        detail=detail.text if detail else None,
                        detail_dropped_bytes=(
                            detail.dropped_bytes if detail else None
                        ),
                    ),
                ),
                assay_version=assay_version,
                judge_provenance=judge_provenance,
                evidence=evidence,
                declared_evidence=declared_evidence,
                ended=iso_utc(clock()),
            )
        return refuse_lane(
            lane,
            commit=commit,
            status=exc.outcome,
            reason_code=exc.reason_code,
            detail=detail,
            argv_append=argv_append,
            passthrough_source=passthrough_source,
            project_prefix=direct_prefix,
            infrastructure_source=infrastructure_source,
            infrastructure_environment=infrastructure_environment,
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            clock=clock,
        )


def _finish_direct_r0_lane(
    lane: Lane,
    *,
    commit: str,
    repo: Path,
    result: CommandResult,
    pre_run_head: str,
    deadline: LaneDeadline,
    assay_version: str,
    judge_provenance: JudgeProvenance | None,
    evidence: tuple[Evidence, ...],
    declared_evidence: tuple[EvidenceDeclaration, ...],
    clock: Clock,
    diagnostics: "TextIO | None" = None,
) -> Verdict:
    """The direct-R0 path's post-command work, extracted verbatim so that
    B028's one outer catch can span it without indenting sixty lines of
    A-175/A-178 reasoning into a ``try``.

    Nothing here changed with B028 except its address: the post-run dirt/HEAD
    guard, its precedence rule and its two terminals are exactly what
    :func:`run_lane` executed inline before.

    (B053/DA-R8) *diagnostics* is the one thing B028's extraction did NOT
    carry over, and R-1's round 1 measured the consequence: this function was
    created in this branch and given no stream, so the post-command
    ``DIRTY_TREE``/``HEAD_CHANGED`` it refuses with printed nothing while the
    branch claimed "every refusal reachable through ``assay run``" was
    announced. Its single caller (:func:`run_lane`) already threads the
    stream through nine other call sites in the same body.
    """
    r0_claim = build_r0_claim(result)

    # A-175: post-command dirt precedes the final claim. The pre-run guard
    # above proves what existed BEFORE the command; it says nothing about
    # what the command left behind.
    #
    # Reviewer repair (work item 6, "compare the whole Git-visible repository
    # against the RESOLVED PRE-RUN COMMIT"): dirt alone is not that
    # comparison. A command that COMMITS leaves a perfectly clean tree, so a
    # dirt-only check passes -- while a higher-rigor lane's own base
    # resolution re-reads HEAD live and would then measure the NEW commit,
    # while the verdict records the pre-run one. Reproduced end to end
    # before the repair: a lane whose command committed away its own
    # uncovered line turned a real FAIL/UNCOVERED_LINES at 50.0% into PASS
    # at 100.0%, with the artifact still naming the commit that was never
    # measured. This is the same A-175 terminal `_execute_snapshot_unit`
    # checks one level down for every higher-rigor unit -- no new reason
    # code, no schema change.
    #
    # P21 work item 10 / A-178 replaces P20's single collapsed terminal. The
    # observation order is exactly one `dirty_paths` call, and `head_rev`
    # ONLY on the clean branch -- both because a second Git observation of the
    # same fact can disagree with the first, and because precedence must be
    # decided by the rule rather than by whichever call an `or` evaluated
    # first. Dirt keeps precedence: a command that both committed and left
    # unrelated dirt has an unusable tree, which is the stronger statement.
    # A clean tree whose HEAD moved is NOT dirty, and calling it DIRTY_TREE
    # was a false diagnosis for exactly the case P20 reproduced (a command
    # that commits away its own uncovered line).
    #
    # (B053/DA-R8) Both facts are KEPT rather than evaluated for truthiness
    # and dropped -- the observation order above is unchanged, but the guard
    # can now name which paths, or which two revisions, and does.
    post_run_reason: ReasonCode | None = None
    post_dirty = git.dirty_paths(repo, remaining=deadline.remaining)
    post_observed_head: str | None = None
    if post_dirty:
        post_run_reason = ReasonCode.DIRTY_TREE
    else:
        post_observed_head = git.head_rev(repo, remaining=deadline.remaining)
        if post_observed_head != pre_run_head:
            post_run_reason = ReasonCode.HEAD_CHANGED
    if post_run_reason is not None:
        post_error = post_command_refusal(
            post_run_reason,
            where=repo,
            recorded_commit=pre_run_head,
            dirty=post_dirty,
            observed_head=post_observed_head,
        )
        direct_post_detail = announce_refusal(
            post_error,
            diagnostics=diagnostics,
        )
        # Keep the measured R0 failure in its claim even though this later
        # post-run guard replaces the claim status with NO_MEASUREMENT. In
        # this one case both diagnostics share the existing unstructured
        # bounded detail field; the stderr refusal line remains unchanged.
        if r0_claim.detail is not None:
            combined = f"{r0_claim.detail}; run refusal: {post_error}"
            direct_post_detail = refusal_detail(combined)
        return assemble_verdict(
            lane=lane,
            commit=commit,
            result=result,
            claims=(
                Claim(
                    rigor="R0",
                    source="computed",
                    status=Outcome.NO_MEASUREMENT,
                    verified_by_assay=True,
                    reason_code=post_run_reason,
                    detail=direct_post_detail.text if direct_post_detail else None,
                    detail_dropped_bytes=(
                        direct_post_detail.dropped_bytes
                        if direct_post_detail
                        else None
                    ),
                ),
            ),
            assay_version=assay_version,
            judge_provenance=judge_provenance,
            evidence=evidence,
            declared_evidence=declared_evidence,
            ended=iso_utc(clock()),
        )

    return assemble_verdict(
        lane=lane,
        commit=commit,
        result=result,
        claims=(r0_claim,),
        assay_version=assay_version,
        judge_provenance=judge_provenance,
        evidence=evidence,
        declared_evidence=declared_evidence,
    )


def write_verdict(verdict: Verdict, destination: VerdictOutput) -> None:
    """Emit *verdict* through an ALREADY-RESERVED destination (P21/A-181).

    This function no longer interprets a path, chooses a temp name, or
    decides what an ``OSError`` means. All of that moved to
    :mod:`assay.output`, which owns the descriptor-held parent, the observed
    destination identity, and the single ``RESERVED -> EMITTED`` transition
    -- because those decisions have to be made BEFORE the lane's command
    runs, and this function is called after it.

    What remains here is the one thing this module owns: serialising the
    verdict. The reservation was taken by :mod:`assay.cli` before any HEAD,
    adapter, or consumer work, so by the time this is reached the only
    remaining question is whether the destination is still what was
    reserved -- and :meth:`assay.output.VerdictOutput.emit` answers it.
    """
    destination.emit(verdict.to_json())
