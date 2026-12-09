"""B115 queue mechanics and B157's public serial-R2 boundary.

The executor implementation remains covered with injected worker counts so
its ordering, draining, and resume invariants stay tested. Product callers use
``run_mutation``, which refuses ``jobs > 1`` because candidate cgroup event
windows cannot overlap safely.

The executor boundary assertions use the private implementation entry point;
the separate public-entry test proves multi-worker native R2 is refused
before executor construction. There are no elapsed-time comparisons in this
module (AUTHORING.md §3b.A).
"""

from __future__ import annotations

from conftest import (
    completed_process,
    process_tree_evidence_dict,
    timeout_expired,
)

import json
import os
import signal
import stat
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest
from conftest import GitRepo, make_deadline, make_lane, make_plan, prepared_snapshot

from assay.adapters.python import PythonAdapter
from assay import isolation as isolation_module, liveness
from assay import mutation as mutation_module, runner as runner_module
from assay import mutation_store
from assay import _window_host
from assay.errors import AssayError, LaneConfigError, Outcome, ReasonCode
from assay.process_tree import ProcessTreeError
from assay.mutation import MutationTarget, candidate_id, collect_mutation_sites, run_mutation
from assay.resource_limits import ResourceLimitCounters
from assay.runner import execute_command

#: Five independent mutable sites (one per line -- each an unrelated
#: `Constant(bool)`), deliberately MORE than any `jobs` value used below,
#: so "receives max_workers=jobs" and "receives max_workers=mutant-count"
#: are two DIFFERENT, distinguishable numbers.
_TEXT = (
    "def flags():\n"
    "    a = True\n"
    "    b = True\n"
    "    c = True\n"
    "    d = True\n"
    "    e = True\n"
    "    return a, b, c, d, e\n"
)
_TARGETS = (
    MutationTarget(path="pkg/flags.py", text=_TEXT, lines=frozenset({2, 3, 4, 5, 6})),
)
_TEXT3 = (
    "def flags():\n"
    "    a = True\n"
    "    b = True\n"
    "    c = True\n"
    "    return a, b, c\n"
)
_TARGETS3 = (
    MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2, 3, 4})),
)
_TARGET_A = (
    MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
)
_TEXT5 = _TEXT
_TARGETS5 = _TARGETS


@pytest.fixture(autouse=True)
def _resource_counters_are_faked_for_executor_unit_tests(monkeypatch):
    """Keep executor mechanics independent of the host's cgroup namespace."""
    counters = ResourceLimitCounters(
        pids_max=0,
        memory_oom=0,
        memory_max=0,
        memory_oom_kill=0,
        memory_oom_group_kill=0,
    )
    monkeypatch.setattr(
        mutation_module, "_read_candidate_resource_counters", lambda: counters
    )
    monkeypatch.setattr(
        mutation_module,
        "_read_candidate_resource_counters_during_campaign",
        lambda: (counters, None),
    )
    # These scheduler tests model the PR1a host seam with a parent-side fake.
    # The suite's real host-process contract has separate subprocess tests;
    # no monkeypatch crosses that process boundary here.
    monkeypatch.setattr(
        isolation_module.SnapshotRepository,
        "cheap_clone",
        property(lambda _prepared: True),
    )
    monkeypatch.setattr(_window_host, "can_host", lambda *_args: True)
    monkeypatch.setattr(
        _window_host,
        "run_window",
        lambda plan, *, cwd, timeout, process_runner, clock, profile=None: runner_module.execute_plan(
            plan,
            cwd=cwd,
            timeout=timeout,
            process_runner=process_runner,
            clock=clock,
        ),
    )


def _always_pass(argv, *, env, cwd, timeout):
    return completed_process(list(argv), returncode=0, stdout="", stderr="")


class _RecordingExecutor:
    """Wraps a REAL ``ThreadPoolExecutor`` and records every ``submit``
    call -- proves "every mutant is submitted through the executor"
    directly, rather than inferring it from the final result shape."""

    def __init__(self, jobs: int) -> None:
        self.jobs = jobs
        self.submitted = 0
        self._real = ThreadPoolExecutor(max_workers=jobs)

    def __enter__(self) -> "_RecordingExecutor":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return self._real.__exit__(exc_type, exc_val, exc_tb)

    def submit(self, fn, *args):
        self.submitted += 1
        return self._real.submit(fn, *args)


def _seed_repo(tmp_path: Path, name: str, text: str = _TEXT) -> GitRepo:
    repo = GitRepo(path=tmp_path / name)
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write("pkg/flags.py", text)
    repo.commit_all("add flags")
    return repo


def _run_with_recording_factory(tmp_path: Path, jobs: int):
    lane = make_lane(argv=("pytest", "-q"))
    seen: list[_RecordingExecutor] = []
    repo = _seed_repo(tmp_path, "repo")
    scratch_root = tmp_path / "scratch"
    scratch_root.mkdir()

    def factory(requested_jobs: int) -> _RecordingExecutor:
        executor = _RecordingExecutor(requested_jobs)
        seen.append(executor)
        return executor

    baseline = execute_command(lane, cwd=repo.path, process_runner=_always_pass)
    plan = make_plan(lane)
    deadline = make_deadline()
    with prepared_snapshot(repo, scratch_root=scratch_root) as prepared:
        mutation = mutation_module._run_mutation_impl(
            baseline=baseline,
            prepared=prepared,
            plan=plan,
            deadline=deadline,
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=jobs,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=_always_pass,
            clock=lambda: datetime.now(timezone.utc),
            executor_factory=factory,
        )
    assert baseline.outcome is Outcome.PASS
    assert mutation is not None
    return mutation, seen


# --- the factory receives EXACTLY jobs, never the mutant count -------------


def test_the_executor_factory_receives_exactly_jobs_not_mutant_count(tmp_path: Path):
    mutation, seen = _run_with_recording_factory(tmp_path, jobs=2)

    assert mutation.total == 5, "the fixture must generate MORE mutants than jobs"
    assert len(seen) == 1, "the executor is constructed exactly once per run"
    assert seen[0].jobs == 2
    assert seen[0].jobs != mutation.total


def test_a_different_jobs_value_is_reflected_exactly(tmp_path: Path):
    mutation, seen = _run_with_recording_factory(tmp_path, jobs=4)

    assert seen[0].jobs == 4
    assert seen[0].jobs != mutation.total


# --- every mutant is submitted through the returned executor ---------------


def test_every_mutant_is_submitted_through_the_returned_executor(tmp_path: Path):
    mutation, seen = _run_with_recording_factory(tmp_path, jobs=2)

    assert seen[0].submitted == mutation.total == 5


# --- no mutants, no executor construction at all ----------------------------


def test_the_executor_is_never_constructed_when_there_are_no_mutants(tmp_path: Path):
    lane = make_lane(argv=("pytest", "-q"))
    seen: list[int] = []
    repo = _seed_repo(tmp_path, "repo")
    scratch_root = tmp_path / "scratch"
    scratch_root.mkdir()

    def factory(jobs: int):
        seen.append(jobs)
        raise AssertionError("the executor must never be constructed for zero mutants")

    baseline = execute_command(lane, cwd=repo.path, process_runner=_always_pass)
    plan = make_plan(lane)
    deadline = make_deadline()
    with prepared_snapshot(repo, scratch_root=scratch_root) as prepared:
        mutation = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=plan,
            deadline=deadline,
            targets=(),  # nothing to mutate
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=_always_pass,
            clock=lambda: datetime.now(timezone.utc),
            executor_factory=factory,
        )

    assert baseline.outcome is Outcome.PASS
    assert mutation is not None
    assert mutation.total == 0
    assert seen == []


# --- jobs=1 and jobs=3 render IDENTICAL ordered records ---------------------


def test_jobs_1_and_jobs_3_produce_identical_ordered_records(tmp_path: Path):
    """The private queue implementation keeps result identity stable."""
    lane = make_lane(argv=("pytest", "-q"))

    def run(jobs: int):
        repo = _seed_repo(tmp_path, f"repo-{jobs}")
        scratch_root = tmp_path / f"scratch-{jobs}"
        scratch_root.mkdir()
        baseline = execute_command(lane, cwd=repo.path, process_runner=_always_pass)
        plan = make_plan(lane)
        deadline = make_deadline()
        with prepared_snapshot(repo, scratch_root=scratch_root) as prepared:
            mutation = mutation_module._run_mutation_impl(
                baseline=baseline,
                prepared=prepared,
                plan=plan,
                deadline=deadline,
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=jobs,
                max_mutants=50,
                operators=("python:bool-const-flip",),
                process_runner=_always_pass,
                clock=lambda: datetime.now(timezone.utc),
            )
        assert baseline.outcome is Outcome.PASS
        return mutation

    serial = run(1)
    parallel = run(3)

    assert serial.to_dict() == parallel.to_dict()


def test_public_run_mutation_refuses_parallel_without_cheap_clone():
    factory_calls = []

    with pytest.raises(LaneConfigError, match="cheap_clone"):
        run_mutation(
            baseline=None,
            prepared=None,
            plan=None,
            deadline=None,
            targets=(),
            adapter=PythonAdapter(),
            jobs=2,
            max_mutants=1,
            operators=(),
            process_runner=None,
            clock=None,
            executor_factory=lambda jobs: factory_calls.append(jobs),
        )

    assert factory_calls == []


