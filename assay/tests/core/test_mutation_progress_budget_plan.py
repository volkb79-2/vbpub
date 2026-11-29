from __future__ import annotations

import json
import io
import os
import sys
from concurrent.futures import Future
from datetime import datetime, timezone
from pathlib import Path
import pytest

from conftest import completed_process, isolated_process_runner, timeout_expired
from conftest import (
    GitRepo,
    Project,
    make_deadline,
    make_lane,
    make_plan,
    make_r2_judge,
    prepared_snapshot,
)

from assay.adapters.python import PythonAdapter
from assay.config import LaneConfigError, MutationConfig
from assay.errors import AssayError, Outcome, ReasonCode
from assay import liveness
from assay import mutation
from assay.mutation import (
    Mutation,
    MutantOutcome,
    MutationTarget,
    collect_mutation_sites,
    run_mutation,
)
from assay import mutation as mutation_module
from assay.runner import CommandResult, execute_command


_TEXT = (
    "def flags():\n"
    "    a = True\n"
    "    b = True\n"
    "    return a, b\n"
)
_TARGETS = (
    MutationTarget(path="pkg/flags.py", text=_TEXT, lines=frozenset({2, 3})),
)


def _repo(tmp_path):
    repo = GitRepo(path=tmp_path / "repo")
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write("pkg/flags.py", _TEXT)
    repo.commit_all("add flags")
    return repo


def test_progress_events_are_emitted_for_baseline_and_every_candidate(tmp_path):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            return completed_process(list(argv), returncode=1)
        if "b = False" in text:
            return completed_process(list(argv), returncode=0)
        raise AssertionError(f"unexpected content: {text!r}")

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    assert baseline.outcome is Outcome.PASS

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
        )

    assert result is not None and not isinstance(result, str)
    lines = progress_path.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    # B031/A-320: a `run` header opens the stream. The file is opened for
    # APPEND and never truncated, so without a per-run commit/timestamp a
    # tailing monitor cannot attribute a `candidate_index: 0` to a run.
    assert events[0]["event"] == "run"
    assert len(events[0]["commit"]) == 40
    assert events[0]["started"].startswith("20")
    # (B065) The header is emitted at stream OPEN, before a snapshot exists
    # and before the sites have been collected, so `candidate_total` is
    # honestly `null` there -- a header deferred until the total is known is
    # a header that arrives after the records it exists to attribute. The
    # real total arrives on `candidates`, the moment it IS known.
    assert events[0]["candidate_total"] is None
    # `lane` is `null` on this path and only on this path: a direct
    # `run_mutation` call has no Lane in view, which is the reader's signal
    # that the header's lane-level bounds are UNKNOWN, not unbounded.
    assert events[0]["lane"] is None
    # (B091/D-23) The sweep's OWN first record, ahead of `candidates`: what
    # the baseline actually measured, and the per-candidate bound it
    # produced. This lane passed no `budget_per_candidate_seconds` and no
    # `budget_per_candidate_auto`, so the legacy shape applies -- nothing
    # derived, nothing bounded.
    assert events[1]["event"] == "plan"
    assert events[1]["baseline_s"] >= 0.0
    assert events[1]["budget_per_candidate_s"] is None
    assert events[1]["derived"] is False
    # (B091/D-23, P7 A4) Neither of the two liveness measurements nor the
    # baseline's own liveness events path was passed at all -- both new
    # `plan` fields are honestly `None`, and no `test` event is forwarded
    # (a lane that never wires liveness must never fabricate baseline test
    # detail it does not have).
    assert events[1]["slowest_test_s"] is None
    assert events[1]["expect_next_event_within_s"] is None
    assert not any(event["event"] == "test" for event in events)
    assert events[2] == {
        **events[2],
        "event": "candidates",
        "candidate_total": 2,
        "selected_total": 2,
        "pending_total": 2,
    }
    assert events[-1]["event"] == "end"
    assert events[-1]["buckets"]["killed"] == 1
    assert events[-1]["buckets"]["survived"] == 1
    events = events[3:-1]
    assert [event["candidate_index"] for event in events] == [-1, 0, 1]
    assert all(event["candidate_total"] == 2 for event in events[1:])
    assert events[0]["event"] == "baseline"
    for index, event in enumerate(events[1:], start=0):
        assert event["path"] == "pkg/flags.py"
        assert len(event["candidate_id"]) == 64
        assert event["operator"] == "python:bool-const-flip"
        # B031/A-320: this is the WHOLE MUTATED FILE's digest, and is named
        # for what it is. Under `replacement_sha256` it collided with the
        # verdict's own same-named field, which digests the replacement TEXT.
        assert event["mutated_file_sha256"]
        assert "replacement_sha256" not in event
        assert isinstance(event["elapsed_seconds"], float)
        # (B091/D-23, P7 A4) `liveness_events_dir` was never passed either
        # -- `tests_completed` is honestly `None`, not `0` (a `0` would
        # claim liveness ran and genuinely saw no test).
        assert event["tests_completed"] is None
    assert events[1]["outcome_bucket"] == "killed"
    assert events[2]["outcome_bucket"] == "survived"


# --- B091/D-23, P7 A4: progress stream gains per-test liveness detail -----


def test_plan_event_reports_slowest_test_s_and_expect_next_event_within_s(
    tmp_path,
):
    """(B091/D-23, P7 A4) Both new `plan` fields are `run_mutation`'s own
    caller-supplied facts, READ BACK verbatim onto the wire -- never
    recomputed here (that computation belongs to `assay.liveness.
    baseline_slowest_test_s`/`compute_expect_next_event_within_s`, called
    once by the caller, per BRIEF-5's own "read it back rather than
    re-deriving" instruction).
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_slowest_test_s=6.0,
            liveness_expect_next_event_within_s=18.0,
        )
    assert result is not None and not isinstance(result, str)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    plan_event = next(event for event in events if event["event"] == "plan")
    assert plan_event["slowest_test_s"] == 6.0
    assert plan_event["expect_next_event_within_s"] == 18.0


def test_baseline_test_events_are_forwarded_right_after_plan_never_per_candidate(
    tmp_path,
):
    """(B091/D-23, P7 A4, RW-33) Every `test` event in the BASELINE's own
    liveness side file is translated onto the progress stream, verbatim,
    `phase: "baseline"`, in file order, right after `plan` and before
    `candidates` -- a `session_finish` record and a torn last line are both
    silently excluded, and no candidate's own execution ever emits a `test`
    event of its own (RW-33: baseline only).
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    baseline_events_path = tmp_path / "baseline.ndjson"
    baseline_events_path.write_text(
        '{"event": "test", "nodeid": "pkg/test_a.py::test_one", "outcome": "passed", "duration_s": 0.5, "t": 0}\n'
        '{"event": "test", "nodeid": "pkg/test_a.py::test_two", "outcome": "failed", "duration_s": 5.0, "t": 1}\n'
        '{"event": "session_finish", "exitstatus": 0, "t": 2}\n'
        '{"event": "test", "nodeid": "pkg/test_a.py::test_thr',  # torn last line
        encoding="utf-8",
    )

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_baseline_events_path=baseline_events_path,
        )
    assert result is not None and not isinstance(result, str)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    plan_index = next(
        index for index, event in enumerate(events) if event["event"] == "plan"
    )
    candidates_index = next(
        index for index, event in enumerate(events) if event["event"] == "candidates"
    )
    forwarded = events[plan_index + 1 : candidates_index]
    assert [event["event"] for event in forwarded] == ["test", "test"]
    assert [event["nodeid"] for event in forwarded] == [
        "pkg/test_a.py::test_one",
        "pkg/test_a.py::test_two",
    ]
    assert [event["phase"] for event in forwarded] == ["baseline", "baseline"]
    assert forwarded[0]["outcome"] == "passed"
    assert forwarded[0]["duration_s"] == 0.5
    assert forwarded[1]["outcome"] == "failed"
    assert forwarded[1]["duration_s"] == 5.0
    # RW-33: baseline only -- no candidate record carries a "test" event.
    candidate_events = [event for event in events if event["event"] == "candidate"]
    assert len(candidate_events) == 2
    assert all(event["event"] != "test" for event in candidate_events)


def test_forwarded_baseline_test_events_carry_setup_and_teardown_durations(tmp_path):
    """(B111 O9) Each forwarded baseline `test` event gains `setup_s` and
    `teardown_s` from the owner's `phase` records; the event count and the
    event vocabulary are unchanged."""
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    baseline_events_path = tmp_path / "baseline.ndjson"
    baseline_events_path.write_text(
        '{"event": "session_start", "t": 0, "pid": 7}\n'
        '{"event": "phase", "when": "setup", "nodeid": "t::one", "duration_s": 0.25, "t": 1, "pid": 7}\n'
        '{"event": "test", "when": "call", "nodeid": "t::one", "outcome": "passed", "duration_s": 0.5, "t": 2, "pid": 7}\n'
        '{"event": "phase", "when": "teardown", "nodeid": "t::one", "duration_s": 0.125, "t": 3, "pid": 7}\n'
        '{"event": "session_finish", "exitstatus": 0, "t": 4, "pid": 7}\n',
        encoding="utf-8",
    )

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_baseline_events_path=baseline_events_path,
        )
    assert result is not None and not isinstance(result, str)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    forwarded = [
        {key: value for key, value in event.items() if key not in ("emitted_at", "elapsed_s")}
        for event in events
        if event["event"] == "test"
    ]
    assert forwarded == [
        {
            "event": "test",
            "phase": "baseline",
            "nodeid": "t::one",
            "outcome": "passed",
            "duration_s": 0.5,
            "setup_s": 0.25,
            "teardown_s": 0.125,
        }
    ]


