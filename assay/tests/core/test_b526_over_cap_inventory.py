"""B526: an over-cap mutation run reports the MEASURED candidate inventory.

Two counts exist on an over-cap run and they must not be confused:

* the verdict's ``candidate_count`` is the **refusal sentinel**
  ``max_mutants + 1`` -- it says only that the cap was exceeded;
* the progress ``end`` record's ``candidate_total`` is the **measured
  inventory** -- the candidate sites assay actually discovered in the
  selected targets, which is what a consumer needs in order to choose a cap.

Before B526 the ``end`` record reported the sentinel in ``candidate_total``
(1001 for a 1165-candidate lane with ``max_mutants = 1000``), so a reader
could not tell the cap from the inventory.
"""

from __future__ import annotations

import gc
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import (
    GitRepo,
    completed_process,
    make_deadline,
    make_lane,
    make_plan,
    prepared_snapshot,
)

from assay import mutation
from assay.adapters.python import PythonAdapter
from assay.errors import AssayError, Outcome, ReasonCode
from assay.mutation import (
    Mutation,
    MutationDiscoveryError,
    MutationSite,
    MutationTarget,
    run_mutation,
)
from assay.runner import LaneDeadline, execute_command
from assay.verdict import MAX_CANDIDATE_CEILING

_OPERATORS = ("python:bool-const-flip",)
_BASE_TEXT = "def flags():\n    a = True\n    return a\n"


def _bool_text(count: int) -> str:
    """*count* lines, each carrying exactly one ``bool-const-flip`` site."""
    return "".join(f"v{index} = True\n" for index in range(count))


def _bool_target(path: str, count: int) -> MutationTarget:
    return MutationTarget(
        path=path, text=_bool_text(count), lines=frozenset(range(1, count + 1))
    )


def _repo(tmp_path, targets) -> GitRepo:
    repo = GitRepo(path=tmp_path / "repo")
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write("pkg/base.py", _BASE_TEXT)
    for target in targets:
        repo.write(target.path, target.text)
    repo.commit_all("add targets")
    return repo


_DEFAULT_DEADLINE = object()


def _run_over_cap(
    tmp_path,
    targets,
    *,
    progress: bool,
    max_mutants: int = 1000,
    run_targets=None,
    adapter=None,
    context_sources=None,
    deadline=_DEFAULT_DEADLINE,
    operators=_OPERATORS,
):
    """One direct over-cap ``run_mutation`` call, returning ``(result, events)``.

    The process runner answers ONLY the baseline, in the repository path: any
    other ``cwd`` is a mutant actually running, which must never happen over
    the cap. ``events`` is ``None`` when no progress artifact was requested.
    *run_targets* is what is handed to ``run_mutation`` -- the same targets as
    a one-shot iterator, for the test that proves the run materializes them.
    *adapter*, *context_sources*, *deadline* and *operators* default to the
    plain Python run; the context-source tests pass their own.
    """
    repo = _repo(tmp_path, targets)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        raise AssertionError(f"a mutant ran over the cap (cwd={cwd!r})")

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    assert baseline.outcome is Outcome.PASS

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=(
                make_deadline() if deadline is _DEFAULT_DEADLINE else deadline
            ),
            targets=targets if run_targets is None else run_targets,
            adapter=PythonAdapter() if adapter is None else adapter,
            context_sources=context_sources,
            jobs=1,
            max_mutants=max_mutants,
            operators=operators,
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path if progress else None,
        )
    events = None
    if progress:
        events = [
            json.loads(line)
            for line in progress_path.read_text(encoding="utf-8").splitlines()
        ]
    return result, events


def _end_events(events):
    return [event for event in events if event["event"] == "end"]


# --- A: the measured inventory end to end, 1001 and 1165 shapes -------------


@pytest.mark.parametrize("count", (1001, 1165))
def test_over_cap_end_reports_the_measured_inventory(tmp_path, count: int):
    """A 1165-candidate lane under ``max_mutants = 1000`` must report 1165,
    not the 1001 refusal sentinel — and must still return the sentinel
    verdict, unchanged."""
    result, events = _run_over_cap(
        tmp_path, (_bool_target("pkg/flags.py", count),), progress=True
    )

    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert result.total == 0

    ends = _end_events(events)
    assert len(ends) == 1
    assert ends[0]["reason"] == "over_candidate_cap"
    assert ends[0]["candidate_total"] == count
    assert ends[0]["candidate_total_exact"] is True
    assert not any(event["event"] == "candidate" for event in events)