def test_parallel_run_mutation_refuses_when_the_window_host_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(_window_host, "can_host", lambda *_args: False)
    repo = _seed_repo(tmp_path, "parallel-host-unavailable")
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=_always_pass)
    scratch_root = tmp_path / "parallel-host-unavailable-scratch"
    scratch_root.mkdir()
    plan = make_plan(lane)
    factory_calls = []

    with prepared_snapshot(repo, scratch_root=scratch_root) as prepared:
        with pytest.raises(LaneConfigError, match="isolated PR1a window host"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=plan,
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=2,
                max_mutants=50,
                operators=("python:bool-const-flip",),
                process_runner=_always_pass,
                clock=lambda: datetime.now(timezone.utc),
                executor_factory=lambda jobs: factory_calls.append(jobs),
            )

    assert factory_calls == []


# --- jobs is validated BEFORE the executor boundary (P18 work item 5) ------


def test_jobs_zero_is_rejected_before_the_executor_boundary(tmp_path: Path):
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=tmp_path, process_runner=_always_pass)

    def factory(jobs: int):
        raise AssertionError("the executor must never be constructed for jobs=0")

    with pytest.raises(ValueError, match="jobs must be >= 1"):
        run_mutation(
            baseline=baseline,
            prepared=None,
            plan=None,
            deadline=None,
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=0,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=_always_pass,
            clock=lambda: datetime.now(timezone.utc),
            executor_factory=factory,
        )


@pytest.mark.parametrize("bad_jobs", [True, False, "2", 1.5, None])
def test_a_non_integer_jobs_is_rejected(tmp_path: Path, bad_jobs):
    """``True``/``False`` are rejected too: ``bool`` is a subclass of
    ``int`` in Python, so a naive ``isinstance(jobs, int)`` check alone
    would silently accept ``jobs = true`` as ``1`` worker."""
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=tmp_path, process_runner=_always_pass)

    with pytest.raises(ValueError, match="jobs must be an integer"):
        run_mutation(
            baseline=baseline,
            prepared=None,
            plan=None,
            deadline=None,
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=bad_jobs,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=_always_pass,
            clock=lambda: datetime.now(timezone.utc),
        )


def test_jobs_validated_even_when_the_baseline_never_passed(tmp_path: Path):
    """Validation happens BEFORE the baseline check too -- a caller
    passing a bad ``jobs`` gets the same mechanical failure regardless of
    whether the baseline it also supplied would have short-circuited
    first."""
    from assay.errors import ReasonCode
    from assay.runner import CommandPlan, CommandResult
    from pathlib import PurePosixPath

    baseline = CommandResult(
        plan=CommandPlan(
            argv_declared=("pytest", "-q"),
            argv_appended=(),
            argv_effective=("pytest", "-q"),
            env_declared={},
            env_effective={},
            env_passthrough=(),
            allow_argv_append=False,
            budget_seconds=60.0,
            project_prefix=PurePosixPath("."),
        ),
        outcome=Outcome.FAIL,
        reason_code=ReasonCode.COMMAND_FAILED,
        returncode=1,
        started="2026-08-08T00:00:00+00:00",
        ended="2026-08-08T00:00:01+00:00",
    )

    with pytest.raises(ValueError, match="jobs must be >= 1"):
        run_mutation(
            baseline=baseline,
            prepared=None,
            plan=None,
            deadline=None,
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=-1,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=_always_pass,
            clock=lambda: datetime.now(timezone.utc),
        )


def _candidate_names(targets):
    jobs = collect_mutation_sites(
        targets,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert jobs != "UNSUPPORTED"
    return tuple("abcde"[job.site.lineno - 2] for job in jobs)


def _decide5(repo_path: Path, behaviours):
    """Return a content-keyed ProcessRunner for the five independent sites."""
    del repo_path

    def process_runner(argv, *, env, cwd, timeout):
        del env, timeout
        source = (cwd / "pkg/flags.py").read_text(encoding="utf-8")
        changed = [
            name
            for name in "abcde"
            if f"{name} = False" in source
        ]
        if not changed:
            return completed_process(list(argv), 0, "", "")
        assert len(changed) == 1, f"expected one mutated site, found {changed}"
        action = behaviours.get(changed[0])
        if action is not None:
            return action(argv, cwd)
        # Default: the suite fails, so the mutant is killed.
        return completed_process(list(argv), 1, "", "")

    return process_runner


def _run_queue_case(
    tmp_path: Path,
    monkeypatch,
    *,
    name: str,
    targets,
    text: str,
    jobs: int,
    process_runner,
    repo: GitRepo | None = None,
    state_root: Path | None = None,
    resume: bool = False,
    shard_index: int | None = None,
    shard_count: int | None = None,
    progress_events: list[dict] | None = None,
    executor_factory=None,
    expected_plan_sha256: str | None = None,
    campaign_deadline_sha256: str | None = None,
    budget_per_candidate_seconds: float | None = None,
    equivalence_artifact: str | None = None,
    baseline_equivalence: bytes | None = None,
    resource_counter_reader=None,
    deadline=None,
    liveness_watch_armed: bool = False,
    liveness_per_test_baseline_s=None,
    state_root_guard=None,
    state_root_fd=None,
    return_repo: bool = False,
):
    # Queue tests prove ordering and submission behavior; resource-limit
    # semantics have their own cgroup-bound integration tests and lane gate.
    counters = ResourceLimitCounters(
        pids_max=0,
        memory_oom=0,
        memory_max=0,
        memory_oom_kill=0,
        memory_oom_group_kill=0,
    )
    monkeypatch.setattr(
        mutation_module,
        "_read_candidate_resource_counters",
        (
            (lambda: counters)
            if resource_counter_reader is None
            else resource_counter_reader
        ),
    )
    def read_during_campaign():
        if resource_counter_reader is None:
            return counters, None
        try:
            return resource_counter_reader(), None
        except AssayError as exc:
            return None, str(exc)

    monkeypatch.setattr(
        mutation_module,
        "_read_candidate_resource_counters_during_campaign",
        read_during_campaign,
    )
    repo = _seed_repo(tmp_path, name, text) if repo is None else repo
    scratch_root = tmp_path / f"{name}-scratch"
    scratch_root.mkdir()
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=_always_pass)
    plan = make_plan(lane)
    deadline = make_deadline() if deadline is None else deadline
    progress_stream = None
    if progress_events is not None:
        progress_stream = mutation_module.ProgressStream(
            lambda event: progress_events.append(dict(event)),
            clock=lambda: datetime.now(timezone.utc),
        )
    with prepared_snapshot(repo, scratch_root=scratch_root) as prepared:
        result = mutation_module._run_mutation_impl(
            baseline=baseline,
            prepared=prepared,
            plan=plan,
            deadline=deadline,
            targets=targets,
            adapter=PythonAdapter(),
            jobs=jobs,
            max_mutants=50,
            operators=("python:bool-const-flip",),
            process_runner=process_runner,
            clock=lambda: datetime.now(timezone.utc),
            executor_factory=executor_factory or mutation_module._default_executor_factory,
            state_root=state_root,
            state_root_fd=state_root_fd,
            state_root_guard=state_root_guard,
            resume=resume,
            expected_plan_sha256=expected_plan_sha256,
            campaign_deadline_sha256=campaign_deadline_sha256,
            shard_index=shard_index,
            shard_count=shard_count,
            progress_stream=progress_stream,
            liveness_watch_armed=liveness_watch_armed,
            liveness_per_test_baseline_s=(
                {}
                if liveness_per_test_baseline_s is None
                else liveness_per_test_baseline_s
            ),
            budget_per_candidate_seconds=budget_per_candidate_seconds,
            equivalence_artifact=equivalence_artifact,
            baseline_equivalence=baseline_equivalence,
        )
    assert baseline.outcome is Outcome.PASS
    assert result is not None
    return (result, repo) if return_repo else result


@pytest.mark.parametrize(
    ("terminal_kind", "expected_bucket"),
    [
        pytest.param("fail", "killed", id="killed"),
        pytest.param("pass", "survived", id="survived"),
        pytest.param("signal", "crashed", id="crashed"),
        pytest.param("budget", "budget_exceeded", id="budget-exceeded"),
        pytest.param("hung", "hung", id="hung"),
    ],
)
def test_parallel_window_scheduler_matches_serial_bucket_and_identity(
    tmp_path, monkeypatch, terminal_kind, expected_bucket
):
    def action(argv, _cwd):
        if terminal_kind == "fail":
            return completed_process(list(argv), 1, "", "")
        if terminal_kind == "pass":
            return completed_process(list(argv), 0, "", "")
        if terminal_kind == "signal":
            return _signaled_process(argv, signal.SIGKILL)
        if terminal_kind == "budget":
            raise timeout_expired(list(argv), timeout=1.0, output=b"")
        _raise_candidate_hung(argv, timeout=1.0)

    def run(jobs: int):
        events: list[dict] = []
        result = _run_queue_case(
            tmp_path,
            monkeypatch,
            name=f"window-{terminal_kind}-{jobs}",
            targets=_TARGET_A,
            text=_TEXT3,
            jobs=jobs,
            process_runner=_decide5(tmp_path, {"a": action}),
            progress_events=events,
        )
        candidate_events = [event for event in events if event.get("event") == "candidate"]
        expected_event_indices = [] if expected_bucket == "budget_exceeded" else [0]
        assert [event["candidate_index"] for event in candidate_events] == expected_event_indices
        assert all(0 <= event["worker_index"] < jobs for event in candidate_events)
        assert len(getattr(result, expected_bucket)) == 1
        return result

    serial = run(1)
    parallel = run(3)

    assert serial.to_dict() == parallel.to_dict()