def test_candidate_progress_event_gains_tests_completed_from_its_own_events_file(
    tmp_path,
):
    """(B091/D-23, P7 A4) `tests_completed` is read back, per candidate,
    from that candidate's own liveness side file -- located via
    `assay.liveness.candidate_events_path`, the SAME free function a real
    `LivenessRunner` uses to name where IT writes, so this reader and that
    writer can never disagree about the path. This fake `process_runner`
    stands in for `LivenessRunner` and writes to the identical path a real
    one would, keyed off the SAME `cwd` `execute_plan` hands it -- proving
    the reader/writer path agreement, not just the counting logic alone.
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    events_dir = tmp_path / "liveness-candidates"

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        killed = "a = False" in text
        events_path = liveness.candidate_events_path(events_dir, Path(cwd))
        events_path.parent.mkdir(parents=True, exist_ok=True)
        test_count = 2 if killed else 1
        with events_path.open("w", encoding="utf-8") as stream:
            for index in range(test_count):
                stream.write(
                    json.dumps(
                        {
                            "event": "test",
                            "nodeid": f"pkg/test_flags.py::test_{index}",
                            "outcome": "failed" if killed else "passed",
                            "duration_s": 0.1,
                        }
                    )
                    + "\n"
                )
            stream.write(json.dumps({"event": "session_finish", "exitstatus": 0}) + "\n")
        return completed_process(
            list(argv), returncode=1 if killed else 0
        )

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_events_dir=events_dir,
        )
    assert result is not None and not isinstance(result, str)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    candidate_events = [event for event in events if event["event"] == "candidate"]
    assert len(candidate_events) == 2
    by_bucket = {
        event["outcome_bucket"]: event["tests_completed"] for event in candidate_events
    }
    assert by_bucket == {"killed": 2, "survived": 1}
    # A session_finish record must never be counted as a test.
    assert set(by_bucket.values()) == {2, 1}


def test_tests_completed_is_read_from_the_resolved_run_cwd_on_a_lane_declaring_cwd(
    tmp_path,
):
    """(B091 round-1 blocker B3) The regression the sibling test above is
    structurally incapable of seeing: it uses a lane with no `cwd`, where
    the writer's key (`resolve_run_cwd(project_root, plan)`, what
    `execute_plan` hands `LivenessRunner`) and the reader's old key
    (`snapshot.project_root`) coincide by accident.

    With `cwd = "sub"` declared they are two different directories. Before
    the fix the reader looked for a file the writer never wrote, and
    `count_test_events` returned `0` for EVERY candidate -- the one value
    `run_mutation`'s own contract and CONSUMERS' `candidate` row define as
    the opposite fact ("the plugin ran and genuinely saw no test"), so the
    defect reported a measurement it had not made.

    The fake `process_runner` writes to `liveness.candidate_events_path(
    events_dir, Path(cwd))` -- the SAME free function, fed the SAME `cwd`
    a real `LivenessRunner` is handed -- so this asserts reader/writer
    path AGREEMENT, not merely that some counter counted.
    """
    repo = GitRepo(path=tmp_path / "repo")
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    # Repo-top-relative, exactly like `MutationTarget.path` -- independent
    # of `cwd_declared`, which only moves where the COMMAND runs.
    repo.write("sub/pkg/flags.py", _TEXT)
    repo.commit_all("add flags under sub/")
    targets = (
        MutationTarget(path="sub/pkg/flags.py", text=_TEXT, lines=frozenset({2, 3})),
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    events_dir = tmp_path / "liveness-candidates"
    seen_cwds: list[Path] = []

    def decide(argv, *, env, cwd, timeout):
        seen_cwds.append(Path(cwd))
        if Path(cwd) == repo.path / "sub":
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        killed = "a = False" in text
        events_path = liveness.candidate_events_path(events_dir, Path(cwd))
        events_path.parent.mkdir(parents=True, exist_ok=True)
        with events_path.open("w", encoding="utf-8") as stream:
            for index in range(2 if killed else 1):
                stream.write(
                    json.dumps(
                        {
                            "event": "test",
                            "nodeid": f"pkg/test_flags.py::test_{index}",
                            "outcome": "failed" if killed else "passed",
                            "duration_s": 0.1,
                        }
                    )
                    + "\n"
                )
            stream.write(json.dumps({"event": "session_finish", "exitstatus": 0}) + "\n")
        return completed_process(list(argv), returncode=1 if killed else 0)

    lane = make_lane(argv=("pytest", "-q"), cwd="sub")
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=targets,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_events_dir=events_dir,
        )
    assert result is not None and not isinstance(result, str)
    # The lane really did run one directory down, for the baseline and for
    # every candidate -- otherwise this test would pass for the wrong reason.
    assert all(path.name == "sub" for path in seen_cwds)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    candidate_events = [event for event in events if event["event"] == "candidate"]
    assert len(candidate_events) == 2
    by_bucket = {
        event["outcome_bucket"]: event["tests_completed"] for event in candidate_events
    }
    assert by_bucket == {"killed": 2, "survived": 1}


def test_progress_writer_refuses_a_directory_destination_with_output_write_failed(
    tmp_path,
):
    """B031/A-320 round 2, blocker 2. A bad `--progress` destination -- most
    commonly an existing directory, which `--progress ""` resolves to (the
    CWD is itself a directory) -- used to raise a bare `IsADirectoryError`
    from `path.open("a")` here. Uncaught, that escaped as a plain `OSError`
    all the way up through `run_mutation` to `runner.run_lane`'s broad
    `except OSError:`, which relabels ANY escaped OSError as
    `ERROR`/`GIT_FAILED` -- a cause that has nothing to do with what
    actually happened; the exact mislabelled-cause class B032 was filed to
    close, reopened on this new flag. `progress_writer` now raises the same
    typed refusal `--verdict-json` gives for the identical mistake, naming
    the path -- so a consumer who calls it directly (never through the
    CLI's own early `validate_progress_destination` preflight, see
    test_environment_preflight.py) still gets an honest cause.
    """
    directory = tmp_path / "a-directory"
    directory.mkdir()

    with pytest.raises(AssayError) as excinfo:
        with mutation.progress_writer(directory):
            pass  # pragma: no cover - never reached; open() itself refuses

    assert excinfo.value.outcome is Outcome.ERROR
    assert excinfo.value.reason_code is ReasonCode.OUTPUT_WRITE_FAILED
    assert str(directory) in str(excinfo.value)


def test_progress_writer_refuses_when_its_parent_cannot_be_created(tmp_path):
    """Sibling of the directory-destination case above: the OTHER OSError
    site in `progress_writer` (`path.parent.mkdir(parents=True,
    exist_ok=True)`, needed because -- unlike `--verdict-json` -- a progress
    destination's parent tree is created on demand) gets the same typed
    refusal, not a bare `NotADirectoryError`.
    """
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    bad_path = blocker / "child" / "progress.jsonl"

    with pytest.raises(AssayError) as excinfo:
        with mutation.progress_writer(bad_path):
            pass  # pragma: no cover - never reached; mkdir() itself refuses

    assert excinfo.value.outcome is Outcome.ERROR
    assert excinfo.value.reason_code is ReasonCode.OUTPUT_WRITE_FAILED
    assert str(bad_path) in str(excinfo.value)


def test_resume_reuses_completed_records_without_rerunning(tmp_path):
    repo = _repo(tmp_path)
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    lane = make_lane(argv=("pytest", "-q"))
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    calls: list[str] = []

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        calls.append(text)
        if "a = False" in text:
            return completed_process(list(argv), returncode=1)
        return completed_process(list(argv), returncode=0)

    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        first = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            state_root=state_root,
            resume=True,
        )
    assert first.total == 2
    # (B066) records live directly under the caller's own state root now.
    assert len(list(state_root.glob("*.json"))) == 2
    assert len(calls) == 2

    calls.clear()
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        resumed = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("completed candidates must not run again")
            ),
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=None,
            state_root=state_root,
            resume=True,
        )

    assert calls == []
    assert resumed.total == 2
    assert {item.identity for item in first.killed} == {
        item.identity for item in resumed.killed
    }
    assert {item.identity for item in first.survived} == {
        item.identity for item in resumed.survived
    }


# --- B091/D-23, P7 A5: --rejudge / --rejudge-outcome -----------------------


def _seed_resumed_state(tmp_path, state_root, progress_path=None):
    """The exact two-candidate setup `test_resume_reuses_completed_records_
    without_rerunning` uses (one killed via `a = False`, one survived via
    `b = False`), factored out so every rejudge test below shares it rather
    than re-deriving the fixture. Returns `(repo, lane, scratch, baseline,
    first_result)`.
    """
    repo = _repo(tmp_path)
    lane = make_lane(argv=("pytest", "-q"))
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            return completed_process(list(argv), returncode=1)
        return completed_process(list(argv), returncode=0)

    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        first = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            state_root=state_root,
            resume=True,
        )
    assert first.total == 2
    assert len(first.killed) == 1 and len(first.survived) == 1
    return repo, lane, scratch, baseline, first


def _candidate_id_by_outcome_bucket(state_root: Path, outcome_bucket: str) -> str:
    """The persisted `candidate_id` (a sha256 hex digest -- what `--rejudge`
    actually takes) of the ONE record in *state_root* whose own
    `outcome_bucket` matches. `MutantOutcome.identity` is a DIFFERENT,
    tuple-shaped identity (path/span/hash/operator) -- not the digest
    string `run_mutation`'s resume mechanism keys records by -- so this
    reads the real candidate id back from the record itself rather than
    guessing at a conversion between the two.
    """
    matches = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in state_root.glob("*.json")
    ]
    matches = [record for record in matches if record["outcome_bucket"] == outcome_bucket]
    assert len(matches) == 1, matches
    return matches[0]["candidate_id"]


def test_rejudge_ids_drops_only_the_named_record_and_reexecutes_it(tmp_path):
    """(B091/D-23, P7 A5) `--rejudge <id>` drops exactly the named
    candidate's resume record before the store is consulted -- it
    re-executes against the CURRENT judging suite, proven here by a suite
    that now kills what the FIRST run recorded as `survived`, while the
    other, un-rejudged candidate resumes without re-executing at all.
    """
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    repo, lane, scratch, baseline, first = _seed_resumed_state(tmp_path, state_root)
    survived_id = _candidate_id_by_outcome_bucket(state_root, "survived")

    calls: list[str] = []

    def strengthened(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        calls.append(text)
        # A genuine test-suite strengthening: BOTH mutants would now be
        # killed if actually re-executed -- proving this is real execution,
        # never a replayed stale verdict.
        return completed_process(list(argv), returncode=1)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        rejudged = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=strengthened,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
            rejudge_ids=frozenset({survived_id}),
        )

    # Exactly one candidate re-executed -- the rejudged one.
    assert len(calls) == 1
    assert "b = False" in calls[0]
    assert rejudged.total == 2
    # The un-rejudged (killed) candidate resumed as-is; the rejudged one
    # (previously survived) is now ALSO killed, by real re-execution.
    assert len(rejudged.killed) == 2
    assert len(rejudged.survived) == 0
    assert {item.identity for item in first.killed}.issubset(
        {item.identity for item in rejudged.killed}
    )


def test_rejudge_outcome_drops_records_matching_the_named_bucket(tmp_path):
    """The same drop as `--rejudge`, selected by the record's own
    persisted `outcome_bucket` instead of an explicit id.
    """
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    repo, lane, scratch, baseline, first = _seed_resumed_state(tmp_path, state_root)

    calls: list[str] = []

    def strengthened(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        calls.append(text)
        return completed_process(list(argv), returncode=1)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        rejudged = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=strengthened,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
            rejudge_outcomes=frozenset({"survived"}),
        )

    assert len(calls) == 1
    assert "b = False" in calls[0]
    assert len(rejudged.killed) == 2
    assert len(rejudged.survived) == 0


def test_rejudge_ids_and_rejudge_outcomes_are_a_union(tmp_path):
    """Naming the SAME candidate through both selections at once is not an
    error and does not double-count it -- exercises both optional
    parameters together, each at a non-default value.
    """
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    repo, lane, scratch, baseline, first = _seed_resumed_state(tmp_path, state_root)
    survived_id = _candidate_id_by_outcome_bucket(state_root, "survived")

    calls: list[str] = []

    def strengthened(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        calls.append(str(cwd))
        return completed_process(list(argv), returncode=1)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        rejudged = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=strengthened,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
            rejudge_ids=frozenset({survived_id}),
            rejudge_outcomes=frozenset({"survived"}),
        )

    assert len(calls) == 1  # not re-executed twice for matching both.
    assert len(rejudged.killed) == 2


def test_rejudge_unknown_id_refuses_before_any_execution(tmp_path):
    """(B091/D-23, P7 A5, B088) An id that does not match any of THIS run's
    own current candidate identities -- a typo, or the mutant's own source
    bytes changed since the id was recorded -- refuses outright, before a
    single record is even loaded, rather than silently doing nothing.
    """
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    repo, lane, scratch, baseline, first = _seed_resumed_state(tmp_path, state_root)

    def must_not_run(argv, *, env, cwd, timeout):
        raise AssertionError("a refused rejudge must never execute anything")

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(
            mutation.InvalidRejudgeIdError,
            match="not present in this run's selected candidate set",
        ) as excinfo:
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=must_not_run,
                clock=lambda: datetime.now(timezone.utc),
                state_root=state_root,
                resume=True,
                rejudge_ids=frozenset({"0" * 64}),
            )
    assert excinfo.value.reason_code is ReasonCode.BAD_LANE_CONFIG


def test_resume_progress_event_gains_rejudged_total(tmp_path):
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    repo, lane, scratch, baseline, first = _seed_resumed_state(tmp_path, state_root)
    survived_id = _candidate_id_by_outcome_bucket(state_root, "survived")
    progress_path = tmp_path / ".assay" / "second.progress.jsonl"

    def strengthened(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        return completed_process(list(argv), returncode=1)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=strengthened,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            state_root=state_root,
            resume=True,
            rejudge_ids=frozenset({survived_id}),
        )

    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    resume_event = next(event for event in events if event["event"] == "resume")
    assert resume_event["resumed_total"] == 1
    assert resume_event["rejected_total"] == 0
    assert resume_event["rejudged_total"] == 1


def test_run_mutation_refuses_rejudge_ids_without_resume(tmp_path):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(ValueError, match="requires resume=True"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=decide,
                clock=lambda: datetime.now(timezone.utc),
                rejudge_ids=frozenset({"a" * 64}),
            )


def test_run_mutation_refuses_an_unknown_rejudge_outcome_bucket_name(tmp_path):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    state_root = tmp_path / "state-root"
    state_root.mkdir()

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(ValueError, match="unknown bucket"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=decide,
                clock=lambda: datetime.now(timezone.utc),
                state_root=state_root,
                resume=True,
                rejudge_outcomes=frozenset({"bogus"}),
            )


def test_resume_raises_on_a_state_record_whose_source_hash_contradicts_its_own_filename(
    tmp_path,
):
    """(B021) The record's filename IS its candidate id, which is itself
    derived from (among other things) the source hash -- so a record whose
    own `source_sha256` field disagrees with what its filename encodes is
    contradicting the identity it is filed under, which is corruption or
    hand-editing, never a routine event. A GENUINE source change never
    reaches this code path at all: it produces a different candidate id,
    hence a different filename, hence the old record is simply absent
    (silently reruns, as it always has). This test hand-tampers a record's
    `source_sha256` field while keeping its filename -- the exact shape of
    corruption, and the pre-B021 disposition here was backwards: it treated
    this as a silent rerun and, in doing so, was blind to tampering."""
    repo = _repo(tmp_path)
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    lane = make_lane(argv=("pytest", "-q"))
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            return completed_process(list(argv), returncode=1)
        return completed_process(list(argv), returncode=0)

    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
        )

    stale_path = next(state_root.glob("*.json"))
    stale = json.loads(stale_path.read_text(encoding="utf-8"))
    stale["source_sha256"] = "0" * 64
    stale_path.write_text(json.dumps(stale), encoding="utf-8")

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(mutation.MutationStateError, match="stale source_sha256"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=decide,
                clock=lambda: datetime.now(timezone.utc),
                state_root=state_root,
                resume=True,
            )


@pytest.mark.parametrize("delta", [1000, -1])
def test_resume_reruns_a_state_record_after_a_routine_schema_version_bump(tmp_path, delta):
    """(B021) The other half of the corrected disposition: `schema_version`
    is the one required key NOT folded into the candidate id, so it is the
    only one that can legitimately mismatch without the record being
    corrupt -- a routine bump of `MUTATION_STATE_SCHEMA_VERSION`. That must
    be a silent rerun (a cache miss), never a lane-wide failure -- the
    pre-B021 disposition raised here, which meant every consumer's existing
    resume store (`.assay/mutation-state/` then; wherever `--state-dir` puts
    it since B066) became `ERROR`/`UNREADABLE_ARTIFACT` on their very next
    `--resume` after an upgrade, until they manually deleted it."""
    repo = _repo(tmp_path)
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    lane = make_lane(argv=("pytest", "-q"))
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            return completed_process(list(argv), returncode=1)
        return completed_process(list(argv), returncode=0)

    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
        )

    stale_path = next(state_root.glob("*.json"))
    stale = json.loads(stale_path.read_text(encoding="utf-8"))
    stale["schema_version"] = stale["schema_version"] + delta
    stale_path.write_text(json.dumps(stale), encoding="utf-8")

    calls: list[str] = []

    def deciding_recorder(*args, **kwargs):
        text = (Path(kwargs["cwd"]) / "pkg" / "flags.py").read_text(encoding="utf-8")
        calls.append(text)
        return decide(*args, **kwargs)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=deciding_recorder,
            clock=lambda: datetime.now(timezone.utc),
            state_root=state_root,
            resume=True,
        )

    assert calls != [], "a schema_version bump must rerun, never fail the whole lane"
    assert result.total == 2


def test_operator_and_shard_selection_are_deterministic_and_disjoint(tmp_path):
    text = (
        "def f(x, y):\n"
        "    a = True\n"
        "    if not x:\n"
        "        c = x > y\n"
        "    d = bool(y)\n"
    )
    target = MutationTarget(path="pkg/mixed.py", text=text, lines=frozenset({2, 3, 4, 5, 6}))
    both = collect_mutation_sites(
        (target,),
            adapter=PythonAdapter(),
            operators=(
                "python:compare-swap",
                "python:bool-const-flip",
                "python:falsy-swap",
        ),
        limit=10,
    )
    assert isinstance(both, tuple) and len(both) >= 2
    filtered_only = collect_mutation_sites(
        (target,),
        adapter=PythonAdapter(),
        operators=("python:compare-swap",),
        limit=10,
    )
    assert {job.site.operator for job in filtered_only} == {"python:compare-swap"}

    identities = [mutation.candidate_id(job) for job in both]
    selected = {
        index: mutation.select_mutation_shard(identities, index=index, count=2)
        for index in range(2)
    }
    assert set(selected[0]).isdisjoint(selected[1])
    assert sorted(selected[0] + selected[1]) == list(range(len(both)))
    assert selected == {
        index: mutation_module.select_mutation_shard(identities, index=index, count=2)
        for index in range(2)
    }


def _shard_summary(index: int, count: int, candidate_ids: list[str]):
    return {
        "schema_version": 1,
        "lane": "package",
        "commit": "a" * 40,
        "shard_index": index,
        "shard_count": count,
        "candidate_ids": candidate_ids,
    }


def test_shard_merge_accepts_exact_disjoint_exhaustive_coverage():
    # These specific digests are not arbitrary: `merge_mutation_shards` now
    # (B012/B023 remediation) recomputes each candidate's own deterministic
    # shard assignment and refuses a document that claims the wrong one, so
    # "4" * 64 must actually assign to shard 0/2 and "1" * 64 to shard 1/2.
    ids = ["4" * 64, "1" * 64]
    merged = mutation_module.merge_mutation_shards(
        [_shard_summary(0, 2, ids[:1]), _shard_summary(1, 2, ids[1:])]
    )
    assert merged == tuple(ids)


@pytest.mark.parametrize(
    "documents",
    [
        lambda: [_shard_summary(0, 2, ["1" * 64]), _shard_summary(1, 2, ["1" * 64])],
        lambda: [_shard_summary(0, 2, ["1" * 64]), _shard_summary(1, 2, ["1" * 64]), _shard_summary(0, 2, [])],
        lambda: [_shard_summary(0, 2, ["1" * 64])],
    ],
)
def test_shard_merge_refuses_duplicate_or_missing_input(documents):
    with pytest.raises(mutation.MutationStateError):
        mutation_module.merge_mutation_shards(documents())


def test_mutation_carries_no_progress_artifact_field_anywhere(tmp_path):
    """B031/A-320: `mutation.progress_artifact` is GONE -- dataclass, wire
    payload and JSON Schema together, not left as an inert field.

    `8a2a4731` added it to the dataclass and the schema and never wrote a
    single producer for it, so every real verdict this build has ever emitted
    omitted it while `.assay/<lane>.progress.jsonl` sat on disk unreferenced.
    Its only schema-legal spelling was a repo-tree-relative path -- i.e.
    exactly the consumer-worktree location B006(b)/A-292 forbid and B031(a)
    reproduced as a live `DIRTY_TREE` defect. The progress destination is now
    named by the consumer (`assay run --progress PATH`), the way
    `--verdict-json`'s destination already is, and assay does not record a
    destination its caller chose.
    """
    import json as _json

    outcome = MutantOutcome(
        path="pkg/mod.py",
        lineno=1,
        start_byte=0,
        end_byte=1,
        replacement_sha256="0" * 64,
        operator="python:bool-const-flip",
        description="True->False",
    )
    assert "progress_artifact" not in Mutation.__dataclass_fields__
    with pytest.raises(TypeError):
        Mutation(
            candidate_count=1,
            total=1,
            killed=(outcome,),
            progress_artifact="../escape.jsonl",
        )
    payload = Mutation(candidate_count=1, total=1, killed=(outcome,)).to_dict()
    assert "progress_artifact" not in payload

    from conftest import SCHEMA_PATH

    assert "progress_artifact" not in SCHEMA_PATH.read_text(encoding="utf-8")
    del _json


def test_shard_candidate_ids_are_validated_for_disjointness_and_shape():
    candidate = mutation_module.candidate_id(
        collect_mutation_sites(
            _TARGETS,
            adapter=PythonAdapter(),
            operators=("python:bool-const-flip",),
            limit=1,
        )[0]
    )
    outcome = MutantOutcome(
        path="pkg/mod.py",
        lineno=1,
        start_byte=0,
        end_byte=1,
        replacement_sha256="0" * 64,
        operator="python:bool-const-flip",
        description="True->False",
    )
    payload = Mutation(
        candidate_count=1,
        total=1,
        killed=(outcome,),
        candidate_ids=(candidate,),
    )
    assert payload.to_dict()["candidate_ids"] == [candidate]

    with pytest.raises(ValueError, match="candidate_ids contains a duplicate"):
        Mutation(
            candidate_count=1,
            total=1,
            killed=(outcome,),
            candidate_ids=(candidate, candidate),
        )
    with pytest.raises(ValueError, match="candidate_ids entry must be"):
        Mutation(
            candidate_count=1,
            total=1,
            killed=(outcome,),
            candidate_ids=("short",),
        )


def test_per_candidate_budget_marks_one_mutant_and_continues(tmp_path):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            raise timeout_expired(cmd=list(argv), timeout=timeout)
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(budget_seconds=30.0),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            budget_per_candidate_seconds=0.05,
        )

    assert result is not None and not isinstance(result, str)
    assert len(result.budget_exceeded) == 1
    assert len(result.survived) == 1
    assert result.total == 2


# --- B524: the end record must not call unstarted work a budget failure ----


_THREE_TEXT = (
    "def flags():\n"
    "    a = True\n"
    "    b = True\n"
    "    c = True\n"
    "    return a, b, c\n"
)
_THREE_TARGETS = (
    MutationTarget(path="pkg/flags.py", text=_THREE_TEXT, lines=frozenset({2, 3, 4})),
)


class _DeadlineExecutor:
    """Dispatch position 0 (and only it), then report the lane deadline.

    `_execute_mutation_jobs` stops submitting the moment a worker reports
    BUDGET_EXCEEDED/LANE_TIMEOUT, so positions 1 and 2 are never dispatched --
    exactly CMRu's s4 attempt A shape (one candidate got a worker, the rest
    were still in the queue).
    """

    def __init__(self, error: AssayError) -> None:
        self.error = error
        self.submitted: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def submit(self, _function, position):
        self.submitted.append(position)
        future: Future = Future()
        future.set_exception(self.error)
        return future


def _three_site_repo(tmp_path):
    repo = GitRepo(path=tmp_path / "repo")
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write("pkg/flags.py", _THREE_TEXT)
    repo.commit_all("add flags")
    return repo


def test_end_event_splits_dispatched_budget_failures_from_never_started(tmp_path):
    """B524: one dispatched candidate hit the deadline; two never started.

    The bucket count alone (3) would report three budget failures. A reader
    triaging that number would go looking for three slow candidates that do
    not exist, so the terminal record states the split. Hand-collapsing the
    two counters (reporting `buckets.budget_exceeded` as the dispatched count,
    or as the unstarted count) makes this test fail.
    """
    repo = _three_site_repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    assert baseline.outcome is Outcome.PASS
    deadline_error = AssayError(
        "native R2 candidate reached the lane deadline",
        outcome=Outcome.BUDGET_EXCEEDED,
        reason_code=ReasonCode.LANE_TIMEOUT,
    )
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_THREE_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            executor_factory=lambda _jobs: _DeadlineExecutor(deadline_error),
        )

    assert result is not None and not isinstance(result, str)
    assert len(result.budget_exceeded) == 3

    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    end = events[-1]
    assert end["event"] == "end"
    assert end["buckets"]["budget_exceeded"] == 3
    assert end["budget_exceeded_dispatched"] == 1
    assert end["budget_exceeded_unstarted"] == 2
    assert (
        end["budget_exceeded_dispatched"] + end["budget_exceeded_unstarted"]
        == end["buckets"]["budget_exceeded"]
    )


@pytest.mark.parametrize(
    ("counted", "unstarted", "message"),
    [
        (3, 4, "inconsistent"),
        (3, -1, "invalid unstarted count"),
        (3, True, "invalid unstarted count"),
        (3, 1.0, "invalid unstarted count"),
    ],
)
def test_budget_exceeded_split_refuses_an_impossible_split(
    counted, unstarted, message
):
    """The split is checked against the bucket's own count, never clamped.

    A diagnostic that silently clamps would publish an inverted split -- more
    never-started candidates than the bucket records -- which claims work the
    verdict never recorded.
    """
    with pytest.raises(mutation.MutationStateError, match=message):
        mutation_module._budget_exceeded_split(counted, unstarted)


def test_budget_exceeded_split_passes_a_consistent_pair_through():
    assert mutation_module._budget_exceeded_split(3, 2) == (1, 2)
    assert mutation_module._budget_exceeded_split(0, 0) == (0, 0)
    assert mutation_module._budget_exceeded_split(2, 0) == (2, 0)


def test_end_event_reports_every_dispatched_candidate_as_dispatched(tmp_path):
    """The other direction: real per-candidate timeouts are ALL dispatched.

    Three candidates each got a worker and each timed out. Nothing was left
    in the queue, so the split must say 3 dispatched and 0 unstarted -- a
    producer that always reports the mask as "unstarted" fails here instead
    of passing the test above.
    """
    repo = _three_site_repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        raise timeout_expired(cmd=list(argv), timeout=timeout)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    assert baseline.outcome is Outcome.PASS
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_THREE_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            budget_per_candidate_seconds=1.0,
        )

    assert result is not None and not isinstance(result, str)
    assert len(result.budget_exceeded) == 3
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    end = events[-1]
    assert end["event"] == "end"
    assert end["budget_exceeded_dispatched"] == 3
    assert end["budget_exceeded_unstarted"] == 0


# --- B091/D-23: judge candidates by progress, not by time (A1) -------------


def test_auto_budget_per_candidate_seconds_formula():
    """(B091/D-23) `max(3 x baseline, baseline + 60s)` -- both regimes."""
    # A slow baseline: 3x dominates (3*100=300 > 100+60=160).
    assert mutation_module.auto_budget_per_candidate_seconds(100.0) == 300.0
    # A near-instant baseline: the +60s floor dominates (3*1=3 < 1+60=61).
    assert mutation_module.auto_budget_per_candidate_seconds(1.0) == 61.0
    # The exact crossover (3x == x+60 at x=30) -- either formula agrees.
    assert mutation_module.auto_budget_per_candidate_seconds(30.0) == 90.0
    assert mutation_module.auto_budget_per_candidate_seconds(0.0) == 60.0


def test_baseline_wall_seconds_reads_started_and_ended():
    baseline_plan = make_plan(make_lane(argv=("pytest", "-q")))
    result = CommandResult(
        plan=baseline_plan,
        outcome=Outcome.PASS,
        reason_code=None,
        returncode=0,
        started="2026-09-12T00:00:00+00:00",
        ended="2026-09-12T00:01:30+00:00",
    )
    assert mutation_module.baseline_wall_seconds(result) == 90.0


def test_run_mutation_auto_budget_is_derived_and_drives_enforcement(tmp_path):
    """(B091/D-23, A1) `budget_per_candidate_auto=True` derives the number
    from the measured baseline, uses it to bound every candidate exactly as
    an explicit duration would, and reports it back on both the `plan`
    progress event and `Mutation.budget_per_candidate_derived_s` -- one
    computation, read twice, never two independent ones.
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    candidate_timeouts: list[float | None] = []

    def decide(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        candidate_timeouts.append(timeout)
        text = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in text:
            raise timeout_expired(cmd=list(argv), timeout=timeout)
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    assert baseline.outcome is Outcome.PASS
    expected = mutation_module.auto_budget_per_candidate_seconds(
        mutation_module.baseline_wall_seconds(baseline)
    )
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(budget_seconds=180.0),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            budget_per_candidate_auto=True,
            progress_artifact=progress_path,
        )

    assert result is not None and not isinstance(result, str)
    # This fake runner proves the derived timeout is delivered and reported;
    # AP-5 retries the one budget-exceeded candidate once, while the surviving
    # candidate runs once. The real-child test below separately proves that
    # each child wait enforces the timeout.
    assert len(result.budget_exceeded) == 1
    assert len(result.survived) == 1
    assert result.budget_per_candidate_derived_s == expected
    assert candidate_timeouts == [expected, expected, expected]

    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    plan_event = next(event for event in events if event["event"] == "plan")
    assert plan_event["derived"] is True
    assert plan_event["budget_per_candidate_s"] == expected
    assert plan_event["baseline_s"] >= 0.0