# --- B: the inventory spans every selected target, not just the reached ones --


def test_over_cap_inventory_counts_targets_after_the_cap(tmp_path):
    """1001 candidates are held by the collector (600 then 401 of 565), so an
    inventory built only from the files reached before the cap would say 1001
    again; the real answer is 1165."""
    targets = (
        _bool_target("pkg/a.py", 600),
        _bool_target("pkg/b.py", 565),
    )
    result, events = _run_over_cap(tmp_path, targets, progress=True)

    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    ends = _end_events(events)
    assert len(ends) == 1
    assert ends[0]["candidate_total"] == 1165
    assert ends[0]["candidate_total_exact"] is True


# --- C: `count_mutation_inventory` itself -----------------------------------
#
# The collector validates every returned batch against the exact text handed
# in (byte spans, non-no-op splices, the recorded line, identity order), so the
# fake adapter below returns real one-digit spans of its own target text: a
# fake that skipped those rules would make each test fail for the wrong reason.

def _digit_text(count: int, tag: str) -> str:
    """*count* lines, each carrying one digit; *tag* keeps every target's
    text distinct, which is how the fake adapter identifies its caller."""
    return "".join(f"v{index}_{tag} = 1\n" for index in range(count))


def _digit_target(path: str, count: int, tag: str) -> MutationTarget:
    return MutationTarget(
        path=path,
        text=_digit_text(count, tag),
        lines=frozenset(range(1, count + 1)),
    )


def _plain_target(path: str, count: int) -> MutationTarget:
    """*count* digit sites at *path*, tagged by the path itself: how the
    context-aware fake adapters identify their caller."""
    return _digit_target(path, count, path)


def _digit_sites(text: str, count: int, tag: str) -> tuple[MutationSite, ...]:
    """*count* real digit spans of *text*, one per line, identity-ordered.

    The replacement must never be a no-op (``_validate_sites`` refuses one),
    so it is chosen against the digits actually at the span.
    """

    sites: list[MutationSite] = []
    offset = 0
    for index in range(count):
        start = offset + len(f"v{index}_{tag} = ")
        # One digit per line: the span is exactly the ``1`` after ``= ``.
        end = start + 1
        digits = text[start:end]
        sites.append(
            MutationSite(
                start_byte=start,
                end_byte=end,
                replacement=("8" if digits == "9" else "9").encode("utf-8"),
                lineno=index + 1,
                operator="python:compare-swap",
                description=f"site-{index}",
            )
        )
        offset += len(f"v{index}_{tag} = 1\n")
    return tuple(sites)


class _RecordingAdapter:
    """Records every discovery call so a test can assert what the counter
    ASKED for, not merely what it returned. An answer may be an exception
    instance, raised exactly the way a real adapter's discovery failure
    would be."""

    name = "recording"

    def __init__(self, answers: dict[str, object], texts: dict[str, str]) -> None:
        self._answers = answers
        self._text_to_path = {text: path for path, text in texts.items()}
        self.calls: list[tuple[str, int]] = []

    def generate_mutation_sites(self, text, lines, *, operators, limit):
        path = self._text_to_path[text]
        self.calls.append((path, limit))
        answer = self._answers[path]
        if isinstance(answer, BaseException):
            raise answer
        return answer


def test_every_target_is_asked_for_the_full_ceiling_and_the_count_is_exact():
    """Counting wants the INVENTORY, not the run's bounded job list, so each
    target gets the whole per-call ceiling and the descriptors are dropped
    before the next target is visited."""
    texts = {
        "a.py": _digit_text(3, "a"),
        "b.py": _digit_text(9, "b"),
        "c.py": _digit_text(9, "c"),
    }
    adapter = _RecordingAdapter(
        {
            "a.py": _digit_sites(texts["a.py"], 3, "a"),
            "b.py": _digit_sites(texts["b.py"], 9, "b"),
            "c.py": _digit_sites(texts["c.py"], 9, "c"),
        },
        texts,
    )

    counted, exact = mutation.count_mutation_inventory(
        (
            _digit_target("c.py", 9, "c"),
            _digit_target("a.py", 3, "a"),
            _digit_target("b.py", 9, "b"),
        ),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (21, True)
    assert adapter.calls == [
        ("a.py", MAX_CANDIDATE_CEILING),
        ("b.py", MAX_CANDIDATE_CEILING),
        ("c.py", MAX_CANDIDATE_CEILING),
    ]


def test_a_discovery_fault_keeps_the_lower_bound_from_earlier_targets():
    """A fault after three real sites does not throw away the measurement,
    and it does not claim it was complete either."""
    texts = {"a.py": _digit_text(3, "a"), "b.py": _digit_text(9, "b")}
    adapter = _RecordingAdapter(
        {
            "a.py": _digit_sites(texts["a.py"], 3, "a"),
            "b.py": MutationDiscoveryError("discovery failed"),
        },
        texts,
    )

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 3, "a"), _digit_target("b.py", 9, "b")),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (3, False)