def test_resume_reuses_state_across_different_jobs_values(tmp_path, monkeypatch):
    state_root = tmp_path / "jobs-resume-state"
    repo = _seed_repo(tmp_path, "jobs-resume-repo", _TEXT3)
    first, _repo = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="jobs-resume-first",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {}),
        repo=repo,
        state_root=state_root,
        resume=True,
        return_repo=True,
    )

    def must_reuse(argv, cwd):
        raise AssertionError("resume should reuse matching candidate state")

    events: list[dict] = []
    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="jobs-resume-second",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=3,
        process_runner=_decide5(tmp_path, dict.fromkeys("abc", must_reuse)),
        repo=repo,
        state_root=state_root,
        resume=True,
        progress_events=events,
    )

    assert resumed.to_dict() == first.to_dict()
    resume = [event for event in events if event.get("event") == "resume"]
    assert len(resume) == 1
    assert resume[0]["resumed_total"] == 3
    assert not any(event.get("event") == "candidate" for event in events)


def test_after_counter_failure_does_not_hide_process_tree_cleanup_failure(
    tmp_path, monkeypatch
):
    zero = ResourceLimitCounters(
        pids_max=0,
        memory_oom=0,
        memory_max=0,
        memory_oom_kill=0,
        memory_oom_group_kill=0,
    )
    reads = 0

    def counters():
        nonlocal reads
        reads += 1
        if reads == 3:  # preflight, before candidate, then failed after-read
            # The patched reader stands in for mutation's own wrapper, which
            # converts the observer error into the lane-level AssayError.
            raise AssayError(
                "observer disappeared",
                outcome=Outcome.NO_MEASUREMENT,
                reason_code=ReasonCode.CGROUP_OBSERVATION_UNAVAILABLE,
            )
        return zero

    real_execute_plan = runner_module.execute_plan
    plan_calls = 0

    def fail_to_prove_cleanup(*args, **kwargs):
        # The first call is _run_queue_case's own R0 baseline (the helper runs
        # it through execute_command); only candidate executions lose proof.
        nonlocal plan_calls
        plan_calls += 1
        if plan_calls == 1:
            return real_execute_plan(*args, **kwargs)
        raise ProcessTreeError("the command window is not empty")

    monkeypatch.setattr(runner_module, "execute_plan", fail_to_prove_cleanup)
    with pytest.raises(AssayError, match="process-tree cleanup") as failure:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="observer-and-process-tree-failure",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_always_pass,
            resource_counter_reader=counters,
        )

    assert failure.value.outcome is Outcome.ERROR
    assert failure.value.reason_code is ReasonCode.EXEC_FAILED
    assert reads == 3


def test_campaign_plan_mismatch_refuses_before_executor_or_candidate_state(
    tmp_path, monkeypatch
):
    state_root = tmp_path / "campaign-plan-state"
    executor_calls: list[int] = []

    def factory(jobs):
        executor_calls.append(jobs)
        raise AssertionError("a mismatched campaign plan must not launch candidates")

    with pytest.raises(mutation_module.CampaignPlanMismatchError, match="full mutation plan"):
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="campaign-plan-mismatch",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=2,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            executor_factory=factory,
            expected_plan_sha256="f" * 64,
            campaign_deadline_sha256="a" * 64,
        )

    assert executor_calls == []
    assert list(state_root.glob("*.json")) == []


def test_candidate_state_record_is_bound_to_campaign_deadline_bytes(
    tmp_path, monkeypatch
):
    jobs = collect_mutation_sites(
        _TARGETS3,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert jobs != "UNSUPPORTED"
    plan_digest = mutation_module.plan_sha256([candidate_id(job) for job in jobs])
    deadline_digest = "a" * 64
    state_root = tmp_path / "campaign-state"

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="campaign-state-binding",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=2,
        process_runner=_decide5(tmp_path, {}),
        state_root=state_root,
        expected_plan_sha256=plan_digest,
        campaign_deadline_sha256=deadline_digest,
    )

    assert result.total == 3
    records = [json.loads(path.read_text(encoding="utf-8")) for path in state_root.glob("*.json")]
    assert len(records) == 3
    assert {record["campaign_deadline_sha256"] for record in records} == {deadline_digest}


def test_resume_reexecutes_state_bound_to_different_campaign_deadline_bytes(
    tmp_path, monkeypatch
):
    repo = _seed_repo(tmp_path, "campaign-resume-binding", _TEXT3)
    state_root = tmp_path / "campaign-resume-state"
    jobs = collect_mutation_sites(
        _TARGETS3,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert jobs != "UNSUPPORTED"
    plan_digest = mutation_module.plan_sha256([candidate_id(job) for job in jobs])
    first_digest = "a" * 64
    second_digest = "b" * 64
    first, _ = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="campaign-resume-binding-first",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=2,
        process_runner=_decide5(tmp_path, {}),
        repo=repo,
        state_root=state_root,
        expected_plan_sha256=plan_digest,
        campaign_deadline_sha256=first_digest,
        return_repo=True,
    )
    assert first.total == 3

    calls: list[str] = []

    def pass_candidate(argv, cwd):
        calls.append(Path(cwd).name)
        return completed_process(list(argv), 0, "", "")

    progress_events: list[dict] = []
    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="campaign-resume-binding-second",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=2,
        process_runner=_decide5(
            tmp_path,
            dict.fromkeys(_candidate_names(_TARGETS3), pass_candidate),
        ),
        repo=repo,
        state_root=state_root,
        resume=True,
        expected_plan_sha256=plan_digest,
        campaign_deadline_sha256=second_digest,
        progress_events=progress_events,
    )

    assert resumed.total == 3
    assert len(calls) == 3
    resume_events = [event for event in progress_events if event.get("event") == "resume"]
    assert len(resume_events) == 1
    assert resume_events[0]["rejected_total"] == 3
    records = [json.loads(path.read_text(encoding="utf-8")) for path in state_root.glob("*.json")]
    assert {record["campaign_deadline_sha256"] for record in records} == {second_digest}


def test_lane_bound_timeout_closes_reservation_and_reexecutes_on_resume(
    tmp_path, monkeypatch
):
    repo = _seed_repo(tmp_path, "campaign-lane-timeout", _TEXT3)
    state_root = tmp_path / "campaign-lane-timeout-state"
    candidate_calls: list[str] = []

    def timeout_candidate(argv, cwd):
        candidate_calls.append(Path(cwd).name)
        raise timeout_expired(list(argv), timeout=60.0, output=b"partial")

    class Reservation:
        def __init__(self):
            self.closes = 0

        def close(self):
            self.closes += 1

    reservations: list[Reservation] = []

    def arm(*_args, **_kwargs):
        reservation = Reservation()
        reservations.append(reservation)
        return reservation

    monkeypatch.setattr(mutation_module, "_arm_artifact_reservation", arm)
    first, _ = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="campaign-lane-timeout",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {_candidate_names(_TARGETS3)[0]: timeout_candidate}),
        repo=repo,
        state_root=state_root,
        equivalence_artifact="equivalence.json",
        baseline_equivalence=b"baseline-equivalence",
        return_repo=True,
    )

    assert len(candidate_calls) == 1
    assert len(first.budget_exceeded) == 3
    assert reservations[0].closes == 1
    assert list(state_root.glob("*.json")) == []

    resumed_calls: list[str] = []

    def pass_candidate(argv, cwd):
        resumed_calls.append(Path(cwd).name)
        return completed_process(list(argv), 0, "", "")

    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="campaign-lane-timeout-resume",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(
            tmp_path,
            dict.fromkeys(_candidate_names(_TARGETS3), pass_candidate),
        ),
        repo=repo,
        state_root=state_root,
        resume=True,
    )
    assert resumed.total == 3
    assert len(resumed_calls) == 3
    assert len(list(state_root.glob("*.json"))) == 3


def test_sibling_hierarchical_oom_kill_does_not_abort_candidate(
    tmp_path, monkeypatch
):
    def counters(*, parent_hierarchical_oom_kill: int) -> ResourceLimitCounters:
        return ResourceLimitCounters(
            pids_max=0,
            memory_oom=0,
            memory_max=0,
            memory_oom_kill=parent_hierarchical_oom_kill,
            memory_oom_group_kill=0,
            path_event_counters=(
                ("/gate/candidate", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                (
                    "/gate",
                    0,
                    0,
                    0,
                    parent_hierarchical_oom_kill,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                ),
            ),
        )

    before = counters(parent_hierarchical_oom_kill=0)
    sibling_oom = counters(parent_hierarchical_oom_kill=1)
    samples = iter((before, before, sibling_oom))
    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="sibling-hierarchical-oom",
        targets=(
            MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
        ),
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {}),
        resource_counter_reader=lambda: next(samples),
    )

    assert result.total == 1
    assert len(result.killed) == 1
    assert not result.crashed
    assert result.killed[0].resource_limit_evidence is not None
    assert result.killed[0].resource_limit_evidence.memory_events_oom_kill.delta == 0


def test_deadline_expiring_during_snapshot_cleanup_leaves_candidate_unclassified(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    remove_owned_tree = isolation_module._remove_owned_tree
    expired = False

    def cleanup_then_expire(root):
        nonlocal expired
        remove_owned_tree(root)
        if not expired:
            expired = True
            now[0] = 11.0

    monkeypatch.setattr(isolation_module, "_remove_owned_tree", cleanup_then_expire)
    state_root = tmp_path / "cleanup-deadline-state"
    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="cleanup-deadline",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {}),
        state_root=state_root,
        deadline=deadline,
    )

    assert len(result.budget_exceeded) == 3
    assert not result.killed
    assert not result.survived
    assert list(state_root.glob("*.json")) == []


def test_deadline_cut_before_first_record_commit_leaves_no_component_sidecar(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "deadline-before-first-record-state"

    def expire_during_candidate(argv, *, env, cwd, timeout):
        now[0] = 11.0
        return _always_pass(argv, env=env, cwd=cwd, timeout=timeout)

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="deadline-before-first-record",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=expire_during_candidate,
        state_root=state_root,
        deadline=deadline,
    )

    assert result.budget_exceeded
    assert not tuple(
        (state_root / ".diagnostics" / "judge-components").glob("*.json")
    )