def test_auto_budget_timeout_terminates_a_real_candidate_child(tmp_path, monkeypatch):
    """The auto-derived timeout bounds a real child process tree.

    Keep the derived value short in this boundary test; the independent
    formula test above pins the shipped derivation. The blocked candidate
    starts a detached descendant and records its PID before waiting forever;
    the isolated runner must time out the leader, then kill and reap that
    descendant before returning. The candidate remains budget_exceeded after
    cleanup because the leader was killed by its budget, not a normally
    completed process-tree leak. A five-second candidate bound gives the child
    interpreter time to start under host load.
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "real-child.progress.jsonl"
    derived_timeout = 5.0
    monkeypatch.setattr(
        mutation_module,
        "auto_budget_per_candidate_seconds",
        lambda baseline_s: derived_timeout,
    )
    pid_file = tmp_path / "detached-child.pid"
    script = (
        "from pathlib import Path\n"
        "import signal, subprocess, sys\n"
        "source = Path('pkg/flags.py').read_text(encoding='utf-8')\n"
        "if 'a = False' in source:\n"
        "    signal.alarm(60)\n"
        "    descendant = subprocess.Popen([sys.executable, '-c', "
        "'import os,time; os.setsid(); time.sleep(600)'], "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"    with Path({str(pid_file)!r}).open('a', encoding='ascii') as output:\n"
        "        output.write(str(descendant.pid) + '\\n')\n"
        "    signal.pause()\n"
        "else:\n"
        "    print('FAST', flush=True)\n"
    )
    lane = make_lane(argv=(sys.executable, "-c", script))
    candidate_timeouts: list[float | None] = []
    def still_running(pid: int) -> bool:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        except (FileNotFoundError, ProcessLookupError):
            return False
        # A zombie has exited and cannot consume CPU or block the gate.
        return stat.rsplit(")", 1)[1].lstrip()[0] != "Z"

    def run_real_candidate(argv, *, env, cwd, timeout):
        if Path(cwd) == repo.path:
            return completed_process(list(argv), returncode=0)
        candidate_timeouts.append(timeout)
        return isolated_process_runner(argv, env=env, cwd=cwd, timeout=timeout)

    baseline = execute_command(
        lane, cwd=repo.path, process_runner=run_real_candidate
    )
    assert baseline.outcome is Outcome.PASS
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(budget_seconds=120.0),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=run_real_candidate,
            clock=lambda: datetime.now(timezone.utc),
            budget_per_candidate_auto=True,
            progress_artifact=progress_path,
        )

    assert result is not None and not isinstance(result, str)
    assert len(result.crashed) == 0
    assert len(result.budget_exceeded) == 1
    assert len(result.survived) == 1
    assert result.budget_per_candidate_derived_s == derived_timeout
    # One candidate survives; the timed-out candidate runs twice under AP-5.
    assert candidate_timeouts == [derived_timeout, derived_timeout, derived_timeout]
    assert pid_file.is_file(), "candidate did not start its detached children"
    descendant_pids = [
        int(line)
        for line in pid_file.read_text(encoding="ascii").splitlines()
    ]
    assert len(descendant_pids) == 2
    assert all(not still_running(pid) for pid in descendant_pids), (
        "isolated runner returned while a detached candidate descendant lived"
    )
    assert result.budget_exceeded[0].process_tree_evidence is not None
    assert result.budget_exceeded[0].process_tree_evidence.leader_status == "timeout-killed"
    assert result.budget_exceeded[0].process_tree_evidence.outliving_descendants >= 1


def test_run_mutation_refuses_auto_and_an_explicit_seconds_together(tmp_path):
    """(B091/D-23) The two are mutually exclusive: exactly one source for
    the number that both bounds every candidate and is reported back.
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(ValueError, match="two sources for the one number"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=decide,
                clock=lambda: datetime.now(timezone.utc),
                budget_per_candidate_seconds=5.0,
                budget_per_candidate_auto=True,
            )