def test_a_lane_deadline_stops_counting_with_a_lower_bound():
    """Counting may spend lane time, but it may never outlive the lane: the
    deadline raises the same ``LANE_TIMEOUT`` ``AssayError`` it always does,
    the count stops, and the answer says it is only a lower bound."""
    texts = {"a.py": _digit_text(3, "a"), "b.py": _digit_text(9, "b")}
    adapter = _RecordingAdapter(
        {
            "a.py": _digit_sites(texts["a.py"], 3, "a"),
            "b.py": _digit_sites(texts["b.py"], 9, "b"),
        },
        texts,
    )
    checks: list[int] = []

    def deadline_check():
        # Each target costs two checks: one BEFORE its discovery and one after
        # it. The third check is the one preceding the SECOND target, so the
        # first target's three sites are already measured and must survive.
        checks.append(len(checks))
        if len(checks) >= 3:
            raise AssayError(
                "the lane-wide deadline expired",
                outcome=Outcome.BUDGET_EXCEEDED,
                reason_code=ReasonCode.LANE_TIMEOUT,
            )

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 3, "a"), _digit_target("b.py", 9, "b")),
        adapter=adapter,
        operators=("python:compare-swap",),
        deadline_check=deadline_check,
    )

    assert (counted, exact) == (3, False)
    assert [path for path, _ in adapter.calls] == ["a.py"]


def test_a_target_at_the_per_call_ceiling_is_only_a_lower_bound(monkeypatch):
    """B526: the ceiling is per CALL, so a target that fills it may have more
    sites it was never asked for. The monkeypatch keeps this test cheap; the
    rule it exercises does not depend on the ceiling's value."""
    monkeypatch.setattr(mutation, "MAX_CANDIDATE_CEILING", 5)
    texts = {"a.py": _digit_text(5, "a")}
    adapter = _RecordingAdapter({"a.py": _digit_sites(texts["a.py"], 5, "a")}, texts)

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 5, "a"),),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (5, False)
    assert adapter.calls == [("a.py", 5)]


# --- D: counting fails; the run still reports and still answers the same ----
#


def test_a_failed_count_falls_back_to_the_sentinel_and_says_so(
    tmp_path, monkeypatch
):
    """Counting is a DIAGNOSTIC: when it cannot measure, the record must not
    pretend the sentinel is the inventory — it reports the sentinel AND says
    the number is not exact."""
    monkeypatch.setattr(
        mutation, "count_mutation_inventory", lambda *args, **kwargs: (0, False)
    )
    targets = (_bool_target("pkg/flags.py", 1165),)
    result, events = _run_over_cap(tmp_path, targets, progress=True)

    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert result.total == 0
    ends = _end_events(events)
    assert len(ends) == 1
    assert ends[0]["candidate_total"] == 1001
    assert ends[0]["candidate_total_exact"] is False


# --- E: counting is only paid for when someone is reading ------------------


def test_no_progress_stream_means_no_counting(tmp_path, monkeypatch):
    """Counting spends lane time and nobody would see the result: without a
    progress artifact it must not happen at all."""
    def refuse(*args, **kwargs):
        raise AssertionError("counting ran without a progress stream")

    monkeypatch.setattr(mutation, "count_mutation_inventory", refuse)
    result, events = _run_over_cap(
        tmp_path, (_bool_target("pkg/flags.py", 1165),), progress=False
    )

    assert events is None
    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert result.total == 0


# --- F: the run reads its targets twice, so a one-shot iterator must survive --