def test_deadline_is_rechecked_on_the_main_thread_before_candidate_state_commit(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    real_wait = mutation_module.wait
    expired = False

    def wait_then_expire(futures, *, return_when):
        nonlocal expired
        done, pending = real_wait(futures, return_when=return_when)
        if done and not expired:
            expired = True
            now[0] = 11.0
        return done, pending

    monkeypatch.setattr(mutation_module, "wait", wait_then_expire)
    state_root = tmp_path / "main-thread-deadline-state"
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="main-thread-deadline",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert list(state_root.glob("*.json")) == []


def test_deadline_is_rechecked_after_state_guard_before_persisting_candidate(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    guard_calls = 0

    def expire_on_candidate_guard():
        nonlocal guard_calls
        guard_calls += 1
        if guard_calls == 2:
            now[0] = 11.0

    state_root = tmp_path / "state-guard-deadline-state"
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="state-guard-deadline",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            deadline=deadline,
            state_root_guard=expire_on_candidate_guard,
        )

    assert guard_calls == 2
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert list(state_root.glob("*.json")) == []


def test_deadline_expiring_during_state_serialization_does_not_commit_candidate(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "serialization-deadline-state"
    real_dump = mutation_module.json.dump

    def dump_then_expire(document, stream, **kwargs):
        real_dump(document, stream, **kwargs)
        if isinstance(document, dict) and "candidate_id" in document:
            now[0] = 11.0

    monkeypatch.setattr(mutation_module.json, "dump", dump_then_expire)
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="serialization-deadline",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert list(state_root.glob("*.json")) == []
    assert list(state_root.glob(".state-*")) == []


def test_deadline_expiring_after_state_replace_removes_candidate_record(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "replace-deadline-state"
    real_replace = mutation_module.os.replace

    def replace_then_expire(source, destination, *args, **kwargs):
        result = real_replace(source, destination, *args, **kwargs)
        if Path(destination).parent == state_root:
            now[0] = 11.0
        return result

    monkeypatch.setattr(mutation_module.os, "replace", replace_then_expire)
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="replace-deadline",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert list(state_root.glob("*.json")) == []
    assert list(state_root.glob(".state-*")) == []


@pytest.mark.parametrize("descriptor_relative", [False, True])
def test_directory_sync_failure_rolls_back_new_candidate_record(
    tmp_path, monkeypatch, descriptor_relative
):
    state_root = tmp_path / f"directory-sync-state-{descriptor_relative}"
    state_root.mkdir()
    state_root_fd = (
        os.open(state_root, os.O_RDONLY | os.O_DIRECTORY)
        if descriptor_relative
        else None
    )
    real_fsync = mutation_module._durable.fsync
    failed = False

    def fail_first_directory_sync(fd):
        nonlocal failed
        if stat.S_ISDIR(os.fstat(fd).st_mode) and not failed:
            failed = True
            raise OSError("injected directory sync failure")
        return real_fsync(fd)

    monkeypatch.setattr(mutation_module._durable, "fsync", fail_first_directory_sync)
    try:
        with pytest.raises(OSError, match="injected directory sync failure"):
            _run_queue_case(
                tmp_path,
                monkeypatch,
                name=f"directory-sync-{descriptor_relative}",
                targets=_TARGETS3,
                text=_TEXT3,
                jobs=1,
                process_runner=_decide5(tmp_path, {}),
                state_root=state_root,
                state_root_fd=state_root_fd,
            )
    finally:
        if state_root_fd is not None:
            os.close(state_root_fd)

    assert failed
    assert list(state_root.glob("*.json")) == []
    assert list(state_root.glob(".state-*")) == []
    assert list(state_root.glob(".state-backup-*")) == []


@pytest.mark.parametrize("descriptor_relative", [False, True])
def test_guard_refusal_restores_preexisting_candidate_record(
    tmp_path, monkeypatch, descriptor_relative
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / f"existing-record-state-{descriptor_relative}"
    state_root.mkdir()
    one_target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
    )
    _, repo = _run_queue_case(
        tmp_path,
        monkeypatch,
        name=f"existing-record-seed-{descriptor_relative}",
        targets=one_target,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {}),
        state_root=state_root,
        return_repo=True,
    )
    existing_records = list(state_root.glob("*.json"))
    assert len(existing_records) == 1
    old_record_path = existing_records[0]
    old_record = old_record_path.read_bytes()
    state_root_fd = (
        os.open(state_root, os.O_RDONLY | os.O_DIRECTORY)
        if descriptor_relative
        else None
    )
    real_replace = mutation_module.os.replace

    def replace_then_expire(source, destination, *args, **kwargs):
        result = real_replace(source, destination, *args, **kwargs)
        if Path(os.fspath(source)).name.startswith(".state-") and Path(
            os.fspath(destination)
        ).suffix == ".json":
            now[0] = 11.0
        return result

    monkeypatch.setattr(mutation_module.os, "replace", replace_then_expire)
    try:
        with pytest.raises(AssayError) as caught:
            _run_queue_case(
                tmp_path,
                monkeypatch,
                name=f"existing-record-rewrite-{descriptor_relative}",
                targets=one_target,
                text=_TEXT3,
                jobs=1,
                process_runner=_decide5(tmp_path, {}),
                repo=repo,
                state_root=state_root,
                state_root_fd=state_root_fd,
                deadline=deadline,
            )
    finally:
        if state_root_fd is not None:
            os.close(state_root_fd)

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert old_record_path.read_bytes() == old_record
    assert list(state_root.glob(".state-backup-*")) == []


def test_deadline_expiring_during_resume_merge_does_not_return_completed_result(
    tmp_path, monkeypatch
):
    state_root = tmp_path / "resume-merge-deadline-state"
    one_target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
    )
    timeout_candidate = _candidate_names(one_target)[0]

    def candidate_timeout(argv, cwd):
        del cwd
        raise timeout_expired(list(argv), timeout=1.0, output=b"partial")

    seeded, repo = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="resume-merge-seed",
        targets=one_target,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {timeout_candidate: candidate_timeout}),
        state_root=state_root,
        budget_per_candidate_seconds=1.0,
        return_repo=True,
    )
    assert len(seeded.budget_exceeded) == 1
    assert len(list(state_root.glob("*.json"))) == 1

    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    merge = mutation_module.merge_mutations
    calls = 0

    def merge_then_expire(payload, records):
        nonlocal calls
        assert len(records) == 1
        assert records[0]["outcome_bucket"] == "budget_exceeded"
        result = merge(payload, records)
        calls += 1
        now[0] = 11.0
        return result

    monkeypatch.setattr(mutation_module, "merge_mutations", merge_then_expire)
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="resume-merge-after-seed",
            targets=one_target,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            repo=repo,
            state_root=state_root,
            resume=True,
            budget_per_candidate_seconds=1.0,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert calls == 1


def test_deadline_expiring_during_candidate_classification_emits_no_progress(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    one_target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
    )
    classify = mutation_store._bucket_for_run
    progress_events = []

    def classify_then_expire(run, **kwargs):
        bucket = classify(run, **kwargs)
        now[0] = 11.0
        return bucket

    monkeypatch.setattr(mutation_store, "_bucket_for_run", classify_then_expire)
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="candidate-classification-deadline",
            targets=one_target,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            progress_events=progress_events,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert not any(event.get("event") == "candidate" for event in progress_events)


def test_deadline_expiring_during_final_bucket_does_not_return_completed_result(
    tmp_path, monkeypatch
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    one_target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
    )
    classify = mutation_store._bucket_for_run
    calls = 0

    def classify_then_expire(run, **kwargs):
        nonlocal calls
        bucket = classify(run, **kwargs)
        calls += 1
        if calls == 2:
            now[0] = 11.0
        return bucket

    monkeypatch.setattr(mutation_store, "_bucket_for_run", classify_then_expire)
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="final-bucket-deadline",
            targets=one_target,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert calls == 2


def test_termination_during_final_bucket_does_not_return_completed_result(
    tmp_path, monkeypatch
):
    termination = [False]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: 0.0)
    one_target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT3, lines=frozenset({2})),
    )
    classify = mutation_store._bucket_for_run
    calls = 0

    def classify_then_request_termination(run, **kwargs):
        nonlocal calls
        bucket = classify(run, **kwargs)
        calls += 1
        if calls == 2:
            termination[0] = True
        return bucket

    monkeypatch.setattr(
        runner_module, "termination_requested", lambda: termination[0]
    )
    monkeypatch.setattr(
        mutation_store,
        "_bucket_for_run",
        classify_then_request_termination,
    )
    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="final-bucket-termination",
            targets=one_target,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {}),
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert calls == 2


class _OutstandingExecutor:
    def __init__(self, jobs: int, state: dict) -> None:
        self.jobs = jobs
        self.state = state
        self.real = ThreadPoolExecutor(max_workers=jobs)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return self.real.__exit__(*args)

    def submit(self, fn, *args):
        position = args[0]
        with self.state["lock"]:
            self.state["positions"].append(position)
            self.state["outstanding"] += 1
            self.state["max_outstanding"] = max(
                self.state["max_outstanding"], self.state["outstanding"]
            )

        def tracked(*inner_args):
            try:
                return fn(*inner_args)
            finally:
                with self.state["lock"]:
                    self.state["outstanding"] -= 1

        return self.real.submit(tracked, *args)