def test_run_mutation_refuses_a_non_boolean_auto_flag(tmp_path):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(ValueError, match="budget_per_candidate_auto must be a boolean"):
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(),
                targets=_TARGETS,
                adapter=PythonAdapter(),
                jobs=1,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=decide,
                clock=lambda: datetime.now(timezone.utc),
                budget_per_candidate_auto="yes",  # type: ignore[arg-type]
            )


@pytest.mark.parametrize(
    "declared,expected",
    [
        (None, None),
        ("auto", None),
        ("none", None),
        ("45s", 45.0),
    ],
)
def test_declared_budget_per_candidate_seconds_treats_auto_and_none_as_unknown(
    declared, expected, tmp_path
):
    """(B091/D-23) `runner._declared_budget_per_candidate_seconds` backs the
    progress `run` header, emitted before any baseline has run -- an omitted
    key and the explicit `"auto"`/`"none"` spellings are all honestly
    unknown/absent THERE (the real auto number is reported later, by the
    `plan` event); only an explicit duration is a real number this early.
    """
    from assay import runner as runner_module

    mutation_config = MutationConfig(
        jobs=1,
        max_mutants=10,
        operators=("python:compare-swap",),
        budget_per_candidate=declared,
    )
    judge = make_r2_judge(
        source_root_paths=(tmp_path / "pkg",), mutation=mutation_config
    )
    lane = make_lane(rigor=("R0", "R2"), judge=judge)
    assert runner_module._declared_budget_per_candidate_seconds(lane) == expected


def test_plan_event_reports_none_derived_false_when_budget_per_candidate_is_unset(
    tmp_path,
):
    """Neither `budget_per_candidate_seconds` nor `budget_per_candidate_auto`
    passed at all (the legacy direct-call shape) -- the `plan` event still
    fires, honestly reporting no bound and `derived: false`.
    """
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
        )
    assert result is not None and not isinstance(result, str)
    assert result.budget_per_candidate_derived_s is None
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    plan_event = next(event for event in events if event["event"] == "plan")
    assert plan_event["budget_per_candidate_s"] is None
    assert plan_event["derived"] is False


def test_plan_reports_candidates_without_executing(tmp_path):
    project = Project(root=tmp_path / "proj")
    project.root.mkdir()
    (project.root / "pkg").mkdir()
    (project.root / "pkg" / "flags.py").write_text(_TEXT, encoding="utf-8")
    repo = GitRepo(path=project.root)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write(
        "assay.toml",
        """
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "-q"]
env = { MOCK_MODE = "true" }
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["pkg"]
base = "base"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
budget_per_candidate = "30s"
""",
    )
    repo.write("pkg/flags.py", _TEXT)
    repo.commit_all("add flags")
    repo.git("checkout", "-q", "-b", "base")
    repo.write("pkg/flags.py", _TEXT.replace("a = True", "a = False"))
    repo.commit_all("base flag")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/flags.py", _TEXT)
    repo.write("pkg/extra.py", "value = 1\n")
    repo.commit_all("restore flag and add extra")

    from assay.cli import main

    out = io.StringIO()
    exit_code = main(["plan", "--json", "package", "--file", str(project.root / "assay.toml")], stdout=out)
    payload = json.loads(out.getvalue())

    # B030/A-319. This fixture genuinely yields ONE `python:bool-const-flip`
    # candidate (`pkg/flags.py`'s `a = True`, restored on `feature` against a
    # `base` that flipped it) -- the assertions below asserted `0`/`{}`/`[]`
    # until B030, having been written to match observed output rather than
    # the requirement, and so froze `_cmd_plan`'s phantom-scratch-root bug as
    # correct behaviour. The one candidate here is the SAME candidate a real
    # `assay run` of this lane kills.
    assert exit_code == 0
    assert payload["status"] == "ok"
    assert payload["candidate_count"] == 1
    assert payload["by_operator"] == {"python:bool-const-flip": 1}
    assert payload["by_file"] == {"pkg/flags.py": 1}
    assert payload["estimated_serial_seconds"] == 30.0
    assert payload["estimated_wall_seconds"] == 30.0
    assert [candidate["path"] for candidate in payload["candidates"]] == ["pkg/flags.py"]
    assert [candidate["operator"] for candidate in payload["candidates"]] == [
        "python:bool-const-flip"
    ]
    assert [candidate["description"] for candidate in payload["candidates"]] == [
        "True->False"
    ]
    assert len(payload["candidates"][0]["id"]) == 64
    # The SAME identity `assay.mutation.candidate_id` derives for the job a
    # real run of this lane executes -- plan's answer is the run's answer,
    # which is the whole point of the verb.
    from assay import mutation as _mutation
    from assay.adapters.python import PythonAdapter

    source = (project.root / "pkg" / "flags.py").read_text(encoding="utf-8")
    target = _mutation.MutationTarget(
        path="pkg/flags.py",
        text=source,
        lines=frozenset(range(1, source.count("\n") + 2)),
    )
    jobs = _mutation.collect_mutation_sites(
        (target,),
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=11,
    )
    assert payload["candidates"][0]["id"] == _mutation.candidate_id(jobs[0])