def test_one_shot_target_iterator_still_yields_the_real_inventory(tmp_path):
    """``run_mutation`` now reads ``targets`` twice (the bounded collection and
    the diagnostic count). A generator handed in by a caller would be empty the
    second time, reporting 0 measured candidates — the run materializes it."""
    targets = (_bool_target("pkg/a.py", 600), _bool_target("pkg/b.py", 565))
    result, events = _run_over_cap(
        tmp_path,
        targets,
        progress=True,
        run_targets=(target for target in targets),
    )

    assert isinstance(result, Mutation)
    ends = _end_events(events)
    assert ends[0]["candidate_total"] == 1165
    assert ends[0]["candidate_total_exact"] is True


# --- G..L: B526 review findings -- re-iterable context, one-shot, zero
# --- targets, count faults and the count's own time slice.
#
# A context-aware adapter sees BOTH passes ``run_mutation`` makes over its
# context sources: the bounded collection and the over-cap count. The
# recorder below identifies each target by its own text, exactly as the
# fake adapters above do, and returns real digit spans so the collector's
# validation accepts them.


class _Replayable:
    """A re-iterable context-source stream: one fresh pass per iteration."""

    def __init__(self, entries, fail: bool = False) -> None:
        self._entries = tuple(entries)
        self._fail = fail
        self.iterations = 0
        self.first_nexts = 0

    def __iter__(self):
        self.iterations += 1
        if self._fail:
            raise AssertionError("a zero-target run read its context sources")
        for index, entry in enumerate(self._entries):
            if index == 0:
                self.first_nexts += 1
            yield entry


#: The fake adapters below answer with ``python:compare-swap`` spans, so that
#: is the operator policy the runs hand them.
_FAKE_OPERATORS = ("python:compare-swap",)