def test_work_queue_bounds_in_flight_and_submits_in_position_order(tmp_path, monkeypatch):
    state = {
        "lock": threading.Lock(),
        "outstanding": 0,
        "max_outstanding": 0,
        "positions": [],
    }
    executor_refs = []

    def factory(jobs):
        executor = _OutstandingExecutor(jobs, state)
        executor_refs.append(executor)
        return executor

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="queue-bound",
        targets=_TARGETS5,
        text=_TEXT5,
        jobs=2,
        process_runner=_decide5(tmp_path, {}),
        executor_factory=factory,
    )
    assert result.total == 5
    assert len(executor_refs) == 1
    assert executor_refs[0].jobs == 2
    assert state["positions"] == list(range(5))
    assert state["max_outstanding"] <= 2


def test_completed_candidate_releases_a_slot_without_waiting_for_the_batch(
    tmp_path, monkeypatch
):
    names = _candidate_names(_TARGETS5)
    name_at = dict(enumerate(names))
    release_zero = threading.Event()
    zero_started = threading.Event()
    candidate_three_started = threading.Event()

    def hold_zero(argv, cwd):
        zero_started.set()
        if not release_zero.wait(10):
            raise AssertionError("position 0 was never released")
        return completed_process(list(argv), 0, "", "")

    def observe_three(argv, cwd):
        candidate_three_started.set()
        return completed_process(list(argv), 0, "", "")

    behaviours = {
        name_at[0]: hold_zero,
        name_at[3]: observe_three,
    }
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-no-barrier",
            targets=_TARGETS5,
            text=_TEXT5,
            jobs=3,
            process_runner=_decide5(tmp_path, behaviours),
        )
        try:
            assert zero_started.wait(5), "position 0 did not start"
            assert candidate_three_started.wait(5), (
                "position 3 did not start while position 0 held its worker slot"
            )
            assert not release_zero.is_set()
        finally:
            release_zero.set()
        assert task.result(timeout=10).total == 5


def test_candidate_event_buffer_orders_events_and_flushes_after_gaps():
    buffer = mutation_module._CandidateEventBuffer(4)
    event_one = {"candidate_index": 1}
    event_two = {"candidate_index": 2}
    buffer.stage(2, event_two)
    assert buffer.drain_contiguous() == []
    buffer.resolve_without_event(0)
    buffer.stage(1, event_one)
    assert buffer.drain_contiguous() == [event_one, event_two]
    buffer.resolve_without_event(3)
    assert buffer.drain_contiguous() == []

    abnormal = mutation_module._CandidateEventBuffer(4)
    event_three = {"candidate_index": 3}
    abnormal.stage(1, event_one)
    abnormal.stage(3, event_three)
    assert abnormal.drain_contiguous() == []
    assert abnormal.drain_all_ascending() == [event_one, event_three]


def test_candidate_state_and_progress_wait_for_the_index_ordered_commit_boundary(
    tmp_path, monkeypatch
):
    names = _candidate_names(_TARGETS3)
    name_at = dict(enumerate(names))
    release_zero = threading.Event()
    zero_started = threading.Event()
    one_completed = threading.Event()
    progress_events: list[dict] = []
    state_root = tmp_path / "queue-state"
    real_write = mutation_store._write_mutation_state_record
    writes: list[tuple[int, int]] = []
    candidate_threads: set[int] = set()
    jobs = collect_mutation_sites(
        _TARGETS3,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert jobs != "UNSUPPORTED"

    def hold_zero(argv, cwd):
        candidate_threads.add(threading.get_ident())
        zero_started.set()
        if not release_zero.wait(10):
            raise AssertionError("position 0 was never released")
        return completed_process(list(argv), 0, "", "")

    def complete_one(argv, cwd):
        candidate_threads.add(threading.get_ident())
        one_completed.set()
        return completed_process(list(argv), 1, "", "")

    def record_writer_thread(root, payload, **kwargs):
        writes.append((threading.get_ident(), payload["candidate_index"]))
        real_write(root, payload, **kwargs)

    monkeypatch.setattr(
        mutation_store,
        "_write_mutation_state_record",
        record_writer_thread,
    )
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-progress-order",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=3,
            process_runner=_decide5(
                tmp_path,
                {name_at[0]: hold_zero, name_at[1]: complete_one},
            ),
            state_root=state_root,
            resume=True,
            progress_events=progress_events,
        )
        assert zero_started.wait(5)
        assert one_completed.wait(5)
        assert writes == []
        assert not any(event.get("event") == "candidate" for event in progress_events)
        assert list(state_root.glob("*.json")) == []
        release_zero.set()
        result = task.result(timeout=10)

    assert result.total == 3
    candidate_indices = [
        event["candidate_index"]
        for event in progress_events
        if event.get("event") == "candidate"
    ]
    assert candidate_indices == [0, 1, 2]
    assert len(list(state_root.glob("*.json"))) == 3
    assert [index for _thread, index in writes] == [0, 1, 2]
    assert len({thread for thread, _index in writes}) == 1
    assert not ({thread for thread, _index in writes} & candidate_threads)


def test_keyboard_interrupt_terminates_every_live_window_and_leaves_them_unclassified(
    tmp_path, monkeypatch
):
    host_started = threading.Event()
    release_hosts = threading.Event()
    host_threads: set[int] = set()
    host_lock = threading.Lock()
    termination_calls = []
    progress_events: list[dict] = []
    state_root = tmp_path / "interrupt-state"

    def fake_window(plan, *, cwd, timeout, process_runner, clock, profile=None):
        with host_lock:
            host_threads.add(threading.get_ident())
            if len(host_threads) == 2:
                host_started.set()
        if not release_hosts.wait(5):
            raise AssertionError("termination did not release an in-flight host")
        return runner_module.execute_plan(
            plan,
            cwd=cwd,
            timeout=timeout,
            process_runner=process_runner,
            clock=clock,
        )

    def terminate_hosts():
        termination_calls.append(len(host_threads))
        release_hosts.set()
        return len(host_threads)

    real_wait = mutation_module.wait

    def interrupt_after_host_start(futures, *, timeout, return_when):
        if host_started.is_set():
            raise KeyboardInterrupt
        return real_wait(futures, timeout=timeout, return_when=return_when)

    monkeypatch.setattr(_window_host, "run_window", fake_window)
    monkeypatch.setattr(liveness, "terminate_live_window_hosts", terminate_hosts)
    monkeypatch.setattr(mutation_module, "wait", interrupt_after_host_start)

    with pytest.raises(KeyboardInterrupt):
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="interrupt-two-hosts",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=2,
            process_runner=_decide5(tmp_path, {}),
            state_root=state_root,
            resume=True,
            progress_events=progress_events,
        )

    assert termination_calls == [2]
    assert len(host_threads) == 2
    assert list(state_root.glob("*.json")) == []
    assert not any(event.get("event") == "candidate" for event in progress_events)


def test_queue_drains_all_futures_and_raises_lowest_position_fatal(
    tmp_path, monkeypatch
):
    futures: dict[int, Future] = {}
    submitted: list[int] = []
    all_submitted = threading.Event()
    position_one_observed = threading.Event()
    fault_zero = AssayError(
        "position zero fatal", outcome=Outcome.ERROR, reason_code=ReasonCode.GIT_FAILED
    )
    fault_one = AssayError(
        "position one fatal",
        outcome=Outcome.ERROR,
        reason_code=ReasonCode.MUTATION_DISCOVERY_FAILED,
    )
    fault_two = AssayError(
        "position two fatal", outcome=Outcome.ERROR, reason_code=ReasonCode.BAD_LANE_CONFIG
    )

    class InjectedExecutor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def submit(self, fn, position):
            del fn
            future = Future()
            futures[position] = future
            submitted.append(position)
            if position == 1:
                future.set_exception(fault_one)
            if len(submitted) == 3:
                all_submitted.set()
            return future

    real_wait = mutation_module.wait

    def observe_first_fatal(waiting, *, return_when, timeout=None):
        done, pending = real_wait(
            waiting, timeout=timeout, return_when=return_when
        )
        if futures.get(1) in done:
            position_one_observed.set()
        return done, pending

    monkeypatch.setattr(mutation_module, "wait", observe_first_fatal)
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-fatal-order",
            targets=_TARGETS5,
            text=_TEXT5,
            jobs=3,
            process_runner=_decide5(tmp_path, {}),
            executor_factory=lambda _jobs: InjectedExecutor(),
        )
        assert all_submitted.wait(5)
        assert position_one_observed.wait(5)
        futures[0].set_exception(fault_zero)
        futures[2].set_exception(fault_two)
        with pytest.raises(AssayError) as caught:
            task.result(timeout=10)
    assert caught.value is fault_zero
    assert submitted == [0, 1, 2]


def test_lane_timeout_stops_submission_but_drains_completed_in_flight_work(
    tmp_path, monkeypatch
):
    names = _candidate_names(_TARGETS5)
    name_at = dict(enumerate(names))
    release = threading.Event()
    timeout_started = threading.Event()
    state = {
        "lock": threading.Lock(),
        "outstanding": 0,
        "max_outstanding": 0,
        "positions": [],
    }
    executor_refs = []

    def factory(jobs):
        executor = _OutstandingExecutor(jobs, state)
        executor_refs.append(executor)
        return executor

    def hold(argv, cwd):
        if not release.wait(10):
            raise AssertionError("held in-flight candidate was not released")
        return completed_process(list(argv), 0, "", "")

    timeout_error = AssayError(
        "campaign deadline during candidate",
        outcome=Outcome.BUDGET_EXCEEDED,
        reason_code=ReasonCode.LANE_TIMEOUT,
    )
    real_execute_plan = runner_module.execute_plan

    def stop_position_one(plan, *, cwd, **kwargs):
        source = (cwd / "pkg/flags.py").read_text(encoding="utf-8")
        if f"{name_at[1]} = False" in source:
            timeout_started.set()
            raise timeout_error
        return real_execute_plan(plan, cwd=cwd, **kwargs)

    monkeypatch.setattr(runner_module, "execute_plan", stop_position_one)
    state_root = tmp_path / "timeout-state"
    progress_events: list[dict] = []
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-timeout-drain",
            targets=_TARGETS5,
            text=_TEXT5,
            jobs=3,
            process_runner=_decide5(
                tmp_path,
                {name_at[0]: hold, name_at[2]: hold},
            ),
            state_root=state_root,
            resume=True,
            progress_events=progress_events,
            executor_factory=factory,
        )
        assert timeout_started.wait(5), "position 1 did not reach its deadline"
        release.set()
        result = task.result(timeout=10)
    assert len(executor_refs) == 1
    assert state["positions"] == [0, 1, 2]
    assert len(list(state_root.glob("*.json"))) == 2
    assert len(result.budget_exceeded) == 3
    assert [
        event["candidate_index"]
        for event in progress_events
        if event.get("event") == "candidate"
    ] == [0, 2]