def test_plan_whole_target_lane_plans_its_declared_target(tmp_path):
    """B030/A-319's second oracle: a `mode = "whole_target"` lane must PLAN,
    not fail naming a scratch directory that never existed.

    Before the fix this refused with `ERROR`/`BAD_LANE_CONFIG`: "mutation
    target 'pkg/flags.py' is outside judge.source_roots
    ['/tmp/assay-plan-seed-.../unused/pkg']".
    """
    project = Project(root=tmp_path / "proj")
    project.root.mkdir()
    (project.root / "pkg").mkdir()
    (project.root / "pkg" / "flags.py").write_text(_TEXT, encoding="utf-8")
    repo = GitRepo(path=project.root)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write(
        "assay.toml",
        """
schema_version = 2

[lanes.whole]
scope = "S1"
rigor = ["R0", "R1", "R2"]
enforcement = "gate"
argv = ["pytest", "-q"]
env = { MOCK_MODE = "true" }
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.whole.isolation]
snapshot_selection = "repository"

[lanes.whole.judge]
language = "python"
source_roots = ["pkg"]
fail_under = 0.0
allow_excluded = false
require_branch = false
mode = "whole_target"
# No `base`: B033/A-325 refuses it as inert config on a whole-target lane at
# every rigor, R2 included -- neither tier resolves a comparison commit.
targets = ["pkg/flags.py"]

[lanes.whole.judge.coverage]
format = "cobertura"
artifact = "cov.xml"

[lanes.whole.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
""",
    )
    repo.write("pkg/flags.py", _TEXT)
    repo.commit_all("add flags")
    repo.git("checkout", "-q", "-b", "base")
    repo.git("checkout", "-q", "-b", "feature")

    from assay.cli import main

    out = io.StringIO()
    exit_code = main(["plan", "--json", "whole", "--file", str(project.root / "assay.toml")], stdout=out)
    payload = json.loads(out.getvalue())

    assert exit_code == 0
    assert payload["status"] == "ok"
    # BOTH of `_TEXT`'s bool constants: whole-target mode judges the whole
    # declared file, not a diff's changed lines (the diff-mode fixture above
    # sees only the one restored line).
    assert payload["candidate_count"] == 2
    assert payload["by_file"] == {"pkg/flags.py": 2}


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("pkg/tests/test_flags.py", "is a test path"),
        ("pkg/notes.md", "not adapter-recognised source"),
        ("pkg/gone.py", "does not exist as a regular file"),
        # Round-2 review: R2 had no symlink gate of its own and fell through
        # to `read_regular_file`, which refuses a symlink as
        # ERROR/GIT_FAILED -- a repository failure for what is a lane-config
        # mistake. R1 has always named it; R2 now does too, first, before
        # anything that resolves.
        ("pkg/alias.py", "is a symlink"),
    ],
)
def test_a_whole_target_entry_that_fails_a_gate_is_refused_not_dropped(
    tmp_path, target, expected
):
    """B033/A-325: `_mutation_targets_whole` used to `continue` silently past
    an excluded directory, a non-matching source glob and a test path, so a
    lane declaring two targets could report PASS having mutated one -- and
    nothing in the verdict named the other. It now refuses by name, exactly
    as R1's `evaluate._resolve_whole_target` always did. Driven through
    `assay plan`, which calls the same resolver.
    """
    project = Project(root=tmp_path / "proj")
    project.root.mkdir()
    (project.root / "pkg").mkdir()
    (project.root / "pkg" / "tests").mkdir()
    (project.root / "pkg" / "flags.py").write_text(_TEXT, encoding="utf-8")
    (project.root / "pkg" / "tests" / "test_flags.py").write_text(
        _TEXT, encoding="utf-8"
    )
    (project.root / "pkg" / "notes.md").write_text("notes\n", encoding="utf-8")
    (project.root / "pkg" / "alias.py").symlink_to("flags.py")
    repo = GitRepo(path=project.root)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write(
        "assay.toml",
        f"""
schema_version = 2

[lanes.whole]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "-q"]
env = {{ MOCK_MODE = "true" }}
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.whole.isolation]
snapshot_selection = "repository"

[lanes.whole.judge]
language = "python"
source_roots = ["pkg"]
mode = "whole_target"
targets = ["pkg/flags.py", "{target}"]

[lanes.whole.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
""",
    )
    repo.commit_all("add sources")

    from assay.cli import main

    out = io.StringIO()
    err = io.StringIO()
    exit_code = main(
        ["plan", "--json", "whole", "--file", str(project.root / "assay.toml")],
        stdout=out,
        stderr=err,
    )

    assert exit_code != 0
    message = err.getvalue()
    assert "BAD_LANE_CONFIG" in message
    assert expected in message
    # The refusal NAMES the declared target -- the whole point: a bare
    # BAD_LANE_CONFIG leaves the consumer guessing which of N entries failed.
    assert target in message


def _write_plan_fixture(
    tmp_path: Path, *, budget_per_candidate_line: str = 'budget_per_candidate = "30s"\n'
) -> Path:
    """Same fixture as `test_plan_reports_candidates_without_executing`,
    factored out so the `--shard`/`--operators` CLI-level tests below don't
    duplicate its setup. *budget_per_candidate_line* defaults to the
    original explicit "30s" so every pre-existing caller is byte-unchanged;
    B091/D-23 callers pass `""` (omitted) or an explicit `"auto"`/`"none"`
    line instead.
    """
    project = Project(root=tmp_path / "proj")
    project.root.mkdir()
    (project.root / "pkg").mkdir()
    (project.root / "pkg" / "flags.py").write_text(_TEXT, encoding="utf-8")
    repo = GitRepo(path=project.root)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    repo.write(
        "assay.toml",
        """
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "-q"]
env = { MOCK_MODE = "true" }
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["pkg"]
base = "base"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
"""
        + budget_per_candidate_line,
    )
    repo.write("pkg/flags.py", _TEXT)
    repo.commit_all("add flags")
    repo.git("checkout", "-q", "-b", "base")
    repo.write("pkg/flags.py", _TEXT.replace("a = True", "a = False"))
    repo.commit_all("base flag")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/flags.py", _TEXT)
    repo.write("pkg/extra.py", "value = 1\n")
    repo.commit_all("restore flag and add extra")
    return project.root / "assay.toml"


def test_plan_accepts_a_valid_shard(tmp_path):
    """(B012 remediation) `assay plan --shard` has its own dry bounds-check
    block, independent of `assay run`'s -- exercised here through the
    installed CLI at the zero-based index the config/schema/docs all use."""
    from assay.cli import main

    path = _write_plan_fixture(tmp_path)
    out = io.StringIO()
    exit_code = main(["plan", "--json", "package", "--shard", "0/2", "--file", str(path)], stdout=out)
    payload = json.loads(out.getvalue())
    assert exit_code == 0
    assert payload["shard"] == "0/2"


def test_plan_accepts_a_valid_operator_override(tmp_path):
    from assay.cli import main

    path = _write_plan_fixture(tmp_path)
    out = io.StringIO()
    exit_code = main(
        [
            "plan",
            "--json",
            "package",
            "--operators",
            "python:bool-const-flip",
            "--file",
            str(path),
        ],
        stdout=out,
    )
    payload = json.loads(out.getvalue())
    assert exit_code == 0
    assert payload["status"] == "ok"
    assert "python:bool-const-flip" in payload["by_operator"]