class _FrozenClock:
    """A monotonic clock that advances only when a test says so."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class _CountingContextAdapter:
    """A context-aware SQL-shaped adapter that CONSUMES the context stream
    once per pass (as a real cross-file preparer does), RECORDS the context
    object it was handed and the deadline check it was given -- the facts the
    G, H and L findings are about -- and answers with real digit spans.

    Consumption STREAMS: each entry is dropped right after the loop reads it,
    so nothing here retains a source text.
    """

    name = "counting-context"

    def __init__(self, sites: dict[str, int]) -> None:
        self._sites = sites
        self.contexts: list[object] = []
        self.preparer_checks: list[object] = []
        self.asked: list[tuple[str, int]] = []

    def prepare_mutation_context_with_sources(self, sources):
        return self._prepare(sources, None)

    def prepare_mutation_context_with_sources_bounded(
        self, sources, *, remaining
    ):
        return self._prepare(sources, remaining)

    def _prepare(self, sources, remaining):
        self.contexts.append(sources)
        self.preparer_checks.append(remaining)
        for _entry in sources:
            pass
        return object()

    def generate_mutation_sites_with_context_for_source(
        self, text, lines, *, operators, limit, context, source_identity
    ):
        return self._answer(text, limit, source_identity)

    def generate_mutation_sites_with_context_for_source_bounded(
        self,
        text,
        lines,
        *,
        operators,
        limit,
        context,
        source_identity,
        remaining,
    ):
        return self._answer(text, limit, source_identity)

    def _answer(self, text, limit, source_identity):
        self.asked.append((source_identity, limit))
        count = min(self._sites[source_identity], limit)
        return _digit_sites(text, count, source_identity)


def _sql_target(path: str, count: int) -> MutationTarget:
    return _plain_target(path, count)


def test_g_the_count_reads_the_callers_own_replayable_context(tmp_path):
    """(G) An over-cap run with a progress stream counts the inventory, and
    both passes stream the SAME re-iterable object: nothing is materialized
    into a tuple, so each pass reads the sources afresh."""
    target = _sql_target("pkg/a.sql", 1165)
    sources = _Replayable((("ctx/b.sql", "SELECT 1;\n"),))
    adapter = _CountingContextAdapter({target.path: 1165})

    result, events = _run_over_cap(
        tmp_path,
        (target,),
        progress=True,
        adapter=adapter,
        context_sources=sources,
        operators=_FAKE_OPERATORS,
    )

    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert result.total == 0
    ends = _end_events(events)
    assert len(ends) == 1
    assert ends[0]["reason"] == "over_candidate_cap"
    assert ends[0]["candidate_total"] == 1165
    assert ends[0]["candidate_total_exact"] is True

    # Two passes over the caller's own object -- never a rewritten tuple.
    # Each pass is wrapped in the collector's own source stream, so the
    # adapter sees that wrapper twice; the caller's object is what is read.
    assert len(adapter.contexts) == 2
    assert sources.iterations == 2


def test_h_the_run_streams_context_sources_instead_of_holding_them(
    tmp_path,
):
    """(H) B153's memory rule holds at the ``run_mutation`` seam: the run
    hands the caller's context stream straight to the collector, and drops
    each source's text before reading the next. A tuple conversion in
    ``run_mutation`` keeps every text alive and fails here."""

    class TrackedText(str):
        released: list[bytes] = []

        def __del__(self):
            type(self).released.append(self.encode("utf-8"))

    first_bytes = b"SELECT 'first';\n"
    target = _sql_target("pkg/a.sql", 1001)
    adapter = _CountingContextAdapter({target.path: 1001})
    observed: list[bool] = []

    def observe(sources, *, remaining=None):
        # The preparer receives the run's own stream: read the first source,
        # drop it, read the second, and collect while the first text is
        # unreachable. Holding it would be the B153 memory failure.
        _first_path, first_text = next(sources)
        first = first_text.encode("utf-8")
        del first_text
        _second_path, _second_text = next(sources)
        gc.collect()
        observed.append(first in TrackedText.released)
        for _entry in sources:
            pass
        return object()

    adapter.prepare_mutation_context_with_sources = observe  # type: ignore[method-assign]
    adapter.prepare_mutation_context_with_sources_bounded = observe  # type: ignore[method-assign]

    def sources():
        yield ("ctx/first.sql", TrackedText(first_bytes.decode("utf-8")))
        yield ("ctx/second.sql", TrackedText("SELECT 'second';\n"))

    result, events = _run_over_cap(
        tmp_path,
        (target,),
        progress=False,
        adapter=adapter,
        context_sources=sources(),
        operators=_FAKE_OPERATORS,
    )

    assert events is None
    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert observed == [True]


def test_h2_the_collector_is_handed_the_callers_own_object(tmp_path, monkeypatch):
    """(H, fallback) The object ``run_mutation`` hands to
    ``collect_mutation_sites`` is the caller's own context object -- identity,
    not merely equal contents."""
    seen: list[object] = []
    real = mutation.collect_mutation_sites

    def record(targets, **kwargs):
        seen.append(kwargs["context_sources"])
        return real(targets, **kwargs)

    monkeypatch.setattr(mutation, "collect_mutation_sites", record)
    target = _sql_target("pkg/a.sql", 1001)
    sources = _Replayable((("ctx/b.sql", "SELECT 1;\n"),))

    _run_over_cap(
        tmp_path,
        (target,),
        progress=False,
        adapter=_CountingContextAdapter({target.path: 1001}),
        context_sources=sources,
        operators=_FAKE_OPERATORS,
    )

    assert seen == [sources]


def test_i_zero_targets_never_read_the_context(tmp_path):
    """(I) ``collect_mutation_sites`` answers the no-candidate result before
    touching context, so a zero-target run must not read the source tree at
    all -- otherwise a bad non-target ``.sql`` file turns NO_MUTANTS into
    ERROR/UNREADABLE_ARTIFACT."""
    def explode(*_args, **_kwargs):
        raise AssertionError("a zero-target run read its context sources")

    sources = _Replayable((("ctx/boom.sql", "SELECT 1;\n"),), fail=True)

    class _ExplodingAdapter(_CountingContextAdapter):
        prepare_mutation_context_with_sources = explode
        prepare_mutation_context_with_sources_bounded = explode

    result, events = _run_over_cap(
        tmp_path,
        (_sql_target("pkg/a.sql", 1001),),
        progress=False,
        adapter=_ExplodingAdapter({}),
        run_targets=(),
        context_sources=sources,
        operators=_FAKE_OPERATORS,
    )

    assert sources.iterations == 0
    assert sources.first_nexts == 0
    assert events is None
    assert isinstance(result, Mutation)
    assert result.candidate_count == 0
    assert result.total == 0
    assert result.candidate_ids == ()


def test_j_one_shot_context_over_the_cap_with_progress(tmp_path, monkeypatch):
    """(J) A one-shot context iterator over the cap with a progress stream:
    no count runs, the ``end`` record still fires with the sentinel and
    ``candidate_total_exact is False``, and the result is the usual
    sentinel ``Mutation``."""

    def refuse(*args, **kwargs):
        raise AssertionError("a one-shot context was counted")

    monkeypatch.setattr(mutation, "count_mutation_inventory", refuse)
    target = _sql_target("pkg/a.sql", 1165)

    def sources():
        yield ("ctx/a.sql", "SELECT 1;\n")

    result, events = _run_over_cap(
        tmp_path,
        (target,),
        progress=True,
        adapter=_CountingContextAdapter({target.path: 1165}),
        context_sources=sources(),
        operators=_FAKE_OPERATORS,
    )

    assert isinstance(result, Mutation)
    assert result.candidate_count == 1001
    assert result.total == 0
    ends = _end_events(events)
    assert len(ends) == 1
    assert ends[0]["reason"] == "over_candidate_cap"
    assert ends[0]["candidate_total"] == 1001
    assert ends[0]["candidate_total_exact"] is False


def test_k_a_non_assay_fault_in_the_count_is_a_lower_bound():
    """(K) A diagnostic never decides a run: a ``RecursionError`` (or any
    other non-``AssayError`` fault) from the second file keeps the first
    file's measurement and reports it as a lower bound."""
    texts = {"a.py": _digit_text(3, "a"), "b.py": _digit_text(9, "b")}
    adapter = _RecordingAdapter(
        {
            "a.py": _digit_sites(texts["a.py"], 3, "a"),
            "b.py": RecursionError("adapter blew its stack"),
        },
        texts,
    )

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 3, "a"), _digit_target("b.py", 9, "b")),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (3, False)