def test_fatal_stops_submission_but_records_other_in_flight_results(
    tmp_path, monkeypatch
):
    names = _candidate_names(_TARGETS5)
    name_at = dict(enumerate(names))
    release = threading.Event()
    fatal_observed = threading.Event()
    state = {
        "lock": threading.Lock(),
        "outstanding": 0,
        "max_outstanding": 0,
        "positions": [],
    }

    def factory(jobs):
        return _OutstandingExecutor(jobs, state)

    def hold(argv, cwd):
        if not release.wait(10):
            raise AssertionError("held in-flight candidate was not released")
        return completed_process(list(argv), 1, "", "")

    fatal = AssayError(
        "candidate infrastructure failure",
        outcome=Outcome.ERROR,
        reason_code=ReasonCode.GIT_FAILED,
    )
    real_wait = mutation_module.wait

    def wait_until_fatal_is_observed(futures, *args, **kwargs):
        done, pending = real_wait(futures, *args, **kwargs)
        if any(future.exception() is fatal for future in done):
            fatal_observed.set()
        return done, pending

    monkeypatch.setattr(
        mutation_module, "wait", wait_until_fatal_is_observed
    )
    real_execute_plan = runner_module.execute_plan

    def fail_position_one(plan, *, cwd, **kwargs):
        source = (cwd / "pkg/flags.py").read_text(encoding="utf-8")
        if f"{name_at[1]} = False" in source:
            raise fatal
        return real_execute_plan(plan, cwd=cwd, **kwargs)

    monkeypatch.setattr(runner_module, "execute_plan", fail_position_one)
    state_root = tmp_path / "fatal-state"
    progress_events: list[dict] = []
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-fatal-drain",
            targets=_TARGETS5,
            text=_TEXT5,
            jobs=3,
            process_runner=_decide5(
                tmp_path,
                {name_at[0]: hold, name_at[2]: hold},
            ),
            state_root=state_root,
            resume=True,
            progress_events=progress_events,
            executor_factory=factory,
        )
        try:
            assert fatal_observed.wait(5), "the queue did not observe the fatal future"
        finally:
            release.set()
        with pytest.raises(AssayError) as caught:
            task.result(timeout=10)
    assert caught.value is fatal
    assert state["positions"] == [0, 1, 2]
    assert len(list(state_root.glob("*.json"))) == 2
    assert [
        event["candidate_index"]
        for event in progress_events
        if event.get("event") == "candidate"
    ] == [0, 2]


def test_resumed_pending_indices_remain_monotonic_under_reverse_completion(
    tmp_path, monkeypatch
):
    state_root = tmp_path / "resume-order-state"
    all_jobs = collect_mutation_sites(
        _TARGETS5,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert all_jobs != "UNSUPPORTED"
    all_candidate_ids = [candidate_id(job) for job in all_jobs]
    shard_pair = next(
        (count, index)
        for count in range(2, 6)
        for index in range(count)
        if len(
            mutation_module.select_mutation_shard(
                all_candidate_ids, index=index, count=count
            )
        )
        == 2
    )
    first, repo = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="queue-resume-order",
        targets=_TARGETS5,
        text=_TEXT5,
        jobs=1,
        process_runner=_decide5(tmp_path, {}),
        state_root=state_root,
        shard_index=shard_pair[1],
        shard_count=shard_pair[0],
        return_repo=True,
    )
    del first
    records = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in state_root.glob("*.json")
    ]
    assert len(records) == 2
    completed_ids = {record["candidate_id"] for record in records}
    all_jobs = collect_mutation_sites(
        _TARGETS5,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )
    assert all_jobs != "UNSUPPORTED"
    pending_jobs = [job for job in all_jobs if candidate_id(job) not in completed_ids]
    pending_names = ["abcde"[job.site.lineno - 2] for job in pending_jobs]
    assert len(pending_names) == 3

    release_zero = threading.Event()
    release_one = threading.Event()
    completed: list[str] = []
    finished = {name: threading.Event() for name in pending_names}

    def complete_in_order(name, gate=None):
        def action(argv, cwd):
            if gate is not None and not gate.wait(10):
                raise AssertionError(f"candidate {name} was not released")
            completed.append(name)
            finished[name].set()
            return completed_process(list(argv), 1, "", "")

        return action

    behaviors = {
        pending_names[0]: complete_in_order(pending_names[0], release_zero),
        pending_names[1]: complete_in_order(pending_names[1], release_one),
        pending_names[2]: complete_in_order(pending_names[2]),
    }
    progress_events: list[dict] = []
    with ThreadPoolExecutor(max_workers=1) as driver:
        task = driver.submit(
            _run_queue_case,
            tmp_path,
            monkeypatch,
            name="queue-resume-order-second",
            repo=repo,
            targets=_TARGETS5,
            text=_TEXT5,
            jobs=3,
            process_runner=_decide5(tmp_path, behaviors),
            state_root=state_root,
            resume=True,
            progress_events=progress_events,
        )
        try:
            assert finished[pending_names[2]].wait(5)
            release_one.set()
            assert finished[pending_names[1]].wait(5)
            release_zero.set()
        finally:
            release_one.set()
            release_zero.set()
        task.result(timeout=10)
    assert completed == [pending_names[2], pending_names[1], pending_names[0]]
    assert [
        event["candidate_index"]
        for event in progress_events
        if event.get("event") == "candidate"
    ] == [0, 1, 2]
    assert len(list(state_root.glob("*.json"))) == 5


def _signaled_process(argv, signum):
    result = completed_process(list(argv), -signum, "", "")
    result.process_tree_evidence = process_tree_evidence_dict(
        leader_status="signaled"
    )
    return result


def _raise_candidate_hung(argv, timeout):
    error = liveness.LivenessHungExpired(
        cmd=list(argv),
        timeout=timeout,
        output=b"",
        stderr=b"",
        resource_evidence={},
    )
    error.process_tree_evidence = process_tree_evidence_dict(
        leader_status="timeout-killed"
    )
    raise error


def test_infra_buckets_retried_once_serially(tmp_path, monkeypatch):
    calls = {name: 0 for name in "abc"}
    first_attempts = threading.Barrier(3)
    lock = threading.Lock()
    active_retries = 0
    max_active_retries = 0

    def action(name):
        def run(argv, cwd):
            nonlocal active_retries, max_active_retries
            with lock:
                calls[name] += 1
                attempt = calls[name]
                if attempt > 1:
                    active_retries += 1
                    max_active_retries = max(max_active_retries, active_retries)
            try:
                if attempt == 1:
                    first_attempts.wait(timeout=10)
                    if name == "a":
                        return _signaled_process(argv, signal.SIGKILL)
                    if name == "b":
                        _raise_candidate_hung(argv, timeout=1.0)
                    raise timeout_expired(list(argv), timeout=1.0, output=b"")
                return completed_process(list(argv), 0, "", "")
            finally:
                if attempt > 1:
                    with lock:
                        active_retries -= 1

        return run

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="serial-tail-retry",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=3,
        process_runner=_decide5(
            tmp_path, {name: action(name) for name in "abc"}
        ),
        budget_per_candidate_seconds=1.0,
    )

    assert calls == {name: 2 for name in "abc"}
    assert max_active_retries == 1
    assert len(result.survived) == 3
    assert result.crashed == result.budget_exceeded == result.hung == ()


@pytest.mark.parametrize(
    ("retry_kind", "expected_bucket"),
    (
        ("pass", "survived"),
        ("fail", "killed"),
        ("signal", "crashed"),
        ("hung", "hung"),
        ("budget", "budget_exceeded"),
    ),
)
def test_retry_classified_by_same_rules(
    tmp_path, monkeypatch, retry_kind, expected_bucket
):
    calls = 0

    def action(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _signaled_process(argv, signal.SIGKILL)
        if retry_kind == "pass":
            return completed_process(list(argv), 0, "", "")
        if retry_kind == "fail":
            return completed_process(list(argv), 1, "", "")
        if retry_kind == "signal":
            return _signaled_process(argv, signal.SIGTERM)
        if retry_kind == "hung":
            _raise_candidate_hung(argv, timeout=1.0)
        raise timeout_expired(list(argv), timeout=1.0, output=b"")

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name=f"retry-classifier-{retry_kind}",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": action}),
        budget_per_candidate_seconds=(1.0 if retry_kind == "budget" else None),
    )

    assert calls == 2
    assert len(getattr(result, expected_bucket)) == 1
    assert all(
        not getattr(result, bucket)
        for bucket in {"killed", "survived", "crashed", "budget_exceeded", "hung"}
        - {expected_bucket}
    )