def test_plan_refuses_an_out_of_range_shard_with_a_clean_exit_not_a_crash(tmp_path):
    """(B012 remediation, D-6) The dry bounds-check call in `_cmd_plan` used
    to sit outside any try/except, so an out-of-range `--shard` raised a
    bare `ValueError` uncaught by `main()`'s `except AssayError` -- a
    traceback, not an exit code."""
    from assay.cli import main

    path = _write_plan_fixture(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    exit_code = main(["plan", "--json", "package", "--shard", "5/2", "--file", str(path)], stdout=out, stderr=err)
    assert exit_code != 0
    assert "shard index 5 is outside" in err.getvalue()
    assert out.getvalue() == ""


def test_plan_refuses_a_malformed_shard_spelling(tmp_path):
    from assay.cli import main

    path = _write_plan_fixture(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    exit_code = main(["plan", "--json", "package", "--shard", "not-a-shard", "--file", str(path)], stdout=out, stderr=err)
    assert exit_code != 0
    assert "--shard must have the form INDEX/COUNT" in err.getvalue()


def test_plan_refuses_an_unknown_operator_with_a_clean_exit_not_a_crash(tmp_path):
    """(B012 remediation, D-6) `_cmd_plan`'s own `--operators` validation
    raises `LaneConfigError` too -- confirming the missing import fix covers
    both `_cmd_run` and `_cmd_plan`, which validate independently."""
    from assay.cli import main

    path = _write_plan_fixture(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    exit_code = main(
        ["plan", "--json", "package", "--operators", "bogus:does-not-exist", "--file", str(path)],
        stdout=out,
        stderr=err,
    )
    assert exit_code != 0
    assert "unknown mutation operators" in err.getvalue()


def test_plan_config_requires_a_duration(tmp_path):
    project = Project(root=tmp_path / "proj")
    project.root.mkdir()
    (project.root / "pkg").mkdir()
    project.write(
        """
schema_version = 2

[lanes.package]
scope = "S1"
rigor = ["R0", "R2"]
enforcement = "gate"
argv = ["pytest", "-q"]
env = { MOCK_MODE = "true" }
env_passthrough = ["PATH"]
budget = "5m"
allow_argv_append = false

[lanes.package.isolation]
snapshot_selection = "repository"

[lanes.package.judge]
language = "python"
source_roots = ["pkg"]
base = "main"

[lanes.package.judge.mutation]
jobs = 1
max_mutants = 10
operators = ["python:bool-const-flip"]
budget_per_candidate = "nonsense"
"""
    )
    from assay.config import load_lane_file

    with pytest.raises(LaneConfigError, match="budget_per_candidate"):
        load_lane_file(project.root / "assay.toml")


@pytest.mark.parametrize(
    "budget_per_candidate_line", ["", 'budget_per_candidate = "auto"\n', 'budget_per_candidate = "none"\n']
)
def test_plan_estimates_with_the_60s_fallback_for_every_non_duration_spelling(
    tmp_path, budget_per_candidate_line
):
    """(B091/D-23) `assay plan` never executes anything, so it cannot measure
    the baseline "auto" would derive from -- an omitted key, an explicit
    "auto", and the explicit "none" opt-out must all fall back to the same
    60s-per-candidate ESTIMATE an undeclared bound always used, rather than
    crashing inside `parse_duration` on a spelling that was never a
    duration.
    """
    from assay.cli import main

    path = _write_plan_fixture(
        tmp_path, budget_per_candidate_line=budget_per_candidate_line
    )
    out = io.StringIO()
    exit_code = main(["plan", "--json", "package", "--file", str(path)], stdout=out)
    assert exit_code == 0
    payload = json.loads(out.getvalue())
    assert payload["status"] == "ok"
    # 1 candidate x 60s fallback, / 1 native-R2 worker for the wall estimate.
    assert payload["estimated_serial_seconds"] == 60.0
    assert payload["estimated_wall_seconds"] == 60.0


# --- (P4/S3) the `plan` record discloses which budget regime applied ------


def _plan_event_for(tmp_path, *, armed: bool) -> dict:
    """One sweep's `plan` progress record, with the caller's arming decision
    (the runner's own, passed through) and its two derived figures."""
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"

    def decide(argv, *, env, cwd, timeout):
        return completed_process(list(argv), returncode=0)

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(lane, cwd=repo.path, process_runner=decide)
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(),
            targets=_TARGETS,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            progress_artifact=progress_path,
            liveness_watch_armed=armed,
            liveness_watch_reason=(
                "armed" if armed else "baseline-produced-no-plugin-events"
            ),
            liveness_cpu_without_progress_bound_s=70.0 if armed else None,
            liveness_per_test_baseline_s={"t": 1.0} if armed else None,
            budget_per_candidate_seconds=30.0,
        )
    assert result is not None and not isinstance(result, str)
    events = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    return next(event for event in events if event["event"] == "plan")


def test_plan_discloses_an_armed_advisory_budget(tmp_path):
    """ARMED: the stream states the role in so many words, names the reason,
    and carries the two bounds the candidate was actually watched by -- a
    reader of ONLY this stream learns how the run was judged, before the
    first candidate line arrives.
    """
    plan = _plan_event_for(tmp_path, armed=True)
    bound = plan["progress_bound"]
    assert bound["armed"] is True
    assert bound["reason"] == "armed"
    assert bound["budget_per_candidate_role"] == "advisory"
    assert bound["cpu_without_progress_s"] == 70.0
    assert bound["per_test_baseline_tests"] == 1
    # The budget is still DISCLOSED (it exists, it is merely advisory): the
    # number is not hidden just because it no longer stops anything.
    assert plan["budget_per_candidate_s"] == 30.0


def test_plan_discloses_a_binding_budget_with_its_reason(tmp_path):
    """NOT ARMED: the same record says the budget binds, names WHY the watch
    could not be armed, and never fabricates the two figures it did not use."""
    plan = _plan_event_for(tmp_path, armed=False)
    bound = plan["progress_bound"]
    assert bound["armed"] is False
    assert bound["reason"] == "baseline-produced-no-plugin-events"
    assert bound["budget_per_candidate_role"] == "binding"
    assert bound["cpu_without_progress_s"] is None
    assert bound["per_test_baseline_tests"] is None
    assert plan["budget_per_candidate_s"] == 30.0


@pytest.mark.parametrize(
    "pressure_credit_active",
    [True, False],
    ids=("comparable-pressure", "wall-fallback"),
)
def test_no_progress_wall_stop_is_unclassified_and_retried_on_resume(
    tmp_path, pressure_credit_active
):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    calls = []

    def stop_without_progress(argv, *, env, cwd, timeout):
        calls.append(timeout)
        raise liveness.LivenessNoProgressWallExpired(
            argv,
            timeout=timeout,
            wall_seconds=48.25,
            eligible_seconds=12.75 if pressure_credit_active else 0.0,
            wall_bound_s=48.0,
            pressure_credit_active=pressure_credit_active,
            output=b"",
            stderr=b"",
        )

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(
        lane,
        cwd=repo.path,
        process_runner=lambda argv, *, env, cwd, timeout: completed_process(
            list(argv), returncode=0
        ),
    )
    for resume in (False, True):
        with prepared_snapshot(repo, scratch_root=scratch) as prepared:
            with pytest.raises(AssayError) as excinfo:
                run_mutation(
                    baseline=baseline,
                    prepared=prepared,
                    plan=make_plan(lane),
                    deadline=make_deadline(budget_seconds=180.0),
                    targets=_TARGETS,
                    adapter=PythonAdapter(),
                    jobs=1,
                    max_mutants=10,
                    operators=("python:bool-const-flip",),
                    process_runner=stop_without_progress,
                    clock=lambda: datetime.now(timezone.utc),
                    budget_per_candidate_seconds=12.0,
                    liveness_watch_armed=True,
                    liveness_cpu_without_progress_bound_s=12.0,
                    liveness_per_test_baseline_s={},
                    progress_artifact=progress_path,
                    state_root=state_root,
                    resume=resume,
                )
        error = excinfo.value
        assert error.outcome is Outcome.BUDGET_EXCEEDED
        assert error.reason_code is ReasonCode.LANE_TIMEOUT
        assert "candidate " in str(error)
        assert "48.2 wall seconds" in str(error)
        assert (
            "12.8 eligible seconds" if pressure_credit_active else "0.0 eligible seconds"
        ) in str(error)
        assert "48.0s" in str(error)
        assert (
            "pressure-credited eligible time"
            if pressure_credit_active
            else "wall time before comparable pressure data"
        ) in str(error)
        assert "attempt is unclassified" in str(error)
        assert "a candidate with no saved record runs again" in str(error)
        # A second resume reaches the same command because the interrupted
        # attempt wrote no candidate result or budget/hung bucket.
        assert not list(state_root.rglob("*.json"))

    assert len(calls) == 2
    progress = [
        json.loads(line)
        for line in progress_path.read_text(encoding="utf-8").splitlines()
    ]
    assert not any(event.get("event") == "candidate" for event in progress)


def test_real_liveness_stop_drains_parallel_peer_and_resume_retries_missing_identity(
    tmp_path, monkeypatch
):
    """The real execute_plan path maps a liveness stop and drains jobs=2.

    Synthetic process handles and a virtual clock make both candidates' run
    order deterministic. The first candidate reaches LivenessRunner's wall
    stop; the already-dispatched peer then completes and persists before the
    fatal result is raised. Resume dispatches the stopped identity again.
    """
    from assay import _window_host, runner as runner_module

    repo = _three_site_repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    events_dir = tmp_path / "liveness-candidates"
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(
        lane,
        cwd=repo.path,
        process_runner=lambda argv, *, env, cwd, timeout: completed_process(
            list(argv), returncode=0
        ),
    )
    all_jobs = mutation_module.collect_mutation_sites(
        _THREE_TARGETS,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=10,
    )
    assert isinstance(all_jobs, tuple) and len(all_jobs) == 3
    candidate_ids = [mutation_module.candidate_id(job) for job in all_jobs]

    class _Clock:
        def __init__(self):
            self.t = 0.0

        def now(self):
            return self.t

        def advance(self, duration):
            self.t += duration

    class _Proc:
        def __init__(self, pid):
            self.pid = pid
            self.returncode = None

        def finish(self, returncode):
            self.returncode = returncode

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            return self.returncode

    active = {"state": None, "pass": 1}
    candidate_states = {}
    next_pid = 8100
    timeline = []

    def window_clock():
        state = active["state"]
        assert state is not None
        return state["clock"].now()

    def window_sleep(duration):
        state = active["state"]
        assert state is not None
        state["clock"].advance(duration)

    def fake_popen(argv, *, env, cwd, stdout, stderr, start_new_session, **_kwargs):
        nonlocal next_pid
        next_pid += 1
        state = active["state"]
        assert state is not None
        state["proc"] = _Proc(next_pid)
        return state["proc"]

    def cpu_reader(_pid):
        state = active["state"]
        assert state is not None
        clock = state["clock"]
        proc = state["proc"]
        assert proc is not None
        if not (state["candidate"] == "stopped" and state["pass"] == 1):
            if clock.t >= 3.0 and proc.returncode is None:
                proc.finish(0)
                timeline.append((state["pass"], state["candidate"], "peer-complete"))
        return 0.0

    def unavailable_resources(_pid):
        return {
            "schema_version": 1,
            "status": "unavailable",
            "reason": "scripted-unreadable-pressure",
        }

    liveness_runner = liveness.LivenessRunner(
        events_dir=events_dir,
        expect_next_event_within_s=1000.0,
        pre_first_event_within_s=1000.0,
        monotonic=window_clock,
        sleep=window_sleep,
        cpu_reader=cpu_reader,
        resource_reader=unavailable_resources,
        popen=fake_popen,
        process_group_killer=lambda _pgid, _sig: None,
        cpu_without_progress_bound_s=2.0,
        advisory_budget_s=50.0,
    )

    def direct_window_run(
        plan, *, cwd, timeout, process_runner, clock, **_kwargs
    ):
        source = (Path(cwd) / "pkg" / "flags.py").read_text(encoding="utf-8")
        if "a = False" in source:
            candidate = "stopped"
        elif "b = False" in source:
            candidate = "peer"
        elif "c = False" in source:
            candidate = "third"
        else:
            raise AssertionError(f"unexpected mutation source: {source!r}")
        state = {
            "clock": _Clock(),
            "candidate": candidate,
            "pass": active["pass"],
            "proc": None,
        }
        candidate_states[(state["pass"], candidate)] = state
        active["state"] = state
        return runner_module.execute_plan(
            plan,
            cwd=cwd,
            timeout=timeout,
            process_runner=process_runner,
            clock=clock,
        )

    class _ControlledExecutor:
        def __init__(self, requested_jobs):
            assert requested_jobs == 2
            self.pending = []
            self.submitted = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def submit(self, function, position):
            future = Future()
            self.pending.append((future, function, position))
            self.submitted.append(position)
            return future

    executors = []

    def executor_factory(requested_jobs):
        executor = _ControlledExecutor(requested_jobs)
        executors.append(executor)
        return executor

    wait_stages = []
    wait_count_by_pass = {}

    def controlled_wait(futures, *, return_when, timeout=None):
        selected = set(futures)
        pending = [
            entry for entry in executors[-1].pending if entry[0] in selected
        ]
        assert pending
        pass_number = active["pass"]
        wait_number = wait_count_by_pass.get(pass_number, 0)
        wait_count_by_pass[pass_number] = wait_number + 1
        if wait_number == 0:
            # Return only the fatal first candidate; the submitted peer stays
            # pending until the scheduler's next wait call.
            pending = [min(pending, key=lambda entry: entry[2])]
        done = set()
        for future, function, position in pending:
            assert future.set_running_or_notify_cancel()
            try:
                result = function(position)
            except BaseException as exc:
                future.set_exception(exc)
                if isinstance(exc, mutation_module.AssayError):
                    state = active["state"]
                    assert state is not None
                    timeline.append((state["pass"], state["candidate"], "stop"))
            else:
                future.set_result(result)
            done.add(future)
        not_done = selected - done
        wait_stages.append(
            (
                pass_number,
                tuple(sorted(entry[2] for entry in pending)),
                tuple(
                    sorted(
                        entry[2]
                        for entry in executors[-1].pending
                        if entry[0] in done
                    )
                ),
                tuple(
                    sorted(
                        entry[2]
                        for entry in executors[-1].pending
                        if entry[0] in not_done
                    )
                ),
            )
        )
        return done, not_done

    def safe_synthetic_pgid(_pid):
        raise ProcessLookupError

    monkeypatch.setattr(
        mutation_module.SnapshotRepository,
        "cheap_clone",
        property(lambda _self: True),
    )
    monkeypatch.setattr(_window_host, "can_host", lambda _runner, _clock: True)
    monkeypatch.setattr(_window_host, "run_window", direct_window_run)
    monkeypatch.setattr(mutation_module, "wait", controlled_wait)
    monkeypatch.setattr(
        mutation_module, "_read_candidate_resource_counters", lambda: None
    )
    monkeypatch.setattr(
        mutation_module,
        "_read_candidate_resource_counters_during_campaign",
        lambda: (None, "scripted unobserved limit counters"),
    )
    real_write_state_record = (
        mutation_module.mutation_store._write_mutation_state_record
    )
    persist_order = []

    def record_peer_persistence(state_path, payload, **kwargs):
        real_write_state_record(state_path, payload, **kwargs)
        if payload["candidate_id"] == candidate_ids[1]:
            persist_order.append("peer-persisted")

    monkeypatch.setattr(
        mutation_module.mutation_store,
        "_write_mutation_state_record",
        record_peer_persistence,
    )
    monkeypatch.setattr(liveness.os, "getpgid", safe_synthetic_pgid)
    monkeypatch.setattr(liveness, "terminate_live_window_hosts", lambda: None)

    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        with pytest.raises(AssayError) as excinfo:
            run_mutation(
                baseline=baseline,
                prepared=prepared,
                plan=make_plan(lane),
                deadline=make_deadline(budget_seconds=None),
                targets=_THREE_TARGETS,
                adapter=PythonAdapter(),
                jobs=2,
                max_mutants=10,
                operators=("python:bool-const-flip",),
                process_runner=liveness_runner,
                clock=lambda: datetime.now(timezone.utc),
                executor_factory=executor_factory,
                budget_per_candidate_seconds=50.0,
                liveness_watch_armed=True,
                liveness_cpu_without_progress_bound_s=2.0,
                liveness_per_test_baseline_s={},
                liveness_events_dir=events_dir,
                progress_artifact=progress_path,
                state_root=state_root,
                resume=True,
            )
        assert excinfo.value.outcome is Outcome.BUDGET_EXCEEDED
        assert excinfo.value.reason_code is ReasonCode.LANE_TIMEOUT
        assert "attempt is unclassified" in str(excinfo.value)
        persist_order.append("fatal-observed")

        assert executors[0].submitted == [0, 1]
        assert wait_stages[:2] == [
            (1, (0,), (0,), (1,)),
            (1, (1,), (1,), ()),
        ]
        assert persist_order == ["peer-persisted", "fatal-observed"]
        assert timeline[:2] == [
            (1, "stopped", "stop"),
            (1, "peer", "peer-complete"),
        ]
        assert (
            candidate_states[(1, "stopped")]["clock"]
            is not candidate_states[(1, "peer")]["clock"]
        )
        assert (state_root / f"{candidate_ids[1]}.json").is_file()
        assert not (state_root / f"{candidate_ids[0]}.json").exists()
        assert not (state_root / f"{candidate_ids[2]}.json").exists()
        peer_record = json.loads(
            (state_root / f"{candidate_ids[1]}.json").read_text(encoding="utf-8")
        )
        assert peer_record["candidate_id"] == candidate_ids[1]
        assert peer_record["outcome_bucket"] == "survived"

        active["pass"] = 2
        resumed = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(budget_seconds=None),
            targets=_THREE_TARGETS,
            adapter=PythonAdapter(),
            jobs=2,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=liveness_runner,
            clock=lambda: datetime.now(timezone.utc),
            executor_factory=executor_factory,
            budget_per_candidate_seconds=50.0,
            liveness_watch_armed=True,
            liveness_cpu_without_progress_bound_s=2.0,
            liveness_per_test_baseline_s={},
            liveness_events_dir=events_dir,
            progress_artifact=progress_path,
            state_root=state_root,
            resume=True,
        )

    assert resumed is not None and not isinstance(resumed, str)
    assert wait_stages[2:] == [
        (2, (0,), (0,), (1,)),
        (2, (1,), (1,), ()),
    ]
    # (B597) The stopped first identity is now DEFERRED: the never-started
    # third candidate is dispatched first, the missing identity last, so a
    # repeated stall can no longer keep it from being tried.
    assert executors[1].submitted == [1, 0]
    assert timeline[2:] == [
        (2, "stopped", "peer-complete"),
        (2, "third", "peer-complete"),
    ]
    assert {path.stem for path in state_root.glob("*.json")} == set(candidate_ids)


# --- B597: a wall-stopped candidate must not block the others on resume ----

_WALL_STOP_MARKER = ".wall-stops.v1"
_WALL_STOP_FILE_TEXT = "def flag():\n    {name} = True\n    return {name}\n"
_THREE_NAMES = ("a", "b", "c")

_WALL_STOP_TARGETS = tuple(
    MutationTarget(
        path=f"pkg/{name}.py",
        text=_WALL_STOP_FILE_TEXT.format(name=name),
        lines=frozenset({2}),
    )
    for name in _THREE_NAMES
)


def _three_file_repo(tmp_path):
    """One bool constant per file, so the mutated file names the candidate."""
    repo = GitRepo(path=tmp_path / "repo")
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.email", "assay-tests@example.com")
    repo.git("config", "user.name", "assay tests")
    for name in _THREE_NAMES:
        repo.write(f"pkg/{name}.py", _WALL_STOP_FILE_TEXT.format(name=name))
    repo.commit_all("add flags")
    return repo


def _mutated_wall_stop_name(cwd):
    found = [
        name
        for name in _THREE_NAMES
        if f"    {name} = False\n"
        in (Path(cwd) / "pkg" / f"{name}.py").read_text(encoding="utf-8")
    ]
    assert len(found) == 1, found
    return found[0]


def _wall_stop_exception(argv, timeout):
    return liveness.LivenessNoProgressWallExpired(
        argv,
        timeout=timeout,
        wall_seconds=48.25,
        eligible_seconds=0.0,
        wall_bound_s=48.0,
        pressure_credit_active=False,
        output=b"",
        stderr=b"",
    )


def _wall_stop_world(tmp_path):
    """(repo, lane, baseline, state_root, scratch, progress_path, ids, names).

    ``names`` is the canonical candidate order (the order jobs are collected),
    so ``names.index(name)`` is that candidate's position; ``ids[name]`` is the
    identity the wall-stop marker records.
    """
    repo = _three_file_repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    progress_path = tmp_path / ".assay" / "lane.progress.jsonl"
    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(
        lane,
        cwd=repo.path,
        process_runner=lambda argv, *, env, cwd, timeout: completed_process(
            list(argv), returncode=0
        ),
    )
    jobs = mutation_module.collect_mutation_sites(
        _WALL_STOP_TARGETS,
        adapter=PythonAdapter(),
        operators=("python:bool-const-flip",),
        limit=10,
    )
    names = [Path(job.path).stem for job in jobs]
    ids = {Path(job.path).stem: mutation_module.candidate_id(job) for job in jobs}
    assert len(names) == 3
    return repo, lane, baseline, state_root, scratch, progress_path, ids, names


def _wall_stop_run(
    world,
    decide,
    *,
    jobs=1,
    resume=False,
    armed=True,
    budget=12.0,
    executor_factory=None,
):
    repo, lane, baseline, state_root, scratch, progress_path = world[:6]
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        return run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=make_deadline(budget_seconds=180.0),
            targets=_WALL_STOP_TARGETS,
            adapter=PythonAdapter(),
            jobs=jobs,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=decide,
            clock=lambda: datetime.now(timezone.utc),
            budget_per_candidate_seconds=budget,
            liveness_watch_armed=armed,
            liveness_cpu_without_progress_bound_s=12.0,
            liveness_per_test_baseline_s={},
            progress_artifact=progress_path,
            state_root=state_root,
            resume=resume,
            **(
                {"executor_factory": executor_factory}
                if executor_factory is not None
                else {}
            ),
        )