def test_k2_unsupported_mid_stream_is_a_lower_bound():
    """(K) ``UNSUPPORTED`` from the FIRST file is a lower bound, not a crash
    or a wrong exact answer: the count stops and says nothing was measured."""
    texts = {"a.py": _digit_text(3, "a")}
    adapter = _RecordingAdapter(
        {"a.py": mutation.UNSUPPORTED},
        texts,
    )

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 3, "a"),),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (0, False)
    assert adapter.calls == [("a.py", MAX_CANDIDATE_CEILING)]


def test_k3_a_later_unsupported_answer_is_a_lower_bound_too():
    """(K) A LATER ``UNSUPPORTED`` answer contradicts the first file's
    supported one, so discovery raises; the count still reports the first
    file's measurement as a lower bound."""
    texts = {"a.py": _digit_text(3, "a"), "b.py": _digit_text(9, "b")}
    adapter = _RecordingAdapter(
        {
            "a.py": _digit_sites(texts["a.py"], 3, "a"),
            "b.py": mutation.UNSUPPORTED,
        },
        texts,
    )

    counted, exact = mutation.count_mutation_inventory(
        (_digit_target("a.py", 3, "a"), _digit_target("b.py", 9, "b")),
        adapter=adapter,
        operators=("python:compare-swap",),
    )

    assert (counted, exact) == (3, False)


# --- L: the count's own time slice ------------------------------------------


def _captured_count(monkeypatch):
    """Run the REAL count, recording the arguments ``run_mutation`` handed it."""
    captured: dict[str, object] = {}
    real = mutation.count_mutation_inventory

    def capture(targets, **kwargs):
        captured.update(kwargs)
        return real(targets, **kwargs)

    monkeypatch.setattr(mutation, "count_mutation_inventory", capture)
    return captured


def _counting_adapter(target: MutationTarget, count: int) -> _RecordingAdapter:
    """A plain-text adapter answering *count* real digit sites for *target*."""
    return _RecordingAdapter(
        {target.path: _digit_sites(target.text, count, target.path)},
        {target.path: target.text},
    )