def test_judged_buckets_never_retried(tmp_path, monkeypatch):
    repo = _seed_repo(tmp_path, "judged-tail-retry", _TEXT3)
    repo.write(".gitignore", "pkg/equivalence.json\n")
    repo.commit_all("ignore generated equivalence artifact")
    calls = {name: 0 for name in "abc"}

    def crashed_then_killed(argv, cwd):
        calls["a"] += 1
        if calls["a"] == 1:
            return _signaled_process(argv, signal.SIGKILL)
        (cwd / "pkg/equivalence.json").write_text("changed", encoding="utf-8")
        return completed_process(list(argv), 1, "", "")

    def survived(argv, cwd):
        calls["b"] += 1
        (cwd / "pkg/equivalence.json").write_text("changed", encoding="utf-8")
        return completed_process(list(argv), 0, "", "")

    def equivalent(argv, cwd):
        calls["c"] += 1
        (cwd / "pkg/equivalence.json").write_text("baseline", encoding="utf-8")
        return completed_process(list(argv), 1, "", "")

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="judged-tail-retry-run",
        repo=repo,
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(
            tmp_path,
            {
                "a": crashed_then_killed,
                "b": survived,
                "c": equivalent,
            },
        ),
        equivalence_artifact="pkg/equivalence.json",
        baseline_equivalence=b"baseline",
    )

    assert calls == {"a": 2, "b": 1, "c": 1}
    assert len(result.survived) == 1
    assert len(result.equivalent) == 1
    assert len(result.killed) == 1
    assert result.crashed == ()


# --- B583/B595: the tail-retry ADMISSION rule and what a cut-off retry is ---
#
# The shipped rule (pinned here, NOT changed): when
# `budget_per_candidate_seconds` is None, or when the liveness watch is
# ARMED, a tail retry is admitted on ANY positive lane remainder
# (`src/assay/mutation.py:5345-5357`); when a budget is set and the watch is
# NOT armed, it needs `remaining >= budget` (unchanged, and already pinned by
# `test_serial_retry_requires_a_full_candidate_budget_to_fit` and by
# `test_retry_respects_campaign_deadline`'s second half).
#
# A test here is driven through a fake ``monotonic`` clock, never a sleep. The
# two admission-boundary tests below reach the ONE retry-admission read through
# :class:`_RetryAdmissionDeadline`, because handing an attempt's own real Git
# work a millisecond-numeric budget would make the test depend on host load.
# (B583 fix1) The ARMED watch is driven the same way: ``_run_queue_case`` takes
# ``liveness_watch_armed`` and the sweep-level test at the end of this file pins
# BOTH halves of armed behaviour -- the ADMISSION (a retry whose per-candidate
# budget is larger than what is left of the lane still runs, because while the
# watch is armed the lane deadline is the only gate) and the CUT-OFF (an armed
# attempt whose command spends the rest of the lane raises
# ``BUDGET_EXCEEDED``/``LANE_TIMEOUT`` at the next deadline check and writes NO
# record, so it can never be counted killed or survived).)


class _RetryAdmissionDeadline:
    """A lane deadline that answers a CHOSEN remainder at the tail-retry
    admission read in ``_execute_mutation_jobs`` -- the one place a retry guard
    can decline a retry -- and delegates every other read to the real deadline.

    The admission read is found structurally (the caller frame is
    ``_execute_mutation_jobs`` and the first attempt has already finished),
    never by a wall-clock threshold.

    ``mode="tiny"`` answers ``TINY`` there: ANY positive remainder must admit
    the retry. ``mode="zero"`` advances the injected clock to the lane's own
    ``expires_at``, so the real deadline refuses (``remaining() <= 0``) exactly
    as it does at a genuinely exhausted remainder.
    """

    TINY = 0.001

    def __init__(self, inner, clock_now, mode):
        assert mode in {"tiny", "zero"}
        self._inner = inner
        self._clock_now = clock_now
        self._mode = mode
        self._attempt_done = False
        self.admissions = 0
        #: Every remainder this instance answered ITSELF (only the intercepted
        #: read is its own answer; every other read delegates to the real
        #: deadline), so a test can pin exactly what an admission decision saw.
        self.answered: list[float] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def mark_first_attempt_done(self) -> None:
        self._attempt_done = True

    def remaining(self) -> float:
        import sys

        if (
            self._attempt_done
            and sys._getframe(1).f_code.co_name == "_execute_mutation_jobs"
        ):
            self.admissions += 1
            if self._mode == "tiny":
                self.answered.append(self.TINY)
                return self.TINY
            self._clock_now[0] = self._inner.expires_at
        return self._inner.remaining()


@pytest.mark.parametrize(
    ("budget", "retry_runs"),
    [
        pytest.param(None, True, id="no-budget"),
        pytest.param(5.0, False, id="budget-above-the-tiny-remainder"),
    ],
)
def test_no_budget_tail_retry_runs_on_a_tiny_positive_remainder(
    tmp_path, monkeypatch, budget, retry_runs
):
    """B583/B595 T1: a fractional second of lane time left -- what the tail
    retry admission decides there.

    ``budget=None``: the retry is admitted and runs; the lane deadline is the
    only gate. Fails if a guard is introduced that declines the retry below
    some threshold (a reserve, a minimum, or any new constant).

    ``budget=5.0`` (watch NOT armed) is the CONTROL: the same tiny answer now
    DECLINES the retry, because an unarmed attempt needs `remaining >= budget`.
    It shows the intercepted reads include the admission read -- had the
    admission seen the real remainder (~10 s, comfortably above 5.0 s), the
    retry would have run.
    """
    now = [0.0]
    deadline = _RetryAdmissionDeadline(
        make_deadline(budget_seconds=10.0, monotonic=lambda: now[0]),
        now,
        "tiny",
    )
    calls = 0

    def crash_then_pass(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            # From here on, the retry admission read reports 1 ms.
            deadline.mark_first_attempt_done()
            return _signaled_process(argv, signal.SIGKILL)
        return completed_process(list(argv), 0, "", "")

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name=f"tiny-remainder-{budget}",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": crash_then_pass}),
        deadline=deadline,
        budget_per_candidate_seconds=budget,
    )

    assert deadline.admissions >= 1
    if retry_runs:
        assert calls == 2
        assert len(result.survived) == 1
        assert result.crashed == ()
    else:
        # Declined on the tiny remainder: the first attempt's crash stands.
        assert calls == 1
        assert result.survived == ()
        assert len(result.crashed) == 1


def test_no_budget_tail_retry_cut_off_raises_and_saves_no_record(
    tmp_path, monkeypatch
):
    """B583/B595 T2: no per-candidate budget; the retry attempt is itself
    cut off by the lane remainder and comes back the way the real runner
    returns a timeout (`execute_plan` turns `TimeoutExpired` into
    BUDGET_EXCEEDED/LANE_TIMEOUT).

    The attempt is reported as the lane deadline, not folded into a bucket, no
    `candidate_retry` event is emitted for it, and the retry's own record is
    never saved -- the FIRST attempt's `crashed` record stays the one on disk.
    Fails if such a attempt is ever classified as killed or survived, or if a
    `candidate_retry` event is emitted for it.
    """
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "no-budget-cut-off-state"
    events: list[dict] = []
    calls = 0

    def crash_then_time_out(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            now[0] = 5.0
            return _signaled_process(argv, signal.SIGKILL)
        raise timeout_expired(list(argv), timeout=5.0, output=b"")

    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="no-budget-cut-off",
            targets=_TARGET_A,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {"a": crash_then_time_out}),
            state_root=state_root,
            progress_events=events,
            deadline=deadline,
        )

    assert caught.value.outcome is Outcome.BUDGET_EXCEEDED
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert calls == 2
    assert not any(
        event.get("event") == "candidate_retry" for event in events
    )
    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    record = json.loads(
        (state_root / f"{candidate_id(job)}.json").read_text(encoding="utf-8")
    )
    assert record["outcome_bucket"] == "crashed"

    assert "a record saved by an earlier attempt is kept" in str(caught.value)

    def unexpected_candidate_run(argv, *, env, cwd, timeout):
        raise AssertionError("resume must reuse the first attempt's crashed record")

    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="no-budget-cut-off-resume",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=unexpected_candidate_run,
        repo=_seed_repo(tmp_path, "no-budget-cut-off-resume-repo", _TEXT3),
        state_root=state_root,
        resume=True,
    )

    assert len(resumed.crashed) == 1
    assert calls == 2


def test_no_budget_tail_retry_never_started_at_exact_zero_remainder(
    tmp_path, monkeypatch
):
    """B583/B595 T4: the lane remainder is exactly zero at the retry
    admission point -- `LaneDeadline.remaining()` refuses (`<= 0`), so the sweep
    ends as a lane timeout and the retry never runs.

    `test_retry_respects_campaign_deadline` pins the same raise at the same
    site for a NEGATIVE remainder (budget None, watched by
    `ExpireAfterRetryEvent`); this one pins the equality boundary, so a change
    from `<= 0` to `< 0` fails here and not there.
    """
    now = [0.0]
    deadline = _RetryAdmissionDeadline(
        make_deadline(budget_seconds=10.0, monotonic=lambda: now[0]),
        now,
        "zero",
    )
    state_root = tmp_path / "no-budget-zero-remainder-state"
    calls = 0

    def crash_then_pass(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            # From here on, the retry admission read is at the lane's end.
            deadline.mark_first_attempt_done()
            return _signaled_process(argv, signal.SIGKILL)
        return completed_process(list(argv), 0, "", "")

    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="no-budget-zero-remainder",
            targets=_TARGET_A,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {"a": crash_then_pass}),
            state_root=state_root,
            deadline=deadline,
        )

    assert caught.value.outcome is Outcome.BUDGET_EXCEEDED
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert deadline.admissions >= 1
    assert calls == 1
    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    record = json.loads(
        (state_root / f"{candidate_id(job)}.json").read_text(encoding="utf-8")
    )
    assert record["outcome_bucket"] == "crashed"