def _marker_document(state_root):
    return json.loads(
        (state_root / _WALL_STOP_MARKER).read_text(encoding="utf-8")
    )


def _recorded_candidates(state_root):
    return sorted(
        path.stem for path in state_root.glob("*.json")
    )


def test_a_wall_stopped_candidate_is_marked_and_runs_last_on_the_next_resume(
    tmp_path,
):
    """B597: the stop still ends the sweep; the marker only reorders resume."""
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    order = []
    stops = {"names": set(names)}

    def decide(argv, *, env, cwd, timeout):
        name = _mutated_wall_stop_name(cwd)
        order.append(name)
        if name in stops["names"]:
            raise _wall_stop_exception(argv, timeout)
        return completed_process(list(argv), returncode=0)

    with pytest.raises(AssayError) as excinfo:
        _wall_stop_run(world, decide)
    error = excinfo.value
    assert error.outcome is Outcome.BUDGET_EXCEEDED
    assert error.reason_code is ReasonCode.LANE_TIMEOUT
    assert "attempt is unclassified" in str(error)
    assert "after the other pending ones" in str(error)
    # The stopped candidate is still the first outstanding one, and the sweep
    # still ends there: nothing ran after it.
    assert order == [names[0]]
    assert _marker_document(state_root) == {
        "schema": "assay-wall-stops/1",
        "stops": {ids[names[0]]: 1},
    }
    assert _recorded_candidates(state_root) == []

    stops["names"] = {names[0]}
    order.clear()
    with pytest.raises(AssayError) as excinfo:
        _wall_stop_run(world, decide, resume=True)
    assert "after the other pending ones" in str(excinfo.value)
    # The other candidates ran FIRST, the marked one last -- even though it is
    # still the first outstanding candidate in canonical order.
    assert order == names[1:] + [names[0]]
    assert _marker_document(state_root)["stops"] == {ids[names[0]]: 2}
    assert _recorded_candidates(state_root) == sorted(
        ids[name] for name in names[1:]
    )


@pytest.mark.parametrize(
    "stops",
    [
        {"a": 1, "b": 1},
        {"a": 2, "b": 1},
        {"b": 2, "a": 1},
    ],
    ids=("position-tie-break", "count-then-position", "count-then-position-swapped"),
)
def test_two_wall_stopped_candidates_are_ordered_by_count_then_position(
    tmp_path, stops
):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    marker_path = state_root / _WALL_STOP_MARKER
    marker_text = (
        json.dumps(
            {
                "schema": "assay-wall-stops/1",
                "stops": {ids[name]: count for name, count in stops.items()},
            },
            sort_keys=True,
        )
        + "\n"
    )
    marker_path.write_text(marker_text, encoding="utf-8")
    order = []

    def decide(argv, *, env, cwd, timeout):
        order.append(_mutated_wall_stop_name(cwd))
        return completed_process(list(argv), returncode=0)

    result = _wall_stop_run(world, decide, resume=True)
    assert result is not None and not isinstance(result, str)
    expected = [name for name in names if name not in stops]
    expected += sorted(stops, key=lambda name: (stops[name], names.index(name)))
    assert order == expected
    # Ordering advice only: it is never cleared, and it changed no total.
    assert marker_path.read_text(encoding="utf-8") == marker_text
    assert result.total == 3


