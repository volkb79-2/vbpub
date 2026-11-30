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

import json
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
from assay.runner import execute_command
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


def _run_over_cap(
    tmp_path,
    targets,
    *,
    progress: bool,
    max_mutants: int = 1000,
    run_targets=None,
):
    """One direct over-cap ``run_mutation`` call, returning ``(result, events)``.

    The process runner answers ONLY the baseline, in the repository path: any
    other ``cwd`` is a mutant actually running, which must never happen over
    the cap. ``events`` is ``None`` when no progress artifact was requested.
    *run_targets* is what is handed to ``run_mutation`` -- the same targets as
    a one-shot iterator, for the test that proves the run materializes them.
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
            deadline=make_deadline(),
            targets=targets if run_targets is None else run_targets,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=max_mutants,
            operators=_OPERATORS,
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


def _digit_sites(text: str, count: int, tag: str) -> tuple[MutationSite, ...]:
    """*count* real digit spans of *text*, one per line, identity-ordered.

    The replacement must never be a no-op (``_validate_sites`` refuses one),
    so it is chosen against the digits actually at the span.
    """

    sites: list[MutationSite] = []
    offset = 0
    for index in range(count):
        start = offset + len(f"v{index}_{tag} = ")
        end = start + len(str(index))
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