def test_retry_respects_campaign_deadline(tmp_path, monkeypatch):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])

    class ExpireAfterRetryEvent(list):
        def append(self, event):
            super().append(event)
            if event.get("event") == "candidate_retry":
                now[0] = 11.0

    events = ExpireAfterRetryEvent()
    calls = {name: 0 for name in "abc"}

    def action(name):
        def run(argv, cwd):
            calls[name] += 1
            if name == "c":
                return completed_process(list(argv), 0, "", "")
            if calls[name] == 1:
                return _signaled_process(argv, signal.SIGKILL)
            return _signaled_process(argv, signal.SIGTERM)

        return run

    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name="retry-deadline",
            targets=_TARGETS3,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(
                tmp_path, {name: action(name) for name in "abc"}
            ),
            progress_events=events,
            deadline=deadline,
        )

    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert calls == {"a": 2, "b": 1, "c": 1}

    masked_calls = {name: 0 for name in "abc"}

    def masked_action(name):
        def run(argv, cwd):
            masked_calls[name] += 1
            if name == "a":
                return _signaled_process(argv, signal.SIGKILL)
            if name == "b":
                raise timeout_expired(list(argv), timeout=10.0, output=b"")
            return completed_process(list(argv), 0, "", "")

        return run

    partial = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="retry-deadline-mask",
        targets=_TARGETS3,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(
            tmp_path, {name: masked_action(name) for name in "abc"}
        ),
        deadline=make_deadline(),
    )
    assert masked_calls == {"a": 1, "b": 1, "c": 0}
    assert len(partial.crashed) == 1
    assert len(partial.budget_exceeded) == 2


@pytest.mark.parametrize(
    ("elapsed_after_first", "expected_attempts", "expected_bucket"),
    (
        (6.0, 1, "crashed"),
        (4.0, 2, "survived"),
    ),
    ids=("less-than-one-retry-budget", "enough-for-one-retry"),
)
def test_serial_retry_requires_a_full_candidate_budget_to_fit(
    tmp_path,
    monkeypatch,
    elapsed_after_first: float,
    expected_attempts: int,
    expected_bucket: str,
):
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "retry-budget-fit-state"
    calls = 0

    def crash_then_pass(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            now[0] = elapsed_after_first
            return _signaled_process(argv, signal.SIGKILL)
        return completed_process(list(argv), 0, "", "")

    result = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="retry-budget-fit",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": crash_then_pass}),
        state_root=state_root,
        budget_per_candidate_seconds=5.0,
        deadline=deadline,
    )

    assert calls == expected_attempts
    assert len(getattr(result, expected_bucket)) == 1
    assert result.budget_exceeded == ()

    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    record = json.loads(
        (state_root / f"{candidate_id(job)}.json").read_text(encoding="utf-8")
    )
    assert record["outcome_bucket"] == expected_bucket


def test_retry_overwrites_state_record_and_resume_reuses_it(tmp_path, monkeypatch):
    state_root = tmp_path / "retry-state"
    calls = 0

    def action(argv, cwd):
        nonlocal calls
        calls += 1
        return _signaled_process(
            argv, signal.SIGKILL if calls == 1 else signal.SIGTERM
        )

    first = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="retry-state-first",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": action}),
        state_root=state_root,
    )

    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    record_path = state_root / f"{candidate_id(job)}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert len(first.crashed) == 1
    assert calls == 2
    assert record["outcome_bucket"] == "crashed"
    assert record["terminal_result"]["returncode"] == -signal.SIGTERM

    def unexpected_candidate_run(argv, *, env, cwd, timeout):
        raise AssertionError("resume must reuse the saved crashed record")

    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="retry-state-resume",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=unexpected_candidate_run,
        repo=_seed_repo(tmp_path, "retry-state-resume-repo", _TEXT3),
        state_root=state_root,
        resume=True,
    )

    assert len(resumed.crashed) == 1
    assert calls == 2


def test_progress_emits_candidate_retry(tmp_path, monkeypatch):
    calls = 0
    events: list[dict] = []

    def action(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _signaled_process(argv, signal.SIGKILL)
        return completed_process(list(argv), 0, "", "")

    _run_queue_case(
        tmp_path,
        monkeypatch,
        name="retry-progress",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": action}),
        progress_events=events,
    )

    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    (retry_event,) = [event for event in events if event.get("event") == "candidate_retry"]
    assert {
        "event",
        "candidate_id",
        "first_bucket",
        "final_bucket",
    } <= set(retry_event)
    assert retry_event["candidate_id"] == candidate_id(job)
    assert retry_event["first_bucket"] == "crashed"
    assert retry_event["final_bucket"] == "survived"


def test_armed_first_attempt_cut_off_saves_no_record_and_resume_runs_it_again(
    tmp_path, monkeypatch
):
    """B638 (decided 2026-11-29): an armed first attempt cut off by the lane
    remainder, with a per-candidate budget smaller than that remainder, is listed
    as ``budget_exceeded`` in the result but saves no record, so resume runs the
    candidate again.
    """
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / "armed-first-cut-off-state"
    runs_before_resume: list[str] = []

    def spend_the_lane(argv, cwd):
        runs_before_resume.append(Path(cwd).name)
        now[0] = deadline.expires_at
        raise timeout_expired(list(argv), timeout=1.0, output=b"")

    cut_off = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="armed-first-cut-off",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": spend_the_lane}),
        state_root=state_root,
        deadline=deadline,
        budget_per_candidate_seconds=1.0,
        liveness_watch_armed=True,
    )

    assert len(runs_before_resume) == 1
    assert len(cut_off.budget_exceeded) == 1
    assert list(state_root.rglob("*.json")) == []

    runs_on_resume: list[str] = []

    def pass_candidate(argv, cwd):
        runs_on_resume.append(Path(cwd).name)
        return completed_process(list(argv), 0, "", "")

    resumed = _run_queue_case(
        tmp_path,
        monkeypatch,
        name="armed-first-cut-off-resume",
        targets=_TARGET_A,
        text=_TEXT3,
        jobs=1,
        process_runner=_decide5(tmp_path, {"a": pass_candidate}),
        repo=_seed_repo(tmp_path, "armed-first-cut-off-resume-repo", _TEXT3),
        state_root=state_root,
        resume=True,
    )

    assert len(runs_on_resume) == 1
    assert len(resumed.survived) == 1


@pytest.mark.parametrize(
    ("budget", "message"),
    [
        pytest.param(1.0, "lane-wide deadline expired", id="budget-below-remainder"),
        pytest.param(100.0, "attempt is unclassified", id="budget-above-remainder"),
    ],
)
def test_armed_watch_lane_cut_off_raises_and_saves_no_record(
    tmp_path, monkeypatch, budget, message
):
    """B583 fix1 (T5): with the liveness watch ARMED, an attempt's command
    deadline is the WHOLE lane remainder even when the per-candidate budget is
    SMALLER than that remainder -- ``src/assay/mutation.py`` ~4196-4213 leaves
    ``lane_bound`` False AND does not shorten ``command_deadline``. So the retry
    command can spend the rest of the lane and then time out; the NEXT deadline
    check raises ``BUDGET_EXCEEDED``/``LANE_TIMEOUT`` and NO record is written
    for that attempt. It is never a kill and never a survivor: the first
    attempt's ``crashed`` record is what stays on disk.

    ``budget=1.0`` (5 s of lane left when the retry starts) pins the armed
    CUT-OFF: the cut-off attempt is never classified, so the classifier's
    ``budget_exceeded`` is never reached -- the deadline check raises first.
    ``budget=100.0`` (larger than the remainder) pins the armed ADMISSION: the
    retry still RUNS, because while the watch is armed the (advisory) budget is
    not a gate, and the lane-bound raise names the attempt unclassified.

    Fails if a cut-off attempt is counted killed or survived, if ANY record is
    written for it, or if a ``candidate_retry`` event is emitted for it.
    """
    now = [0.0]
    deadline = make_deadline(budget_seconds=10.0, monotonic=lambda: now[0])
    state_root = tmp_path / f"armed-cut-off-state-{budget}"
    events: list[dict] = []
    calls = 0

    def crash_then_spend_the_lane(argv, cwd):
        nonlocal calls
        calls += 1
        if calls == 1:
            # 5 of the lane's 10 seconds are left when the retry is admitted.
            now[0] = 5.0
            return _signaled_process(argv, signal.SIGKILL)
        # The retry command spends the rest of the lane and then times out,
        # exactly as `execute_plan` reports a real command timeout.
        now[0] = deadline.expires_at
        raise timeout_expired(list(argv), timeout=float(budget), output=b"")

    with pytest.raises(AssayError) as caught:
        _run_queue_case(
            tmp_path,
            monkeypatch,
            name=f"armed-cut-off-{budget}",
            targets=_TARGET_A,
            text=_TEXT3,
            jobs=1,
            process_runner=_decide5(tmp_path, {"a": crash_then_spend_the_lane}),
            state_root=state_root,
            progress_events=events,
            deadline=deadline,
            budget_per_candidate_seconds=budget,
            liveness_watch_armed=True,
        )

    assert caught.value.outcome is Outcome.BUDGET_EXCEEDED
    assert caught.value.reason_code is ReasonCode.LANE_TIMEOUT
    assert message in str(caught.value)
    # Both budgets ran the retry: armed admission never declines it on the
    # advisory budget, and the lane remainder alone decides.
    assert calls == 2
    assert not any(event.get("event") == "candidate_retry" for event in events)
    job = collect_mutation_sites(
        _TARGET_A,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=50,
    )[0]
    record = json.loads(
        (state_root / f"{candidate_id(job)}.json").read_text(encoding="utf-8")
    )
    # The cut-off attempt left no record of its own: only the first attempt's.
    assert record["outcome_bucket"] == "crashed"