def test_a_run_without_resume_ignores_the_marker(tmp_path):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    (state_root / _WALL_STOP_MARKER).write_text(
        json.dumps(
            {"schema": "assay-wall-stops/1", "stops": {ids[names[0]]: 1}},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    order = []

    def decide(argv, *, env, cwd, timeout):
        order.append(_mutated_wall_stop_name(cwd))
        return completed_process(list(argv), returncode=0)

    result = _wall_stop_run(world, decide)
    assert result is not None and not isinstance(result, str)
    assert order == names


def test_a_marker_naming_a_candidate_that_already_has_a_record_changes_no_total(
    tmp_path,
):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]

    def decide(argv, *, env, cwd, timeout):
        return completed_process(
            list(argv),
            returncode=1 if _mutated_wall_stop_name(cwd) == names[0] else 0,
        )

    buckets = ("killed", "survived", "crashed", "hung", "budget_exceeded")

    def totals(result):
        return (result.total, {name: len(getattr(result, name)) for name in buckets})

    base = _wall_stop_run(world, decide)
    plain = _wall_stop_run(world, decide, resume=True)
    assert totals(base) == totals(plain)
    (state_root / _WALL_STOP_MARKER).write_text(
        json.dumps(
            {"schema": "assay-wall-stops/1", "stops": {ids[names[0]]: 5}},
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    marked = _wall_stop_run(world, decide, resume=True)
    assert totals(marked) == totals(plain)


def test_a_parallel_resume_dispatches_the_stopped_candidate_after_the_unstarted_one(
    tmp_path, monkeypatch
):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    order = []
    stops = {"names": {names[0]}}

    def decide(argv, *, env, cwd, timeout):
        name = _mutated_wall_stop_name(cwd)
        order.append(name)
        if name in stops["names"]:
            raise _wall_stop_exception(argv, timeout)
        return completed_process(list(argv), returncode=0)

    class _SynchronousExecutor:
        """Runs each submitted candidate at submit time, so the sweep is
        deterministic without threads and without real processes."""

        def __init__(self, _jobs):
            self.submitted = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def submit(self, function, position):
            self.submitted.append(position)
            future = Future()
            try:
                future.set_result(function(position))
            except BaseException as exc:
                future.set_exception(exc)
            return future

    executors = []

    def executor_factory(requested_jobs):
        executor = _SynchronousExecutor(requested_jobs)
        executors.append(executor)
        return executor

    monkeypatch.setattr(
        mutation_module,
        "wait",
        lambda futures, *, return_when, timeout=None: (set(futures), set()),
    )
    from assay import _window_host, runner as runner_module

    monkeypatch.setattr(
        mutation_module.SnapshotRepository,
        "cheap_clone",
        property(lambda _self: True),
    )
    monkeypatch.setattr(_window_host, "can_host", lambda _runner, _clock: True)
    monkeypatch.setattr(
        _window_host,
        "run_window",
        lambda plan, *, cwd, timeout, process_runner, clock, profile=None: (
            runner_module.execute_plan(
                plan, cwd=cwd, timeout=timeout, process_runner=process_runner, clock=clock
            )
        ),
    )
    monkeypatch.setattr(
        mutation_module, "_read_candidate_resource_counters", lambda: None
    )
    monkeypatch.setattr(
        mutation_module,
        "_read_candidate_resource_counters_during_campaign",
        lambda: (None, "scripted unobserved limit counters"),
    )
    monkeypatch.setattr(liveness, "terminate_live_window_hosts", lambda: None)
    monkeypatch.setattr(
        liveness.os, "getpgid", lambda _pid: (_ for _ in ()).throw(ProcessLookupError())
    )
    with pytest.raises(AssayError):
        _wall_stop_run(world, decide, jobs=2, executor_factory=executor_factory)
    assert executors[0].submitted == [0, 1]
    assert order == [names[0], names[1]]
    assert _marker_document(state_root)["stops"] == {ids[names[0]]: 1}
    assert _recorded_candidates(state_root) == [ids[names[1]]]

    order.clear()
    with pytest.raises(AssayError):
        _wall_stop_run(
            world, decide, jobs=2, resume=True, executor_factory=executor_factory
        )
    # Resume's pending list is the stopped candidate (position 0) and the
    # never-started one (position 1): the unstarted one is dispatched first.
    assert executors[-1].submitted == [1, 0]
    assert order == [names[2], names[0]]
    assert _marker_document(state_root)["stops"] == {ids[names[0]]: 2}


def test_a_wall_stop_in_the_tail_retry_writes_the_marker(tmp_path):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    seen = {}

    def decide(argv, *, env, cwd, timeout):
        name = _mutated_wall_stop_name(cwd)
        seen[name] = seen.get(name, 0) + 1
        if name == names[0] and seen[name] > 1:
            raise _wall_stop_exception(argv, timeout)
        if name == names[0]:
            raise timeout_expired(cmd=list(argv), timeout=timeout)
        return completed_process(list(argv), returncode=0)

    with pytest.raises(AssayError) as excinfo:
        _wall_stop_run(world, decide, armed=False, budget=0.05)
    assert "after the other pending ones" in str(excinfo.value)
    assert _marker_document(state_root)["stops"] == {ids[names[0]]: 1}
    # The first attempt's own `budget_exceeded` record is kept (the usual
    # resume rules); the stopped RETRY wrote no record of its own, so the
    # marker is what carries its identity forward.
    assert len(_recorded_candidates(state_root)) == 3

    order = []

    def retry(argv, *, env, cwd, timeout):
        order.append(_mutated_wall_stop_name(cwd))
        return completed_process(list(argv), returncode=0)

    _wall_stop_run(world, retry, resume=True, armed=False, budget=0.05)
    # Every candidate has a saved record, including the stopped one's first
    # `budget_exceeded` record, so the resume reuses them all and runs nothing:
    # the marker orders pending candidates and makes none pending.
    assert order == []


def test_a_resume_that_runs_out_of_lane_time_masks_exactly_the_undispatched_candidates(
    tmp_path,
):
    world = _wall_stop_world(tmp_path)
    ids, names, state_root = world[6], world[7], world[3]
    mutation_module._record_wall_stop(state_root, None, ids[names[0]])
    deadline_error = AssayError(
        "native R2 candidate reached the lane deadline",
        outcome=Outcome.BUDGET_EXCEEDED,
        reason_code=ReasonCode.LANE_TIMEOUT,
    )
    submitted = []
    ran = []

    class _SecondSubmitExpires:
        def __init__(self, _jobs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def submit(self, function, position):
            submitted.append(position)
            future = Future()
            if len(submitted) == 1:
                future.set_result(function(position))
            else:
                future.set_exception(deadline_error)
            return future

    def decide(argv, *, env, cwd, timeout):
        ran.append(_mutated_wall_stop_name(cwd))
        return completed_process(list(argv), returncode=0)

    result = _wall_stop_run(
        world, decide, resume=True, executor_factory=_SecondSubmitExpires
    )

    # The marked first candidate goes last, so the tail that was never
    # dispatched is that candidate alone, not canonical positions 2 onwards.
    assert submitted == [1, 2]
    assert ran == [names[1]]
    assert result.total == 3
    assert [outcome.path for outcome in result.survived] == [f"pkg/{names[1]}.py"]
    assert sorted(outcome.path for outcome in result.budget_exceeded) == sorted(
        [f"pkg/{names[0]}.py", f"pkg/{names[2]}.py"]
    )
    assert not result.killed
    assert not result.crashed
    assert not result.hung


_WALL_STOP_BAD_DOCUMENTS = {
    "bad-json": (b"\xff\xfe", ("not UTF-8 JSON",)),
    "too-deeply-nested": (b"[" * 100_000, ("not UTF-8 JSON",)),
    "top-level-list": (b"[]\n", ("wrong schema",)),
    "wrong-schema": (
        b'{"schema": "assay-wall-stops/2", "stops": {}}\n',
        ("wrong schema",),
    ),
    "stops-not-object": (
        b'{"schema": "assay-wall-stops/1", "stops": []}\n',
        ("no stops object",),
    ),
    "count-zero": (
        b'{"schema": "assay-wall-stops/1", "stops": {"x": 0}}\n',
        ("not a positive integer",),
    ),
    "count-bool": (
        b'{"schema": "assay-wall-stops/1", "stops": {"x": true}}\n',
        ("not a positive integer",),
    ),
    "count-string": (
        b'{"schema": "assay-wall-stops/1", "stops": {"x": "3"}}\n',
        ("not a positive integer",),
    ),
    "count-float": (
        b'{"schema": "assay-wall-stops/1", "stops": {"x": 1.0}}\n',
        ("not a positive integer",),
    ),
}


def _write_unusable_marker(state_root, shape):
    path = state_root / _WALL_STOP_MARKER
    if shape == "symlink":
        target = state_root.parent / "wall-stop-target.json"
        target.write_text(
            '{"schema": "assay-wall-stops/1", "stops": {}}\n', encoding="utf-8"
        )
        path.symlink_to(target)
    elif shape == "directory":
        path.mkdir()
    elif shape == "oversized":
        path.write_bytes(b"x" * (mutation_module._WALL_STOP_MARKER_LIMIT_BYTES + 1))
    else:
        path.write_bytes(_WALL_STOP_BAD_DOCUMENTS[shape][0])


@pytest.mark.parametrize("use_fd", [False, True], ids=("path", "fd"))
@pytest.mark.parametrize(
    ("shape", "needles"),
    [
        ("symlink", ("is unreadable",)),
        ("directory", ("not a regular file", "is unreadable")),
        ("oversized", ("exceeds its size limit", "is unreadable")),
        *[(shape, needles) for shape, (_raw, needles) in _WALL_STOP_BAD_DOCUMENTS.items()],
    ],
)
def test_read_wall_stops_ignores_an_unusable_marker_and_says_so(
    tmp_path, capsys, shape, needles, use_fd
):
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    _write_unusable_marker(state_root, shape)
    descriptor = os.open(state_root, os.O_RDONLY | os.O_DIRECTORY) if use_fd else None
    try:
        stops = mutation_module._read_wall_stops(state_root, descriptor)
    finally:
        if descriptor is not None:
            os.close(descriptor)
    assert stops == {}
    error = capsys.readouterr().err
    assert error.startswith("Assay advisory: ignoring the wall-stop marker: ")
    assert any(needle in error for needle in needles)


def test_read_wall_stops_is_silent_for_an_absent_marker_and_no_state_root(
    tmp_path, capsys
):
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    assert mutation_module._read_wall_stops(state_root, None) == {}
    assert mutation_module._read_wall_stops(None, None) == {}
    descriptor = os.open(state_root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert mutation_module._read_wall_stops(state_root, descriptor) == {}
    finally:
        os.close(descriptor)
    assert capsys.readouterr().err == ""


def test_read_wall_stops_ignores_a_fifo_marker_through_the_state_root_descriptor(
    tmp_path, capsys
):
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    os.mkfifo(state_root / _WALL_STOP_MARKER)
    descriptor = os.open(state_root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert mutation_module._read_wall_stops(state_root, descriptor) == {}
    finally:
        os.close(descriptor)
    assert "the wall-stop marker is not a regular file" in capsys.readouterr().err


def test_record_wall_stop_counts_up_and_reads_back_with_a_descriptor(tmp_path):
    state_root = tmp_path / "state-root"
    state_root.mkdir()
    mutation_module._record_wall_stop(state_root, None, "candidate-a")
    mutation_module._record_wall_stop(state_root, None, "candidate-a")
    mutation_module._record_wall_stop(state_root, None, "candidate-b")
    marker_path = state_root / _WALL_STOP_MARKER
    assert marker_path.read_bytes().endswith(b"\n")
    assert _marker_document(state_root) == {
        "schema": "assay-wall-stops/1",
        "stops": {"candidate-a": 2, "candidate-b": 1},
    }
    descriptor = os.open(state_root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert mutation_module._read_wall_stops(state_root, descriptor) == {
            "candidate-a": 2,
            "candidate-b": 1,
        }
    finally:
        os.close(descriptor)


def test_record_wall_stop_without_a_state_root_writes_nothing(monkeypatch):
    calls = []
    monkeypatch.setattr(
        mutation_module,
        "_write_state_side_file",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    mutation_module._record_wall_stop(None, None, "candidate-a")
    assert calls == []


def test_a_wall_stop_marker_write_failure_is_only_an_advisory(
    tmp_path, capsys, monkeypatch
):
    state_root = tmp_path / "state-root"
    state_root.mkdir()

    def explode(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(mutation_module, "_write_state_side_file", explode)
    mutation_module._record_wall_stop(state_root, None, "candidate-a")
    assert (
        "Assay advisory: could not write the wall-stop marker: disk full"
        in capsys.readouterr().err
    )



@pytest.mark.parametrize(
    ("armed", "first_timeout", "attempt_count"),
    [(True, 60.0, 2), (False, 10.0, 1)],
    ids=("armed-lane-remainder-and-retry", "unarmed-budget-and-gate"),
)
def test_mutation_timeout_and_tail_retry_follow_the_watch_regime(
    tmp_path, armed, first_timeout, attempt_count
):
    repo = _repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    now = [0.0]
    deadline = make_deadline(budget_seconds=60.0, monotonic=lambda: now[0])
    timeouts = []

    def process_runner(argv, *, env, cwd, timeout):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            # Leave less than the candidate budget so the unarmed retry gate
            # closes, while the armed run must still make its tail retry.
            now[0] = 56.0
            raise timeout_expired(list(argv), timeout=timeout, output=b"partial")
        return completed_process(list(argv), returncode=0, stdout="", stderr="")

    lane = make_lane(argv=("pytest", "-q"))
    baseline = execute_command(
        lane,
        cwd=repo.path,
        process_runner=lambda argv, *, env, cwd, timeout: completed_process(
            list(argv), returncode=0
        ),
    )
    target = (
        MutationTarget(path="pkg/flags.py", text=_TEXT, lines=frozenset({2})),
    )
    with prepared_snapshot(repo, scratch_root=scratch) as prepared:
        result = run_mutation(
            baseline=baseline,
            prepared=prepared,
            plan=make_plan(lane),
            deadline=deadline,
            targets=target,
            adapter=PythonAdapter(),
            jobs=1,
            max_mutants=10,
            operators=("python:bool-const-flip",),
            process_runner=process_runner,
            clock=lambda: datetime.now(timezone.utc),
            budget_per_candidate_seconds=10.0,
            liveness_watch_armed=armed,
            liveness_cpu_without_progress_bound_s=10.0 if armed else None,
            liveness_per_test_baseline_s={} if armed else None,
        )

    assert result is not None and not isinstance(result, str)
    assert timeouts[0] == first_timeout
    assert len(timeouts) == attempt_count
    if armed:
        assert timeouts[1] == 4.0
        assert len(result.survived) == 1
        assert not result.budget_exceeded
    else:
        assert len(result.budget_exceeded) == 1