def test_l_the_count_is_bounded_to_a_tenth_of_the_lane_time(tmp_path, monkeypatch):
    """(L) The over-cap count gets a deadline check tightened to a tenth of
    the lane time that is left, so a slow diagnostic cannot spend the time
    R3 still needs. The check ``run_mutation`` passes is that tightened one,
    and the lane deadline itself is still unexpired."""
    clock = _FrozenClock(1000.0)
    deadline = LaneDeadline(
        expires_at=1100.0,
        monotonic=clock,
        honors_termination=False,
    )
    captured = _captured_count(monkeypatch)
    target = _plain_target("pkg/a.py", 1001)

    result, _events = _run_over_cap(
        tmp_path,
        (target,),
        progress=True,
        adapter=_counting_adapter(target, 1001),
        deadline=deadline,
        operators=("python:compare-swap",),
    )

    assert isinstance(result, Mutation)
    check = captured["deadline_check"]
    assert check is not None
    # min(60, 0.1 * 100.0) == 10.0 seconds of the lane's 100.
    clock.now = 1000.0 + 9.0
    assert check() > 0.0
    clock.now = 1000.0 + 11.0
    with pytest.raises(AssayError) as caught:
        check()
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert deadline.remaining() > 0.0


def test_l2_an_unbounded_lane_still_caps_the_count_at_sixty_seconds(
    tmp_path, monkeypatch
):
    """(L) An unbounded lane (``expires_at = inf``) gets the fixed ceiling,
    never ``inf`` -- the diagnostic has its own bound even when the lane has
    none."""
    clock = _FrozenClock(1000.0)
    deadline = LaneDeadline(
        expires_at=math.inf,
        monotonic=clock,
        honors_termination=False,
    )
    captured = _captured_count(monkeypatch)
    target = _plain_target("pkg/a.py", 1001)

    result, _events = _run_over_cap(
        tmp_path,
        (target,),
        progress=True,
        adapter=_counting_adapter(target, 1001),
        deadline=deadline,
        operators=("python:compare-swap",),
    )

    assert isinstance(result, Mutation)
    check = captured["deadline_check"]
    assert check is not None
    clock.now = 1000.0 + 59.0
    assert check() > 0.0
    clock.now = 1000.0 + 61.0
    with pytest.raises(AssayError) as caught:
        check()
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert deadline.remaining() == math.inf


# --- N: the deadline check's own three shapes ---------------------------------


def test_n_no_deadline_means_no_count_deadline_check():
    """(B526) A caller with no lane deadline hands the count no check at all,
    rather than inventing one: there is no clock to derive a slice from."""
    assert mutation._inventory_deadline_check(None) is None


def test_n2_an_already_expired_lane_answers_its_own_check():
    """(B526) A lane that is ALREADY out of time still gets a check -- the
    lane's own ``remaining``, which raises -- instead of a ValueError out of
    ``tightened`` (it refuses a non-positive bound)."""
    clock = _FrozenClock(1000.0)
    deadline = LaneDeadline(
        expires_at=1000.0,
        monotonic=clock,
        honors_termination=False,
    )

    check = mutation._inventory_deadline_check(deadline)

    assert check is not None
    with pytest.raises(AssayError) as caught:
        check()
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT


# --- O: coverage controls for the guarded code the review run found ----------


def test_o_a_first_file_unsupported_answer_ends_the_discovery_stream():
    """(B526) Coverage control: both consumers stop at the first
    ``UNSUPPORTED`` yield, so nothing resumes that generator -- this exhausts
    it explicitly and proves it yields exactly one item."""
    texts = {"a.py": _digit_text(3, "a"), "b.py": _digit_text(9, "b")}
    adapter = _RecordingAdapter(
        {"a.py": mutation.UNSUPPORTED, "b.py": mutation.UNSUPPORTED},
        texts,
    )
    visited = list(
        mutation._discovered_sites(
            (_digit_target("a.py", 3, "a"), _digit_target("b.py", 9, "b")),
            adapter=adapter,
            operators=("python:compare-swap",),
            context_sources=None,
            deadline_check=None,
            capacity=lambda: MAX_CANDIDATE_CEILING,
        )
    )

    assert len(visited) == 1
    assert visited[0][1] == mutation.UNSUPPORTED
    assert adapter.calls == [("a.py", MAX_CANDIDATE_CEILING)]


def test_o2_an_empty_operator_tuple_is_refused():
    """(B526) Coverage control: the count refuses an empty operator request
    BEFORE any discovery, by the ValueError its docstring keeps."""
    with pytest.raises(ValueError) as caught:
        mutation.count_mutation_inventory(
            (_digit_target("a.py", 3, "a"),),
            adapter=_RecordingAdapter({"a.py": mutation.UNSUPPORTED}, {}),
            operators=(),
        )
    assert "non-empty tuple" in str(caught.value)
