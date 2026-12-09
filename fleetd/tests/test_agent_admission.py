import hashlib
import json
import os
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import fleetd.admission as admission_module
import fleetd.executor as executor_module
from fleetd.admission import AdmissionError, AdmissionResult, ExitCode, Fact, InspectorAnswer
from fleetd.agent_admission import AgentAdmission, BoundedCall
from fleetd.agent_policy import load_agent_policy
from fleetd.contracts import ContractError, validate_host_facts
from fleetd.executor import HostJobExecutor, RunnerIdentity, ScopeState
from fleetd.executor_worker import HostJobWorker
from fleetd.recovery import JobRecovery
from fleetd import agent_admission
from test_agent_capacity import _collect
from test_admission import _capacity, _lease_request, _request
from test_agent_protocol import _policy, _submit


_ABSENT_MARKER = object()


def test_bounded_call_returns_values_and_propagates_callback_errors(tmp_path):
    call = BoundedCall(5, name="test")

    assert call(lambda: "answer") == "answer"
    with pytest.raises(ValueError, match="query failed"):
        call(lambda: (_ for _ in ()).throw(ValueError("query failed")))


def test_bounded_call_times_out_without_leaking_unbounded_workers():
    condition = threading.Condition()
    started = threading.Event()
    finished = threading.Event()
    released = False

    def blocked_query():
        nonlocal released
        started.set()
        with condition:
            condition.wait_for(lambda: released)
        finished.set()
        return "late result"

    call = BoundedCall(5, name="test", completion_waiter=lambda _event, _timeout: False)
    with pytest.raises(TimeoutError, match="timed out"):
        call(blocked_query)
    assert started.wait(3), "bounded query did not start before the failure watchdog"
    with condition:
        released = True
        condition.notify_all()
    assert finished.wait(3), "bounded query did not finish before the failure watchdog"
    worker = call._last_worker
    assert worker is not None
    worker.join(timeout=3)
    assert not worker.is_alive(), "bounded query worker remained alive after its completion event"

    call.completion_waiter = lambda event, timeout: event.wait(timeout)
    assert call(lambda: "recovered") == "recovered"


def test_capacity_and_legacy_timeouts_map_to_exit_75(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {}, legacy_jobs_provider=lambda: ())
    identity = policy.resolve_peer(1000, 100)
    agent._capacity_call = lambda _callback: (_ for _ in ()).throw(TimeoutError("slow capacity"))
    agent._legacy_call = lambda _callback: (_ for _ in ()).throw(TimeoutError("slow legacy"))

    with pytest.raises(AdmissionError, match="host capacity query timed out") as capacity_error:
        agent._capacity_provider(identity)()
    with pytest.raises(AdmissionError, match="legacy job list query timed out") as legacy_error:
        agent._legacy_provider()()

    assert capacity_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert legacy_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN


def test_inspector_timeout_becomes_error_answer(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(
        tmp_path / "state", policy, lambda: {}, inspector=lambda _name: InspectorAnswer.NO_SUCH_OBJECT,
    )
    agent._inspector_call = lambda _callback: (_ for _ in ()).throw(TimeoutError("slow inspect"))

    assert agent._inspector_provider()("container") is InspectorAnswer.ERROR


def test_request_model_digest_and_durable_request_record_are_idempotent(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    model = agent.request_model(request)

    path, created = agent._write_request(request, identity, model.digest())

    assert created is True
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema": "fleet-host-job-request/1",
        "group": "controller",
        "digest": model.digest(),
        "request": request,
    }
    same_path, created_again = agent._write_request(request, identity, model.digest())
    assert same_path == path
    assert created_again is False

    request["priority"] = "campaign"
    with pytest.raises(AdmissionError, match="different request digest"):
        agent._write_request(request, identity, agent.request_model(request).digest())


def test_same_id_submits_serialize_request_cleanup_and_leave_second_record(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    first_entered_admission = threading.Event()
    allow_first_failure = threading.Event()
    second_lock_attempted = threading.Event()
    second_lock_acquired = threading.Event()
    second_entered_admission = threading.Event()
    first_done = threading.Event()
    second_done = threading.Event()
    submit_count = [0]
    outcomes = {}
    results = {}
    real_submit_lock = agent._submit_lock

    def observed_submit_lock(job_id):
        if threading.current_thread().name == "second-submit":
            second_lock_attempted.set()
            lock_fd = real_submit_lock(job_id)
            second_lock_acquired.set()
            return lock_fd
        return real_submit_lock(job_id)

    def controlled_admission(_model, **_kwargs):
        submit_count[0] += 1
        if submit_count[0] == 1:
            first_entered_admission.set()
            assert allow_first_failure.wait(3), "first submit was not released before the failure watchdog"
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "controlled capacity refusal")
        second_entered_admission.set()
        return AdmissionResult(
            {"schema": "fleet-admission-waiting/1", "job_id": request["job_id"]}, None, True,
        )

    agent._submit_lock = observed_submit_lock
    agent.book.submit = controlled_admission

    def run_submit(key, done):
        try:
            results[key] = agent.submit(dict(request), identity, object())
        except BaseException as exc:
            outcomes[key] = exc
        finally:
            done.set()

    first = threading.Thread(target=run_submit, args=("first", first_done), name="first-submit")
    first.start()
    assert first_entered_admission.wait(3), "first submit did not reach admission before the failure watchdog"
    request_path = agent._job_dir(request["job_id"]) / "request.json"
    assert request_path.is_file()

    second = threading.Thread(target=run_submit, args=("second", second_done), name="second-submit")
    second.start()
    assert second_lock_attempted.wait(3), "second submit did not attempt its job lock before the failure watchdog"
    assert not second_lock_acquired.is_set()
    assert not second_entered_admission.is_set()

    # Status and cancel consult only the admission book; neither queues behind this submit flock.
    with pytest.raises(AdmissionError, match="unknown job"):
        agent.status(request["job_id"], identity, None)
    with pytest.raises(AdmissionError, match="unknown job"):
        agent.cancel(request["job_id"], "test", identity, None)

    allow_first_failure.set()
    assert first_done.wait(3), "first submit did not finish before the failure watchdog"
    first.join(timeout=3)
    assert not first.is_alive()
    assert isinstance(outcomes["first"], AdmissionError)
    assert outcomes["first"].exit_code == ExitCode.QUEUED_WITHDRAWN

    assert second_done.wait(3), "second submit did not finish before the failure watchdog"
    second.join(timeout=3)
    assert not second.is_alive()
    assert second_lock_acquired.is_set()
    assert second_entered_admission.is_set()
    assert results["second"]["state"] == "queued"
    assert outcomes.get("second") is None
    assert request_path.is_file()
    durable = json.loads(request_path.read_text(encoding="utf-8"))
    assert durable["request"] == request


def test_submit_lock_refuses_symlink_and_group_accessible_lock_files(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    job_dir = agent._job_dir("controller-run-1")
    outside = tmp_path / "outside.lock"
    outside.write_text("not a lock", encoding="utf-8")
    (job_dir / "submit.lock").symlink_to(outside)

    with pytest.raises(AdmissionError, match="cannot lock durable job state") as symlink_error:
        agent._submit_lock("controller-run-1")
    assert symlink_error.value.exit_code == ExitCode.RUNNER_FAILURE

    (job_dir / "submit.lock").unlink()
    (job_dir / "submit.lock").write_text("not private", encoding="utf-8")
    (job_dir / "submit.lock").chmod(0o644)
    with pytest.raises(AdmissionError, match="private regular file") as mode_error:
        agent._submit_lock("controller-run-1")
    assert mode_error.value.exit_code == ExitCode.REFUSAL


def test_submit_lock_maps_flock_oserror_and_closes_the_descriptor(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})

    def fail_flock(_fd, _operation):
        raise OSError("flock unavailable")

    monkeypatch.setattr("fleetd.agent_admission.fcntl.flock", fail_flock)
    with pytest.raises(AdmissionError, match="cannot lock durable job state") as error:
        agent._submit_lock("controller-run-1")

    assert error.value.exit_code == ExitCode.RUNNER_FAILURE


def test_submit_lock_closes_directory_when_lock_open_is_refused(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    real_open = os.open
    opened_directory_fd = []

    def refuse_lock_open(path, flags, *args, **kwargs):
        if path == "submit.lock":
            raise AdmissionError(ExitCode.REFUSAL, "injected lock-file refusal")
        fd = real_open(path, flags, *args, **kwargs)
        opened_directory_fd.append(fd)
        return fd

    monkeypatch.setattr(agent_admission.os, "open", refuse_lock_open)
    with pytest.raises(AdmissionError, match="injected lock-file refusal") as error:
        agent._submit_lock("controller-run-1")
    assert error.value.exit_code == ExitCode.REFUSAL
    assert len(opened_directory_fd) == 1
    with pytest.raises(OSError):
        os.fstat(opened_directory_fd[0])


def test_bounded_call_refuses_a_second_outstanding_query_and_recovers():
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    first_result = {}
    call = BoundedCall(5, name="one-slot")

    def blocked_query():
        started.set()
        assert release.wait(3), "query was not released before the failure watchdog"
        return "first result"

    def run_first():
        first_result["value"] = call(blocked_query)
        finished.set()

    first = threading.Thread(target=run_first, name="bounded-first")
    first.start()
    assert started.wait(3), "first bounded query did not start before the failure watchdog"
    with pytest.raises(TimeoutError, match="still running"):
        call(lambda: "must not start")
    release.set()
    assert finished.wait(3), "first bounded query did not finish before the failure watchdog"
    first.join(timeout=3)
    assert not first.is_alive()
    assert first_result == {"value": "first result"}
    assert call(lambda: "recovered") == "recovered"


def test_bounded_call_releases_its_slot_when_thread_start_fails(monkeypatch):
    real_start = threading.Thread.start
    attempts = 0

    def fail_first_start(thread):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("thread creation refused")
        return real_start(thread)

    monkeypatch.setattr(threading.Thread, "start", fail_first_start)
    call = BoundedCall(5, name="thread-start")
    with pytest.raises(RuntimeError, match="thread creation refused"):
        call(lambda: "unstarted")
    assert call(lambda: "slot released") == "slot released"


def test_bounded_call_rejects_an_invalid_worker_result(monkeypatch):
    class InvalidResultQueue:
        def __init__(self, *, maxsize):
            assert maxsize == 1

        def put(self, _value):
            pass

        def get_nowait(self):
            return False, "not an exception object"

    monkeypatch.setattr(agent_admission.queue, "Queue", InvalidResultQueue)
    call = BoundedCall(5, name="invalid-worker-result")
    with pytest.raises(RuntimeError, match="invalid worker result"):
        call(lambda: "ignored")


def test_capacity_maps_validated_policy_and_refuses_invalid_or_missing_principals(tmp_path):
    policy, _checkout = _policy(tmp_path)
    facts = _collect()
    agent = AgentAdmission(tmp_path / "state", policy, lambda: facts)

    worker = policy.resolve_forced_group("worker")
    capacity = agent._capacity(worker)
    assert capacity.policy.priority_classes_by_principal.value == {
        "worker": ("dev", "gate", "campaign"),
    }

    facts_dict = _collect().to_dict()
    priorities = facts_dict["policy"]["priority_classes_by_principal"]
    priorities["v"] = None
    priorities["reason"] = "priority classes are not configured"
    unknown_agent = AgentAdmission(
        tmp_path / "unknown-state", policy,
        lambda: validate_host_facts(facts_dict),
    )
    unknown = unknown_agent._capacity(policy.resolve_peer(1000, 100))
    assert unknown.policy.priority_classes_by_principal.value is None
    assert unknown.policy.priority_classes_by_principal.reason == "priority classes are not configured"

    with pytest.raises(AdmissionError, match="priority policy is missing") as missing:
        agent._capacity(policy.resolve_peer(1000, 100))
    assert missing.value.exit_code == ExitCode.REFUSAL

    invalid_agent = AgentAdmission(tmp_path / "invalid-state", policy, lambda: {})
    with pytest.raises(AdmissionError, match="host capacity unavailable") as invalid:
        invalid_agent._capacity(worker)
    assert invalid.value.exit_code == ExitCode.QUEUED_WITHDRAWN


def test_legacy_and_inspector_providers_report_configuration_and_query_results(tmp_path):
    policy, _checkout = _policy(tmp_path)
    unconfigured = AgentAdmission(tmp_path / "state", policy, lambda: {})
    with pytest.raises(AdmissionError, match="not configured") as missing_legacy:
        unconfigured._legacy_provider()()
    assert missing_legacy.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert unconfigured._inspector_provider() is None

    configured = AgentAdmission(
        tmp_path / "configured-state", policy, lambda: {},
        legacy_jobs_provider=lambda: ["legacy-job"],
        inspector=lambda _name: InspectorAnswer.NO_SUCH_OBJECT,
    )
    assert tuple(configured._legacy_provider()()) == ("legacy-job",)
    assert configured._inspector_provider()("container") is InspectorAnswer.NO_SUCH_OBJECT


def test_job_dir_refuses_symlinks_and_nonprivate_directories(tmp_path):
    policy, _checkout = _policy(tmp_path)
    state = tmp_path / "state"
    state.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    jobs = state / "jobs"
    jobs.symlink_to(outside, target_is_directory=True)
    agent = AgentAdmission(state, policy, lambda: {})
    with pytest.raises(AdmissionError, match="jobs path is not a private real directory") as jobs_link:
        agent._job_dir("job")
    assert jobs_link.value.exit_code == ExitCode.REFUSAL

    jobs.unlink()
    jobs.mkdir(mode=0o755)
    with pytest.raises(AdmissionError, match="jobs path is not a private real directory") as jobs_mode:
        agent._job_dir("job")
    assert jobs_mode.value.exit_code == ExitCode.REFUSAL

    jobs.chmod(0o700)
    job_link = jobs / "linked-job"
    job_link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(AdmissionError, match="must not be a symlink") as job_symlink:
        agent._job_dir("linked-job")
    assert job_symlink.value.exit_code == ExitCode.REFUSAL

    shared_job = jobs / "shared-job"
    shared_job.mkdir(mode=0o755)
    with pytest.raises(AdmissionError, match="accessible by other users") as job_mode:
        agent._job_dir("shared-job")
    assert job_mode.value.exit_code == ExitCode.REFUSAL


def test_job_dir_maps_creation_errors_and_refuses_non_directory_job_path(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    state = tmp_path / "state"
    agent = AgentAdmission(state, policy, lambda: {})
    real_mkdir = Path.mkdir

    def fail_jobs_directory(path, *args, **kwargs):
        if path == state / "jobs":
            raise OSError("jobs directory unavailable")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_jobs_directory)
    with pytest.raises(AdmissionError, match="cannot create agent jobs directory") as jobs_error:
        agent._job_dir("job")
    assert jobs_error.value.exit_code == ExitCode.RUNNER_FAILURE
    monkeypatch.setattr(Path, "mkdir", real_mkdir)

    def fail_job_directory(path, *args, **kwargs):
        if path == state / "jobs" / "failed-job":
            raise OSError("job directory unavailable")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_job_directory)
    with pytest.raises(AdmissionError, match="cannot create durable job directory") as job_error:
        agent._job_dir("failed-job")
    assert job_error.value.exit_code == ExitCode.RUNNER_FAILURE
    monkeypatch.setattr(Path, "mkdir", real_mkdir)

    def skip_job_creation(path, *args, **kwargs):
        if path == state / "jobs" / "missing-job":
            return None
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", skip_job_creation)
    with pytest.raises(AdmissionError, match="is not a real directory") as not_dir:
        agent._job_dir("missing-job")
    assert not_dir.value.exit_code == ExitCode.REFUSAL


def test_existing_request_checks_symlink_size_json_schema_group_digest_and_payload(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    identity = policy.resolve_peer(1000, 100)
    path = agent._job_dir("controller-run-1") / "request.json"
    assert agent._existing_request(path, group=identity.group, digest="d" * 64) is False

    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    path.symlink_to(outside)
    with pytest.raises(AdmissionError, match="is a symlink") as link_error:
        agent._existing_request(path, group=identity.group, digest="d" * 64)
    assert link_error.value.exit_code == ExitCode.REFUSAL
    path.unlink()

    path.write_bytes(b"x" * (64 * 1024 + 1))
    with pytest.raises(AdmissionError, match="exceeds 64 KiB") as size_error:
        agent._existing_request(path, group=identity.group, digest="d" * 64)
    assert size_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    path.write_bytes(b"\xff")
    with pytest.raises(AdmissionError, match="unreadable") as encoding_error:
        agent._existing_request(path, group=identity.group, digest="d" * 64)
    assert encoding_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    request = _submit()
    valid = {
        "schema": "fleet-host-job-request/1", "group": identity.group,
        "digest": "d" * 64, "request": request,
    }
    for record in ([], {**valid, "schema": "other"}, {**valid, "request": []}):
        path.write_text(json.dumps(record), encoding="utf-8")
        with pytest.raises(AdmissionError, match="invalid schema|payload is invalid") as schema_error:
            agent._existing_request(path, group=identity.group, digest="d" * 64)
        assert schema_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    path.write_text(json.dumps({**valid, "group": "worker"}), encoding="utf-8")
    with pytest.raises(AdmissionError, match="different authenticated group") as group_error:
        agent._existing_request(path, group=identity.group, digest="d" * 64)
    assert group_error.value.exit_code == ExitCode.REFUSAL

    path.write_text(json.dumps(valid), encoding="utf-8")
    with pytest.raises(AdmissionError, match="different request digest") as digest_error:
        agent._existing_request(path, group=identity.group, digest="e" * 64)
    assert digest_error.value.exit_code == ExitCode.REFUSAL
    assert agent._existing_request(path, group=identity.group, digest="d" * 64) is True


def test_write_request_rejects_unserializable_and_oversized_records(tmp_path):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    request["env"] = {"BAD": object()}
    with pytest.raises(AdmissionError, match="not durable JSON") as serialization_error:
        agent._write_request(request, identity, "d" * 64)
    assert serialization_error.value.exit_code == ExitCode.REFUSAL

    request = _submit()
    request["env"] = {"LARGE": "x" * (64 * 1024)}
    with pytest.raises(AdmissionError, match="exceeds the 64 KiB limit") as size_error:
        agent._write_request(request, identity, "d" * 64)
    assert size_error.value.exit_code == ExitCode.REFUSAL


def test_write_request_handles_file_exists_race_and_durable_cleanup_errors(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    real_link = os.link

    def create_then_report_race(source, destination, *, follow_symlinks):
        real_link(source, destination, follow_symlinks=follow_symlinks)
        raise FileExistsError("another writer linked request.json")

    monkeypatch.setattr(agent_admission.os, "link", create_then_report_race)
    path, created = agent._write_request(request, identity, "d" * 64)
    assert created is False
    assert json.loads(path.read_text(encoding="utf-8"))["request"] == request
    assert tuple(path.parent.glob("request-*")) == ()

    monkeypatch.setattr(agent_admission.os, "link", real_link)
    path.unlink()
    real_unlink = os.unlink
    failed_temp_unlink = False

    def unlink_then_fail_once(target, *args, **kwargs):
        nonlocal failed_temp_unlink
        if Path(target).name.startswith("request-") and not failed_temp_unlink:
            failed_temp_unlink = True
            real_unlink(target, *args, **kwargs)
            raise OSError("temporary record cleanup failed")
        return real_unlink(target, *args, **kwargs)

    monkeypatch.setattr(agent_admission.os, "unlink", unlink_then_fail_once)
    request["priority"] = "campaign"
    with pytest.raises(AdmissionError, match="cannot persist durable request") as persist_error:
        agent._write_request(request, identity, "e" * 64)
    assert persist_error.value.exit_code == ExitCode.RUNNER_FAILURE
    assert tuple(path.parent.glob("request-*")) == ()


def test_remove_unadmitted_request_is_safe_when_cleanup_fails(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    path = agent._job_dir("controller-run-1") / "request.json"
    path.write_text("durable", encoding="utf-8")
    original = Path.unlink

    def fail_unlink(target, *args, **kwargs):
        if target == path:
            raise OSError("cleanup refused")
        return original(target, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_unlink)
    agent._remove_unadmitted_request(path, created=True)
    assert path.read_text(encoding="utf-8") == "durable"
    agent._remove_unadmitted_request(path, created=False)


def test_submit_admission_failure_removes_only_a_confirmed_unadmitted_record(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    agent.book.submit = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "capacity unavailable"),
    )
    agent.book.status = lambda *_args: None
    with pytest.raises(AdmissionError, match="capacity unavailable") as error:
        agent.submit(request, identity, object())
    assert error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    request_path = agent._job_dir(request["job_id"]) / "request.json"
    assert not request_path.exists()

    uncertain = AgentAdmission(tmp_path / "uncertain-state", policy, lambda: {})
    uncertain.book.submit = agent.book.submit
    uncertain.book.status = lambda *_args: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "status uncertain"),
    )
    with pytest.raises(AdmissionError, match="capacity unavailable"):
        uncertain.submit(request, identity, object())
    uncertain_path = uncertain._job_dir(request["job_id"]) / "request.json"
    assert json.loads(uncertain_path.read_text(encoding="utf-8"))["request"] == request


def test_submit_returns_queue_and_idempotent_state_or_refuses_missing_executor_state(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    agent.book.submit = lambda *_args, **_kwargs: AdmissionResult(
        {"schema": "fleet-admission-waiting/1", "job_id": request["job_id"]}, None, False,
    )
    assert agent.submit(request, identity, object()) == {
        "job_id": request["job_id"], "state": "queued", "reason": None,
    }

    request["job_id"] = "controller-run-2"
    agent.book.submit = lambda *_args, **_kwargs: AdmissionResult(
        {"schema": "fleet-admission-job/1", "job_id": request["job_id"]}, None, True,
    )
    executor = SimpleNamespace(read_state=lambda job_id: {"job_id": job_id, "state": "running"})
    assert agent.submit(request, identity, executor) == {
        "job_id": request["job_id"], "state": "running",
    }

    request["job_id"] = "controller-run-3"
    missing = SimpleNamespace(read_state=lambda _job_id: None)
    with pytest.raises(AdmissionError, match="executor has no state for job") as no_state:
        agent.submit(request, identity, missing)
    assert no_state.value.exit_code == ExitCode.QUEUED_WITHDRAWN


@pytest.mark.parametrize("marker", [True, _ABSENT_MARKER])
def test_a_missing_executor_state_record_answers_seventy_five_three_times(tmp_path, marker):
    """A marker of True or an absent marker retains the charge when no state record exists."""

    model = _request(job_id="ops-job-1")
    document = _request_document(model)
    agent, identity, result = _really_admitted_job(tmp_path)
    job_id = model.job_id
    try:
        _rewrite_admitted_record(agent, job_id, marker)
        record_path = agent.book._record_path(job_id)
        durable = record_path.read_bytes()
        executor, starts = _executor_without_a_state_record(tmp_path, agent.policy, job_id)
        absent_reason = f"executor has no state for job {job_id!r}"
        retained_reason = (
            f"job {job_id!r} admitted, executor start never requested; "
            "cancel releases its admission charge"
        )

        with pytest.raises(AdmissionError, match="executor has no state for job") as resubmit:
            agent.submit(document, identity, executor)
        assert resubmit.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert resubmit.value.reason == absent_reason

        with pytest.raises(AdmissionError, match="executor has no state for job") as status_error:
            agent.status(job_id, identity, executor)
        assert status_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert status_error.value.reason == absent_reason
        assert status_error.value.reason != retained_reason

        # Cancel takes the executor's own stop path once the marker is not False.
        with pytest.raises(AdmissionError) as cancel_error:
            agent.cancel(job_id, "operator request", identity, executor)
        assert cancel_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert cancel_error.value.reason.startswith(absent_reason)
        assert cancel_error.value.reason != retained_reason

        assert starts == [], "the executor started a job whose durable state record is absent"
        assert record_path.read_bytes() == durable, "the admitted record changed"
        assert not agent.book._terminal_path(job_id).exists(), "a terminal record released the charge"
    finally:
        result.handle.close()


def test_terminal_submit_replay_after_restart_uses_only_the_durable_record(tmp_path):
    identities = (
        '[[identities]]\n'
        'transport = "peer"\n'
        'principal = "ops"\n'
        'group = "ops"\n'
        'uid = 1000\n'
        'gid = 100\n'
    )
    policy, _checkout = _policy(tmp_path, identities=identities)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    request["job_id"] = "ops-run-1"
    first = AgentAdmission(tmp_path / "state", policy, lambda: {}, clock=lambda: 123.5)
    model = first.request_model(request)
    capacity = _capacity()
    admitted = first.book.submit(
        model,
        authenticated_group=identity.group,
        capacity_provider=lambda: capacity,
        legacy_jobs_provider=lambda: (),
        wait_s=0,
    )
    assert admitted.handle is not None
    admitted.handle.complete()
    durable = first.book.status(request["job_id"], identity.group)
    assert durable is not None
    assert durable["schema"] == "fleet-admission-terminal/1"
    assert durable["state"] == "completed"
    assert durable["completed_at"] == 123.5

    restarted = AgentAdmission(tmp_path / "state", policy, lambda: {}, clock=lambda: 123.5)

    def forbidden_executor_read(_job_id):
        pytest.fail("terminal submit replay consulted executor memory")

    replay = restarted.submit(
        request, identity, SimpleNamespace(read_state=forbidden_executor_read),
    )
    assert replay == {
        "job_id": "ops-run-1", "state": "completed", "completed_at": 123.5,
    }
    assert restarted.status("ops-run-1", identity, None) == replay


def test_terminal_status_returns_persisted_executor_details_and_keeps_old_records_unknown():
    details = {
        "verdict": "PASS",
        "exit_code": 0,
        "lane": "r0-r1",
        "api": "fleet-host-agent/1",
        "collected_at": "2026-11-27T00:00:00Z",
        "result_sha256": "a" * 64,
        "result_size": 1234,
    }
    record = {"state": "completed", "completed_at": 123.5, **details}

    assert AgentAdmission._terminal_state("ops-run-2", record) == {
        "job_id": "ops-run-2", "state": "completed", "completed_at": 123.5, **details,
    }
    old_record = {"state": "completed", "completed_at": 123.5}
    assert AgentAdmission._terminal_state("ops-run-1", old_record) == {
        "job_id": "ops-run-1", "state": "completed", "completed_at": 123.5,
    }


def test_submit_validates_admission_handles_and_preserves_charge_when_start_fails(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    fake_handle = object()
    monkeypatch.setattr(agent_admission, "AdmissionHandle", type(fake_handle))
    agent.book.submit = lambda *_args, **_kwargs: AdmissionResult(
        {"schema": "fleet-admission-job/1"}, fake_handle, False,
    )
    executor = SimpleNamespace(start=lambda *_args: {"job_id": request["job_id"], "state": "running"})
    assert agent.submit(request, identity, executor) == {
        "job_id": request["job_id"], "state": "running",
    }

    request["job_id"] = "controller-run-2"
    executor.start = lambda *_args: (_ for _ in ()).throw(RuntimeError("executor unavailable"))
    with pytest.raises(AdmissionError, match="charge are retained") as start_error:
        agent.submit(request, identity, executor)
    assert start_error.value.exit_code == ExitCode.RUNNER_FAILURE
    assert agent._uncertain_start_handles[request["job_id"]] is fake_handle
    assert (agent._job_dir(request["job_id"]) / "request.json").is_file()

    request["job_id"] = "controller-run-3"
    executor.start = lambda *_args: None
    with pytest.raises(AdmissionError, match="start returned no job state") as invalid_state:
        agent.submit(request, identity, executor)
    assert invalid_state.value.exit_code == ExitCode.RUNNER_FAILURE
    assert agent._uncertain_start_handles[request["job_id"]] is fake_handle


def test_submit_retains_admission_handle_when_executor_start_is_interrupted(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    fake_handle = object()
    monkeypatch.setattr(agent_admission, "AdmissionHandle", type(fake_handle))
    agent.book.submit = lambda *_args, **_kwargs: AdmissionResult(
        {"schema": "fleet-admission-job/1"}, fake_handle, False,
    )

    class _Interrupted(BaseException):
        pass

    executor = SimpleNamespace(
        start=lambda *_args: (_ for _ in ()).throw(_Interrupted("executor launch interrupted")),
    )
    with pytest.raises(_Interrupted, match="executor launch interrupted"):
        agent.submit(request, identity, executor)

    assert agent._uncertain_start_handles[request["job_id"]] is fake_handle
    assert (agent._job_dir(request["job_id"]) / "request.json").is_file()


def test_submit_refuses_an_invalid_admission_handle(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    agent.book.submit = lambda *_args, **_kwargs: AdmissionResult({}, object(), False)
    with pytest.raises(AdmissionError, match="non-job handle") as error:
        agent.submit(_submit(), identity, object())
    assert error.value.exit_code == ExitCode.RUNNER_FAILURE


def test_status_uses_durable_records_and_maps_executor_failures(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    agent.book.status = lambda *_args: None
    with pytest.raises(AdmissionError, match="unknown job") as unknown:
        agent.status("missing", identity, None)
    assert unknown.value.exit_code == ExitCode.REFUSAL

    waiting = {"schema": "fleet-admission-waiting/1"}
    agent.book.status = lambda *_args: waiting
    assert agent.status("queued", identity, None) == {
        "job_id": "queued", "state": "queued", "reason": None,
    }

    terminal = {
        "schema": "fleet-admission-terminal/1", "state": "failed", "completed_at": 10.5,
        "result": "record only",
    }
    agent.book.status = lambda *_args: terminal
    assert agent.status("done", identity, None) == {
        "job_id": "done", "state": "failed", "completed_at": 10.5,
    }

    active = {"schema": "fleet-admission-job/1"}
    agent.book.status = lambda *_args: active
    with pytest.raises(AdmissionError, match="executor unavailable") as unavailable:
        agent.status("active", identity, None)
    assert unavailable.value.exit_code == ExitCode.RUNNER_FAILURE
    with pytest.raises(AdmissionError, match="executor has no state") as absent:
        agent.status("active", identity, SimpleNamespace(read_state=lambda _job_id: None))
    assert absent.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert agent.status(
        "active", identity,
        SimpleNamespace(read_state=lambda job_id: {"job_id": job_id, "state": "running"}),
    ) == {"job_id": "active", "state": "running"}


def test_cancel_handles_waiting_terminal_and_executor_stop_paths(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    agent.book.cancel = lambda *_args: None
    with pytest.raises(AdmissionError, match="unknown job") as unknown:
        agent.cancel("missing", "reason", identity, None)
    assert unknown.value.exit_code == ExitCode.REFUSAL

    agent.book.cancel = lambda *_args: {"schema": "fleet-admission-waiting/1"}
    assert agent.cancel("queued", "operator request", identity, None) == {
        "job_id": "queued", "state": "cancelled", "reason": "operator request",
    }

    agent.book.cancel = lambda *_args: {"schema": "fleet-admission-terminal/1"}
    with pytest.raises(AdmissionError, match="finished job") as terminal:
        agent.cancel("done", "reason", identity, None)
    assert terminal.value.exit_code == ExitCode.REFUSAL

    agent.book.cancel = lambda *_args: {"schema": "fleet-admission-job/1"}
    with pytest.raises(AdmissionError, match="executor unavailable") as unavailable:
        agent.cancel("active", "reason", identity, None)
    assert unavailable.value.exit_code == ExitCode.RUNNER_FAILURE
    executor = SimpleNamespace(
        request_stop=lambda *_args: None,
        read_state=lambda _job_id: {"job_id": "active", "state": "stopping"},
    )
    assert agent.cancel("active", "reason", identity, executor) == {
        "job_id": "active", "state": "stopping",
    }
    executor.read_state = lambda _job_id: None
    with pytest.raises(AdmissionError, match="executor has no state") as absent:
        agent.cancel("active", "reason", identity, executor)
    assert absent.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    executor.request_stop = lambda *_args: {"job_id": "active", "state": "running"}
    assert agent.cancel("active", "reason", identity, executor) == {
        "job_id": "active", "state": "running",
    }


def test_status_and_cancel_refuse_a_real_book_lease_without_executor_calls(tmp_path):
    identities = (
        '[[identities]]\n'
        'transport = "peer"\n'
        'principal = "ops"\n'
        'group = "ops"\n'
        'uid = 1000\n'
        'gid = 100\n'
    )
    policy, _checkout = _policy(tmp_path, identities=identities)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    lease_result = agent.book.reserve_lease(
        _lease_request(lease_id="ops-lease-1"),
        authenticated_group=identity.group,
        capacity_provider=lambda: _capacity(),
        legacy_jobs_provider=lambda: (),
        inspector=lambda _name: InspectorAnswer.NO_SUCH_OBJECT,
        wait_s=0,
    )
    assert lease_result.record["schema"] == "fleet-admission-lease/1"
    assert agent.book.status("ops-lease-1", identity.group)["schema"] == "fleet-admission-lease/1"
    calls = []
    executor = SimpleNamespace(
        read_state=lambda job_id: calls.append(("status", job_id)) or {"state": "running"},
        request_stop=lambda job_id, reason: calls.append(("cancel", job_id, reason)) or {"state": "stopping"},
    )

    with pytest.raises(AdmissionError, match="not an admitted job") as status_error:
        agent.status("ops-lease-1", identity, executor)
    with pytest.raises(AdmissionError, match="not an admitted job") as cancel_error:
        agent.cancel("ops-lease-1", "operator request", identity, executor)

    assert status_error.value.exit_code == ExitCode.REFUSAL
    assert cancel_error.value.exit_code == ExitCode.REFUSAL
    assert calls == []
    if lease_result.handle is not None:
        lease_result.handle.close()


def test_reserve_lease_validates_reconnects_and_creates_only_with_inspection(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})

    agent.book.status = lambda *_args: None
    with pytest.raises(AdmissionError, match="unknown lease id") as unknown:
        agent.reserve_lease("lease-1", identity, container_id="container-id")
    assert unknown.value.exit_code == ExitCode.REFUSAL

    record = {
        "schema": "fleet-admission-lease/1", "state": "bound", "released": False,
        "container_id": "container-id", "container_name": "runner",
    }
    agent.book.status = lambda *_args: {**record, "state": "tombstone"}
    with pytest.raises(AdmissionError, match="revoked lease") as revoked:
        agent.reserve_lease("lease-1", identity, container_id="container-id")
    assert revoked.value.exit_code == ExitCode.REFUSAL

    agent.book.status = lambda *_args: record
    with pytest.raises(AdmissionError, match="immutable binding") as mismatch:
        agent.reserve_lease("lease-1", identity, container_id="other-id")
    assert mismatch.value.exit_code == ExitCode.REFUSAL

    agent.container_inspector = lambda _container_id: {
        "id": "container-id", "name": "/runner", "labels": {"fleetd.lease": "lease-1"},
    }
    agent.book.resume_lease = lambda *_args: AdmissionResult({"state": "bound"}, object(), True)
    resumed = agent.reserve_lease("lease-1", identity, container_id="container-id")
    assert resumed.record == {"state": "bound"}
    assert resumed.handle is not None

    agent.book.resume_lease = lambda *_args: AdmissionResult({"state": "bound"}, None, True)
    with pytest.raises(AdmissionError, match="already has a live connection") as live:
        agent.reserve_lease("lease-1", identity, container_id="container-id")
    assert live.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    no_identity = AgentAdmission(tmp_path / "no-identity", policy, lambda: {})
    no_identity.book.status = lambda *_args: record
    with pytest.raises(AdmissionError, match="requires a container identity inspector") as no_identity_error:
        no_identity.reserve_lease(
            "lease-1", identity, container_id="container-id",
        )
    assert no_identity_error.value.exit_code == ExitCode.REFUSAL

    for kwargs in (
        {}, {"container_name": "runner"},
        {"container_name": "runner", "footprint": "small", "planned_cores": 1.0},
    ):
        with pytest.raises(AdmissionError, match="new lease requires") as missing_fields:
            agent.reserve_lease("lease-new", identity, **kwargs)
        assert missing_fields.value.exit_code == ExitCode.REFUSAL

    unconfigured_inspector = AgentAdmission(tmp_path / "no-inspector", policy, lambda: {})
    with pytest.raises(AdmissionError, match="injected object inspector") as no_inspector:
        unconfigured_inspector.reserve_lease(
            "lease-new", identity, container_name="runner", footprint="small",
            planned_cores=1.0, priority="gate",
        )
    assert no_inspector.value.exit_code == ExitCode.REFUSAL


def test_new_lease_returns_grant_or_maps_existing_and_revoked_records(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(
        tmp_path / "state", policy, lambda: {},
        inspector=lambda _name: InspectorAnswer.NO_SUCH_OBJECT,
    )
    request = {
        "container_name": "runner", "footprint": "small", "planned_cores": 1.0,
        "priority": "gate",
    }
    agent.book.reserve_lease = lambda *_args, **_kwargs: AdmissionResult(
        {"state": "tombstone", "released": True}, None, True,
    )
    with pytest.raises(AdmissionError, match="revoked lease") as revoked:
        agent.reserve_lease("lease-1", identity, **request)
    assert revoked.value.exit_code == ExitCode.REFUSAL

    agent.book.reserve_lease = lambda *_args, **_kwargs: AdmissionResult(
        {"state": "pending"}, None, True,
    )
    with pytest.raises(AdmissionError, match="lease already exists") as existing:
        agent.reserve_lease("lease-1", identity, **request)
    assert existing.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    grant = AdmissionResult({"state": "pending"}, object(), False)
    agent.book.reserve_lease = lambda *_args, **_kwargs: grant
    assert agent.reserve_lease("lease-1", identity, **request) is grant


def test_container_binding_inspection_failures_and_identity_mismatches_are_refused(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    with pytest.raises(AdmissionError, match="requires a container identity inspector") as no_inspector:
        agent._verify_container_binding("lease-1", "runner", "container-id")
    assert no_inspector.value.exit_code == ExitCode.REFUSAL

    agent.container_inspector = lambda _container_id: None
    with pytest.raises(AdmissionError, match="returned ERROR") as error_answer:
        agent._verify_container_binding("lease-1", "runner", "container-id")
    assert error_answer.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    agent._inspector_call = lambda _callback: (_ for _ in ()).throw(TimeoutError("slow identity"))
    with pytest.raises(AdmissionError, match="timed out") as timeout:
        agent._verify_container_binding("lease-1", "runner", "container-id")
    assert timeout.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    agent._inspector_call = lambda _callback: (_ for _ in ()).throw(RuntimeError("inspector broke"))
    with pytest.raises(AdmissionError, match="inspector failed") as failed:
        agent._verify_container_binding("lease-1", "runner", "container-id")
    assert failed.value.exit_code == ExitCode.QUEUED_WITHDRAWN

    for observed, message in (
        ({"id": "other", "name": "runner", "labels": {"fleetd.lease": "lease-1"}}, "immutable id"),
        ({"id": "container-id", "name": "other", "labels": {"fleetd.lease": "lease-1"}}, "name does not match"),
        ({"id": "container-id", "name": 42, "labels": {"fleetd.lease": "lease-1"}}, "name does not match"),
        ({"id": "container-id", "name": "runner", "labels": []}, "missing its fleetd.lease label"),
        ({"id": "container-id", "name": "runner", "labels": {}}, "missing its fleetd.lease label"),
    ):
        agent._inspector_call = lambda callback: callback()
        agent.container_inspector = lambda _container_id, value=observed: value
        with pytest.raises(AdmissionError, match=message) as refusal:
            agent._verify_container_binding("lease-1", "runner", "container-id")
        assert refusal.value.exit_code == ExitCode.REFUSAL

    agent.container_inspector = lambda _container_id: {
        "id": "container-id", "name": "/runner", "labels": {"fleetd.lease": "lease-1"},
    }
    assert agent._verify_container_binding("lease-1", "runner", "container-id") is None


def test_bind_revoke_and_reconcile_lease_results_preserve_exact_records(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    inspector = lambda _container_id: {
        "id": "container-id", "name": "runner", "labels": {"fleetd.lease": "lease-1"},
    }
    agent = AgentAdmission(
        tmp_path / "state", policy, lambda: {}, container_inspector=inspector,
        inspector=lambda _name: InspectorAnswer.NO_SUCH_OBJECT,
    )
    agent.book.status = lambda *_args: None
    with pytest.raises(AdmissionError, match="unknown lease id") as unknown:
        agent.bind_lease("lease-1", "container-id", identity, object())
    assert unknown.value.exit_code == ExitCode.REFUSAL

    record = {"schema": "fleet-admission-lease/1", "container_name": "runner"}
    agent.book.status = lambda *_args: record
    handle = object()
    agent.book.bind_lease = lambda *args: {"lease_id": args[0], "group": args[1], "state": "bound"}
    assert agent.bind_lease("lease-1", "container-id", identity, handle) == {
        "lease_id": "lease-1", "group": identity.group, "state": "bound",
    }
    agent.book.revoke_lease = lambda *_args: {"lease_id": "lease-1", "state": "tombstone"}
    assert agent.revoke_lease("lease-1", identity) == {"lease_id": "lease-1", "state": "tombstone"}

    no_inspector = AgentAdmission(tmp_path / "no-inspector", policy, lambda: {})
    with pytest.raises(AdmissionError, match="requires an injected object inspector") as no_reconcile:
        no_inspector.reconcile_lease("lease-1", identity)
    assert no_reconcile.value.exit_code == ExitCode.REFUSAL
    agent.book.reconcile_lease = lambda *args: {"lease_id": args[0], "state": "pending"}
    assert agent.reconcile_lease("lease-1", identity) == {"lease_id": "lease-1", "state": "pending"}

    assert no_inspector.reconcile_leases() == ()
    records = (
        {"lease_id": "bad", "group": identity.group},
        {"lease_id": "reconciled", "group": identity.group},
        {"lease_id": "unchanged", "group": identity.group},
    )
    agent.book.lease_records = lambda: records

    def reconcile(lease_id, _group, _inspector):
        if lease_id == "bad":
            raise RuntimeError("inspection uncertain")
        if lease_id == "unchanged":
            return None
        return {"lease_id": lease_id, "state": "released"}

    agent.book.reconcile_lease = reconcile
    assert agent.reconcile_leases() == ({"lease_id": "reconciled", "state": "released"},)


def _request_document(model):
    """The submit request document whose admission digest equals `model.digest()`."""

    return {
        "verb": "submit",
        "job_id": model.job_id,
        "repo": model.repo,
        "sha": model.sha,
        "base": model.base,
        "project": model.project,
        "lane": model.lane,
        "shard": model.shard,
        "resources": {
            "planned_cores": model.resources.planned_cores,
            "cpu_set": model.resources.cpu_set,
            "footprint": model.resources.footprint,
            "declared_peak_bytes": model.resources.declared_peak_bytes,
        },
        "priority": model.priority,
        "requested_by": {
            "client": model.requested_by_client,
            "version": model.requested_by_version,
            "run": model.requested_by_run,
        },
        "stores": model.stores,
        "extra_argv": list(model.extra_argv),
        "env": model.env,
        "dev": model.dev,
        "kind": model.kind,
    }


def _executor_without_a_state_record(tmp_path, policy, job_id):
    """A real HostJobExecutor whose private job directory holds no state record."""

    executor = _absent_executor(tmp_path, policy)
    (executor.jobs_dir / job_id).mkdir(mode=0o700)
    starts = []
    return SimpleNamespace(
        read_state=executor.read_state,
        request_stop=executor.request_stop,
        start=lambda *args: starts.append(args),
    ), starts


def _really_admitted_job(tmp_path):
    identities = (
        '[[identities]]\n'
        'transport = "peer"\n'
        'principal = "ops"\n'
        'group = "ops"\n'
        'uid = 1000\n'
        'gid = 100\n'
    )
    policy, _checkout = _policy(tmp_path, identities=identities)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    result = agent.book.submit(
        _request(job_id="ops-job-1"),
        authenticated_group=identity.group,
        capacity_provider=lambda: _capacity(),
        legacy_jobs_provider=lambda: (),
        wait_s=0,
    )
    assert result.handle is not None
    assert result.record["schema"] == "fleet-admission/1"
    return agent, identity, result


def _absent_executor(tmp_path, policy):
    """A real HostJobExecutor whose jobs directory exists but holds no state for the job."""

    state_dir = tmp_path / "host-state"
    (state_dir / "jobs").mkdir(parents=True, mode=0o700)
    (state_dir / "jobs").chmod(0o700)
    return HostJobExecutor(state_dir, policy, policy_path=tmp_path / "agent.toml")


def test_status_and_cancel_answer_seventy_five_when_the_executor_job_directory_is_absent(tmp_path):
    identities = (
        '[[identities]]\n'
        'transport = "peer"\n'
        'principal = "ops"\n'
        'group = "ops"\n'
        'uid = 1000\n'
        'gid = 100\n'
    )
    policy, _checkout = _policy(tmp_path, identities=identities)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {})
    result = agent.book.submit(
        _request(job_id="ops-job-1"),
        authenticated_group=identity.group,
        capacity_provider=lambda: _capacity(),
        legacy_jobs_provider=lambda: (),
        wait_s=0,
    )
    assert result.handle is not None
    executor = _absent_executor(tmp_path, policy)

    try:
        with pytest.raises(AdmissionError, match="executor has no state") as absent:
            agent.status("ops-job-1", identity, executor)
        assert absent.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert absent.value.reason == (
            "executor has no state for job 'ops-job-1': the executor job directory does not exist, "
            "so whether the job started is unknown"
        )

        with pytest.raises(AdmissionError, match="executor has no state") as cancelled:
            agent.cancel("ops-job-1", "operator request", identity, executor)
        assert cancelled.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert cancelled.value.reason == absent.value.reason
    finally:
        result.handle.close()


def test_status_accepts_a_job_admitted_by_a_real_book(tmp_path):
    agent, identity, result = _really_admitted_job(tmp_path)
    calls = []

    def read_state(job_id):
        calls.append(("status", job_id))
        return {"job_id": job_id, "state": "running"}

    executor = SimpleNamespace(read_state=read_state)
    assert agent.status("ops-job-1", identity, executor) == {
        "job_id": "ops-job-1", "state": "running",
    }
    assert calls == [("status", "ops-job-1")]
    assert agent.book.status("ops-job-1", identity.group) == result.record
    result.handle.close()


def test_cancel_accepts_a_job_admitted_by_a_real_book(tmp_path):
    agent, identity, result = _really_admitted_job(tmp_path)
    calls = []

    def request_stop(job_id, reason):
        calls.append(("cancel", job_id, reason))
        return {"job_id": job_id, "state": "stopping"}

    executor = SimpleNamespace(request_stop=request_stop)
    assert agent.cancel("ops-job-1", "operator request", identity, executor) == {
        "job_id": "ops-job-1", "state": "stopping",
    }
    assert calls == [("cancel", "ops-job-1", "operator request")]
    assert agent.book.status("ops-job-1", identity.group) == result.record
    result.handle.close()


_QUEUE_LEVELS = ("merge-gate", "dev", "gate", "campaign")


def _admitting_agent(tmp_path, *, identities=None):
    """A real AgentAdmission whose host facts let one controller-group job be admitted."""

    policy, _checkout = _policy(tmp_path, identities=identities)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(
        tmp_path / "state", policy, lambda: {}, legacy_jobs_provider=lambda: (),
    )
    agent._capacity_call = lambda _callback: _queue_capacity(identity)
    return agent, identity, policy


def _queue_capacity(identity):
    """Host capacity that lets one controller-group job be admitted without waiting."""

    base = _capacity()
    return replace(base, policy=replace(
        base.policy, priority_classes_by_principal=Fact.known({identity.group: _QUEUE_LEVELS}),
    ))


def _admitted_agent_job(agent, identity, request):
    """Admit the agent's own request model through the real book; the handle stays live."""

    model = agent.request_model(request)
    capacity = _queue_capacity(identity)
    result = agent.book.submit(
        model,
        authenticated_group=identity.group,
        capacity_provider=lambda: capacity,
        legacy_jobs_provider=lambda: (),
        wait_s=0,
    )
    assert result.handle is not None
    assert result.record["schema"] == "fleet-admission/1"
    return result


def _crashed_admitting_agent(tmp_path):
    """A real admitted job whose agent died before its executor start was requested."""

    agent, identity, policy = _admitting_agent(tmp_path)
    request = _submit()
    result = _admitted_agent_job(agent, identity, request)
    result.handle.close()
    return agent, identity, policy, request, result.record


def _admitted_record_json(agent, job_id):
    return json.loads(agent.book._record_path(job_id).read_text(encoding="utf-8"))


def _rewrite_admitted_record(agent, job_id, marker=_ABSENT_MARKER):
    """Rewrite a durable admitted record as a crashed or tampered writer could."""

    path = agent.book._record_path(job_id)
    record = json.loads(path.read_text(encoding="utf-8"))
    if marker is _ABSENT_MARKER:
        record.pop("start_requested", None)
    else:
        record["start_requested"] = marker
    path.write_text(json.dumps(record), encoding="utf-8")
    return record


def test_executor_start_observes_the_durable_start_requested_marker(tmp_path):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    seen = []

    def start(_request, handle):
        seen.append(_admitted_record_json(agent, job_id))
        handle.close()
        return {"job_id": job_id, "state": "running"}

    assert agent.submit(request, identity, SimpleNamespace(start=start)) == {
        "job_id": job_id, "state": "running",
    }
    assert len(seen) == 1
    assert seen[0]["start_requested"] is True


def test_a_failed_start_requested_write_prevents_the_start_and_cancel_releases_it(tmp_path, monkeypatch):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    calls = []

    def fail_marker_write(path, value):
        if value.get("start_requested") is True:
            raise AdmissionError(
                ExitCode.QUEUED_WITHDRAWN, "cannot atomically write admission record: marker write failed",
            )
        return real_atomic_json(path, value)

    real_atomic_json = admission_module._atomic_json
    monkeypatch.setattr(admission_module, "_atomic_json", fail_marker_write)
    executor = SimpleNamespace(
        start=lambda _request, _handle: calls.append("start") or {"job_id": job_id, "state": "running"},
        read_state=lambda _job_id: None,
    )

    with pytest.raises(AdmissionError, match="not requested") as start_error:
        agent.submit(request, identity, executor)
    assert start_error.value.exit_code == ExitCode.RUNNER_FAILURE
    assert calls == [], "executor.start ran although its start marker was not written"
    assert _admitted_record_json(agent, job_id)["start_requested"] is False
    assert agent.book.is_live(job_id) is False, "the failed start kept its job flock"
    assert job_id not in agent._uncertain_start_handles

    with pytest.raises(AdmissionError, match="will not start") as released:
        agent.cancel(job_id, "operator request", identity, executor)
    assert released.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert not agent.book._record_path(job_id).exists()
    assert agent.book._terminal_path(job_id).exists()


def test_a_crashed_unstarted_job_answers_seventy_five_and_cancel_releases_it(tmp_path):
    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    executor = SimpleNamespace(
        read_state=lambda _job_id: pytest.fail("the marker check did not precede the executor read"),
        start=lambda *_args: pytest.fail("the released job was started"),
    )
    retained_reason = (
        f"job {job_id!r} admitted, executor start never requested; "
        "cancel releases its admission charge"
    )

    with pytest.raises(AdmissionError) as status_error:
        agent.status(job_id, identity, executor)
    assert status_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert status_error.value.reason == retained_reason

    with pytest.raises(AdmissionError) as submit_error:
        agent.submit(request, identity, executor)
    assert submit_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert submit_error.value.reason == retained_reason

    with pytest.raises(AdmissionError) as cancel_error:
        agent.cancel(job_id, "operator request", identity, executor)
    assert cancel_error.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert cancel_error.value.reason == (
        f"job {job_id!r} admitted, executor start never requested; "
        "the admission charge is released and this job id will not start"
    )
    assert not agent.book._record_path(job_id).exists()
    assert agent.book._terminal_path(job_id).exists()
    completed = agent.status(job_id, identity, None)
    assert completed["job_id"] == job_id
    assert completed["state"] == "completed"
    assert agent.submit(request, identity, executor)["state"] == "completed"


def test_cancel_waits_for_the_submit_lock_before_releasing_the_charge(tmp_path):
    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    lock_fd = agent._submit_lock(job_id)
    attempted = threading.Event()
    done = threading.Event()
    outcomes = {}
    real_submit_lock = agent._submit_lock

    def observed_submit_lock(asked):
        attempted.set()
        return real_submit_lock(asked)

    agent._submit_lock = observed_submit_lock

    def run_cancel():
        try:
            outcomes["result"] = agent.cancel(job_id, "operator request", identity, SimpleNamespace(
                request_stop=lambda *_args: pytest.fail("the retained charge took the stop path"),
                read_state=lambda _job_id: None,
            ))
        except BaseException as exc:
            outcomes["error"] = exc
        finally:
            done.set()

    thread = threading.Thread(target=run_cancel, name="cancel-waiter", daemon=True)
    thread.start()
    try:
        assert attempted.wait(3), "cancel did not reach the submit lock before the failure watchdog"
        assert not done.is_set(), "cancel released the charge while another thread held the submit lock"
        assert not agent.book._terminal_path(job_id).exists()
    finally:
        os.close(lock_fd)
    assert done.wait(3), "cancel did not finish after the submit lock was released"
    error = outcomes.get("error")
    assert isinstance(error, AdmissionError)
    assert error.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert agent.book._terminal_path(job_id).exists()
    assert not agent.book._record_path(job_id).exists()
    thread.join(timeout=3)
    assert not thread.is_alive()


def test_cancel_during_a_blocked_start_releases_nothing_and_stops_after_it_returns(tmp_path):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    start_entered = threading.Event()
    release_start = threading.Event()
    start_returned = threading.Event()
    handles = []
    outcomes = {}

    def start(_request, handle):
        handles.append(handle)
        start_entered.set()
        assert release_start.wait(3), "the start was not released before the failure watchdog"
        start_returned.set()
        return {"job_id": job_id, "state": "running"}

    def request_stop(_job_id, _reason):
        assert start_returned.wait(3), "the stop path ran before the start returned"
        return {"job_id": job_id, "state": "stopping"}

    executor = SimpleNamespace(start=start, request_stop=request_stop, read_state=lambda _job_id: None)

    def run_submit():
        try:
            outcomes["submit"] = agent.submit(dict(request), identity, executor)
        except BaseException as exc:
            outcomes["submit_error"] = exc

    submit_thread = threading.Thread(target=run_submit, name="blocked-start", daemon=True)
    submit_thread.start()
    try:
        assert start_entered.wait(3), "the start did not begin before the failure watchdog"
        assert _admitted_record_json(agent, job_id)["start_requested"] is True
        release_start.set()
        cancelled = agent.cancel(job_id, "operator request", identity, executor)
        assert cancelled == {"job_id": job_id, "state": "stopping"}
        assert start_returned.is_set(), "the stop path did not wait for the blocked start"
        assert not agent.book._terminal_path(job_id).exists()
        assert agent.book._record_path(job_id).exists()
        assert _admitted_record_json(agent, job_id)["start_requested"] is True
        submit_thread.join(timeout=3)
        assert not submit_thread.is_alive()
        assert outcomes["submit"] == {"job_id": job_id, "state": "running"}
    finally:
        release_start.set()
        submit_thread.join(timeout=3)
        for handle in handles:
            if handle.live:
                handle.close()


def test_a_marker_that_turns_true_between_cancel_and_the_lock_releases_nothing(tmp_path):
    agent, identity, policy, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    real_cancel = agent.book.cancel

    def cancel_then_mark(asked, group):
        record = real_cancel(asked, group)
        if record is not None and agent.book._record_path(asked).exists():
            _rewrite_admitted_record(agent, asked, True)
        return record

    agent.book.cancel = cancel_then_mark
    executor = _absent_executor(tmp_path, policy)

    with pytest.raises(AdmissionError, match="executor has no state") as refused:
        agent.cancel(job_id, "operator request", identity, executor)
    assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert not agent.book._terminal_path(job_id).exists()
    assert agent.book._record_path(job_id).exists()
    assert _admitted_record_json(agent, job_id)["start_requested"] is True


@pytest.mark.parametrize("marker", [_ABSENT_MARKER, 0, None, "false"])
def test_cancel_releases_nothing_when_the_marker_is_absent_or_not_boolean(tmp_path, marker):
    agent, identity, policy, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    _rewrite_admitted_record(agent, job_id, marker)
    executor = _absent_executor(tmp_path, policy)

    with pytest.raises(AdmissionError, match="executor has no state") as refused:
        agent.cancel(job_id, "operator request", identity, executor)
    assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert not agent.book._terminal_path(job_id).exists()
    assert agent.book._record_path(job_id).exists()


def test_cancel_releases_nothing_while_the_job_flock_is_still_held(tmp_path):
    agent, identity, policy = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    result = _admitted_agent_job(agent, identity, request)
    try:
        assert _admitted_record_json(agent, job_id)["start_requested"] is False
        executor = _absent_executor(tmp_path, policy)
        with pytest.raises(AdmissionError, match="executor has no state") as refused:
            agent.cancel(job_id, "operator request", identity, executor)
        assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert not agent.book._terminal_path(job_id).exists()
        assert agent.book._record_path(job_id).exists()
    finally:
        result.handle.close()


def test_recovery_retains_a_never_requested_job_and_a_later_cancel_releases_it(tmp_path):
    agent, identity, policy, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    outcomes = JobRecovery(agent.book, agent.state_dir, policy).recover_jobs()

    assert outcomes[0]["job_id"] == job_id
    assert outcomes[0]["status"] == "retained"
    assert "state.json" in outcomes[0]["reason"], outcomes[0]["reason"]
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()
    assert not (agent.state_dir / "jobs" / job_id / "state.json").exists()

    with pytest.raises(AdmissionError, match="will not start") as released:
        agent.cancel(job_id, "operator request", identity, _absent_executor(tmp_path, policy))
    assert released.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert not agent.book._record_path(job_id).exists()
    assert agent.book._terminal_path(job_id).exists()


def test_cancel_releases_nothing_when_the_marker_is_true_and_the_start_failed(tmp_path):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    executor = SimpleNamespace(
        start=lambda *_args: (_ for _ in ()).throw(RuntimeError("executor unavailable")),
        request_stop=lambda _job_id, _reason: {"job_id": job_id, "state": "stopping"},
        read_state=lambda _job_id: {"job_id": job_id, "state": "stopping"},
    )

    with pytest.raises(AdmissionError, match="charge are retained") as start_error:
        agent.submit(request, identity, executor)
    assert start_error.value.exit_code == ExitCode.RUNNER_FAILURE
    assert _admitted_record_json(agent, job_id)["start_requested"] is True
    assert agent._uncertain_start_handles[job_id].live is True

    try:
        cancelled = agent.cancel(job_id, "operator request", identity, executor)
        assert cancelled["job_id"] == job_id
        assert cancelled["state"] in {"running", "stopping"}
        assert not agent.book._terminal_path(job_id).exists()
        assert agent.book._record_path(job_id).exists()
        assert _admitted_record_json(agent, job_id)["start_requested"] is True
    finally:
        handle = agent._uncertain_start_handles.pop(job_id, None)
        if handle is not None and handle.live:
            handle.close()


def test_mark_start_requested_requires_this_book_s_live_unchanged_record(tmp_path):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    result = _admitted_agent_job(agent, identity, request)
    try:
        foreign_book = admission_module.AdmissionBook(
            tmp_path / "foreign-state", clock=lambda: 1.0, waiter=lambda _seconds: None,
        )
        foreign = foreign_book.submit(
            agent.request_model(_submit()),
            authenticated_group=identity.group,
            capacity_provider=lambda: _queue_capacity(identity),
            legacy_jobs_provider=lambda: (),
            wait_s=0,
        )
        try:
            with pytest.raises(AdmissionError, match="this book's live job handle") as foreign_handle:
                agent.book.mark_start_requested(foreign.handle)
            assert foreign_handle.value.exit_code == ExitCode.REFUSAL

            record = json.loads(agent.book._record_path(job_id).read_text(encoding="utf-8"))
            record["digest"] = "b" * 64
            agent.book._record_path(job_id).write_text(json.dumps(record), encoding="utf-8")
            with pytest.raises(AdmissionError, match="changed before the start request marker") as changed:
                agent.book.mark_start_requested(result.handle)
            assert changed.value.exit_code == ExitCode.REFUSAL
            assert result.handle.live is True
        finally:
            foreign.handle.close()

        result.handle.close()
        with pytest.raises(AdmissionError, match="this book's live job handle") as closed_handle:
            agent.book.mark_start_requested(result.handle)
        assert closed_handle.value.exit_code == ExitCode.REFUSAL
    finally:
        if result.handle.live:
            result.handle.close()


def test_an_interrupted_start_requested_write_is_re_raised_and_starts_nothing(tmp_path, monkeypatch):
    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    starts = []

    class _Interrupted(BaseException):
        pass

    def fail_marker_write(path, value):
        if value.get("start_requested") is True:
            raise _Interrupted("marker write interrupted")
        return real_atomic_json(path, value)

    real_atomic_json = admission_module._atomic_json
    monkeypatch.setattr(admission_module, "_atomic_json", fail_marker_write)
    executor = SimpleNamespace(
        start=lambda *_args: starts.append("start") or pytest.fail("the start ran after an interrupted marker write"),
    )

    with pytest.raises(_Interrupted, match="marker write interrupted"):
        agent.submit(request, identity, executor)
    assert starts == []
    assert job_id not in agent._uncertain_start_handles
    assert agent.book.is_live(job_id) is False
    assert _admitted_record_json(agent, job_id)["start_requested"] is False


def test_cancel_refuses_a_job_that_finishes_between_the_read_and_the_lock(tmp_path):
    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    real_cancel = agent.book.cancel

    def cancel_then_finish(asked, group):
        record = real_cancel(asked, group)
        if record is not None:
            terminal = {
                "schema": "fleet-admission-terminal/1",
                "job_id": asked,
                "group": record["group"],
                "digest": record["digest"],
                "state": "completed",
                "completed_at": 10.0,
            }
            agent.book._terminal_path(asked).write_text(json.dumps(terminal), encoding="utf-8")
            agent.book._record_path(asked).unlink()
        return record

    agent.book.cancel = cancel_then_finish
    with pytest.raises(AdmissionError, match="finished job") as finished:
        agent.cancel(job_id, "operator request", identity, SimpleNamespace(
            request_stop=lambda *_args: pytest.fail("a finished job took the stop path"),
            read_state=lambda _job_id: None,
        ))
    assert finished.value.exit_code == ExitCode.REFUSAL
    assert agent.book._terminal_path(job_id).exists()
    assert not agent.book._record_path(job_id).exists()


def test_a_repeated_submit_of_a_marker_false_job_whose_lock_is_held_takes_the_real_book_path(tmp_path):
    """L6: the live-holder branch of a repeated submit must be driven by a real flock."""

    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    result = _admitted_agent_job(agent, identity, request)
    starts = []
    try:
        assert _admitted_record_json(agent, job_id)["start_requested"] is False
        assert agent.book.is_live(job_id) is True, "the held job flock is not live"
        called = []
        real_is_live = agent.book.is_live

        def observed_is_live(asked):
            called.append(asked)
            return real_is_live(asked)

        agent.book.is_live = observed_is_live
        recording = SimpleNamespace(
            start=lambda *args: starts.append(args) or pytest.fail("a repeated submit started the job"),
            read_state=lambda _job_id: None,
        )
        with pytest.raises(AdmissionError, match="executor has no state") as refused:
            agent.submit(request, identity, recording)
        assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert called == [job_id], "a repeated submit did not consult the real job flock"
        assert starts == []
        assert not agent.book._terminal_path(job_id).exists()
        assert agent.book._record_path(job_id).exists()
    finally:
        result.handle.close()


def test_a_marker_that_turns_true_before_the_lock_closes_the_retained_handle(tmp_path):
    """L6: the retained outcome of a re-read must close the handle it resumed."""

    agent, identity, policy, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    real_cancel = agent.book.cancel
    assert agent.book.is_live(job_id) is False

    def cancel_then_mark(asked, group):
        record = real_cancel(asked, group)
        if record is not None and agent.book._record_path(asked).exists():
            _rewrite_admitted_record(agent, asked, True)
        return record

    agent.book.cancel = cancel_then_mark
    executor = _absent_executor(tmp_path, policy)
    with pytest.raises(AdmissionError, match="executor has no state") as refused:
        agent.cancel(job_id, "operator request", identity, executor)
    assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()
    assert _admitted_record_json(agent, job_id)["start_requested"] is True
    # The resumed flock is closed on every outcome: a leaked one still reads live.
    assert agent.book.is_live(job_id) is False, "the retained outcome kept its resumed handle live"


def test_a_status_whose_false_marker_turns_true_before_the_free_lock_check_answers_the_state(tmp_path):
    """L5: the re-read answer is today's path when the record is no longer never-requested."""

    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    real_status = agent.book.status
    turned = []

    def status_then_mark(asked, group):
        record = real_status(asked, group)
        if not turned:
            turned.append(True)
            _rewrite_admitted_record(agent, asked, True)
        return record

    agent.book.status = status_then_mark
    reading = SimpleNamespace(read_state=lambda asked: {"job_id": asked, "state": "running"})
    assert agent.status(job_id, identity, reading) == {"job_id": job_id, "state": "running"}
    assert turned == [True]
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()


_TERMINAL_DETAILS = {
    "verdict": "PASS",
    "exit_code": 0,
    "lane": "r0-r1",
    "api": "fleet-host-agent/1",
    "collected_at": "2026-11-30T00:00:00Z",
    "result_sha256": "a" * 64,
    "result_size": 10,
}


def test_a_status_whose_first_read_shows_marker_false_answers_the_completed_record(tmp_path):
    """L5: a record completed between the first read and the free-flock check is not never-requested."""

    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    assert _admitted_record_json(agent, job_id)["start_requested"] is False
    real_status = agent.book.status
    finished = []

    def status_then_finish(asked, group):
        record = real_status(asked, group)
        if not finished:
            finished.append(True)
            resumed = agent.book.resume_job(asked, group)
            assert resumed.handle is not None
            resumed.handle.complete(terminal_details=_TERMINAL_DETAILS)
        return record

    agent.book.status = status_then_finish
    reading = SimpleNamespace(
        read_state=lambda _job_id: pytest.fail("the never-requested answer won a race it must not win"),
    )
    answer = agent.status(job_id, identity, reading)
    assert answer["state"] == "completed"
    assert answer["verdict"] == "PASS"
    assert not agent.book._record_path(job_id).exists()


def test_a_status_whose_second_read_finds_no_record_takes_the_ordinary_path(tmp_path):
    """L5: the re-read only narrows the never-requested answer; a vanishing record changes nothing."""

    agent, identity, _policy_object, request, _record = _crashed_admitting_agent(tmp_path)
    job_id = request["job_id"]
    real_status = agent.book.status
    reads = []

    def status_then_vanish(asked, group):
        if reads:
            reads.append(None)
            return None
        record = real_status(asked, group)
        reads.append(record)
        return record

    agent.book.status = status_then_vanish
    reading = SimpleNamespace(read_state=lambda asked: {"job_id": asked, "state": "running"})
    assert agent.status(job_id, identity, reading) == {"job_id": job_id, "state": "running"}
    assert reads[0]["start_requested"] is False
    assert reads[1] is None
    # The answer released nothing: the durable charge is still on disk.
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()


def test_a_marker_write_that_fails_after_the_rename_starts_nothing_and_retains_the_charge(tmp_path, monkeypatch):
    """L6: a rename that landed and a failed directory fsync still starts nothing."""

    agent, identity, _policy_object = _admitting_agent(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    calls = []
    real_fsync_dir = admission_module._fsync_dir

    def fail_after_the_rename(path):
        try:
            landed = json.loads((path / f"{job_id}.json").read_text(encoding="utf-8"))
        except OSError:
            landed = {}
        if landed.get("start_requested") is True:
            raise OSError("simulated directory fsync failure")
        return real_fsync_dir(path)

    monkeypatch.setattr(admission_module, "_fsync_dir", fail_after_the_rename)
    executor = SimpleNamespace(
        start=lambda *_args: calls.append("start"),
        read_state=lambda _job_id: None,
        request_stop=lambda *_args: None,
    )
    with pytest.raises(AdmissionError, match="charge is retained") as start_error:
        agent.submit(request, identity, executor)
    assert start_error.value.exit_code == ExitCode.RUNNER_FAILURE
    assert calls == [], "executor.start ran although its marker write was not durable"
    assert _admitted_record_json(agent, job_id)["start_requested"] is True
    assert agent.book.is_live(job_id) is False, "the failed marker write kept its job flock"
    assert job_id not in agent._uncertain_start_handles
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()

    # FD-104's third way: the marker reads true, nothing started, and no state
    # record can exist, so nothing can release the retained charge.
    with pytest.raises(AdmissionError, match="executor has no state") as absent:
        agent.status(job_id, identity, executor)
    assert absent.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    with pytest.raises(AdmissionError, match="executor has no state") as refused_cancel:
        agent.cancel(job_id, "operator request", identity, executor)
    assert refused_cancel.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    with pytest.raises(AdmissionError, match="executor has no state") as repeated:
        agent.submit(request, identity, executor)
    assert repeated.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()


_EXECUTOR_KEYS = 'runner_user = "vscode"\nexecutor_enabled = true\n'


def _executor_enabled_agent(tmp_path):
    """A real AgentAdmission whose policy also enables the real HostJobExecutor."""

    policy, _checkout = _policy(tmp_path)
    path = tmp_path / "agent.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "max_connections = 4\n", f"max_connections = 4\n{_EXECUTOR_KEYS}",
        ),
        encoding="utf-8",
    )
    policy = load_agent_policy(path)
    identity = policy.resolve_peer(1000, 100)
    agent = AgentAdmission(tmp_path / "state", policy, lambda: {}, legacy_jobs_provider=lambda: ())
    agent._capacity_call = lambda _callback: _queue_capacity(identity)
    return agent, identity, policy


class _FaultScope:
    """The operating-system scope boundary; a non-failing start is a confirmed one."""

    def __init__(self, fault=None):
        self.fault = fault
        self.calls = []

    def launch(self, unit, argv, lock_fd, handshake_read_fd, handshake_write_fd):
        self.calls.append((unit, list(argv), lock_fd))
        if self.fault == "launch-raises":
            raise RuntimeError("simulated scope launch failure")
        if self.fault == "launch-inactive":
            return ScopeState(unit, False, 4201)
        if self.fault == "launch-wrong-unit":
            return ScopeState(f"{unit}-other", True, 4202)
        if self.fault == "launch-zero-pid":
            return ScopeState(unit, True, 0)
        return ScopeState(unit, True, 4242)


_LAUNCH_FAULTS = ("launch-raises", "launch-inactive", "launch-wrong-unit", "launch-zero-pid")
_WRITE_FAULTS = ("write-before-rename", "write-interrupted")
_UNCONFIRMED_FAULTS = _LAUNCH_FAULTS + _WRITE_FAULTS
_CONFIRMED_AFTER_RENAME = "write-after-rename"
_START_ERRORS = {
    "launch-raises": "simulated scope launch failure",
    "launch-inactive": "executor scope start was not confirmed",
    "launch-wrong-unit": "executor scope start was not confirmed",
    "launch-zero-pid": "executor scope start was not confirmed",
    "write-before-rename": "cannot persist executor state: simulated confirmed write failure",
    "write-interrupted": "simulated interrupt during the confirmed write",
}


def _confirmed_write_fault(monkeypatch, fault, job_dir):
    """Fail the confirmed `state.json` write before or after its rename, delegating otherwise.

    The after-rename fault fires only while the confirmed write is running: `start`
    is the one caller that raises `start_confirmed` to true, so every later write of
    an ordinary confirmed record (a cancel, a repeated submit, the worker) reaches
    the real `_atomic_json`.
    """

    real_atomic = executor_module._atomic_json
    real_fsync = executor_module._fsync_directory
    armed = {"confirmed": False}

    def atomic_json(path, document):
        if document.get("start_confirmed") is True and fault in _WRITE_FAULTS:
            if fault == "write-interrupted":
                raise KeyboardInterrupt(_START_ERRORS[fault])
            raise AdmissionError(ExitCode.RUNNER_FAILURE, _START_ERRORS[fault])
        if document.get("start_confirmed") is True and fault == _CONFIRMED_AFTER_RENAME:
            # Arm only for the transition the start makes: a later write of an
            # already-confirmed record (a cancel) must reach the real writer.
            try:
                current = json.loads(Path(path).read_text(encoding="utf-8"))
            except OSError:
                current = {}
            armed["confirmed"] = current.get("start_confirmed") is not True
        return real_atomic(path, document)

    def fsync_directory(path):
        if armed["confirmed"] and fault == _CONFIRMED_AFTER_RENAME and path == job_dir:
            try:
                landed = json.loads((path / "state.json").read_text(encoding="utf-8"))
            except OSError:
                landed = {}
            if landed.get("start_confirmed") is True:
                armed["confirmed"] = False
                raise OSError("simulated directory fsync failure after the rename")
        return real_fsync(path)

    monkeypatch.setattr(executor_module, "_atomic_json", atomic_json)
    monkeypatch.setattr(executor_module, "_fsync_directory", fsync_directory)


def _faulted_start(tmp_path, monkeypatch, fault):
    """One request submitted through the agent's real submit path under one start fault."""

    agent, identity, policy = _executor_enabled_agent(tmp_path)
    state_dir = tmp_path / "state"
    request = _submit()
    job_id = request["job_id"]
    job_dir = state_dir / "jobs" / job_id
    scope = _FaultScope(fault)
    _confirmed_write_fault(monkeypatch, fault, job_dir)
    executor = HostJobExecutor(
        state_dir, policy, policy_path=tmp_path / "agent.toml", scope_launcher=scope,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        guard_presence=lambda: False,
        clock=lambda: "2026-12-01T00:00:00Z",
    )
    counted = _CountedExecutor(executor)
    raised: dict[str, BaseException] = {}
    try:
        agent.submit(request, identity, counted)
    except BaseException as exc:
        raised["exc"] = exc
    else:
        pytest.fail(f"the faulted start {fault} answered as a successful submit")
    handle = agent._uncertain_start_handles.get(job_id)
    assert handle is not None
    return SimpleNamespace(
        agent=agent, identity=identity, policy=policy, state_dir=state_dir, request=request,
        job_id=job_id, job_dir=job_dir, scope=scope, executor=counted, inner=executor,
        raised=raised["exc"],
        handle=handle,
    )


_ADMITTED_JOB_SCHEMAS = ("fleet-admission/1", "fleet-admission-job/1")


def _held_charge(agent, job_id):
    """The admitted record, its listed charge and the live job lock, as an agent verb sees them."""

    record = agent.book.status(job_id, "controller")
    assert record is not None and record["schema"] in _ADMITTED_JOB_SCHEMAS
    assert record["start_requested"] is True
    assert agent.book._record_path(job_id).exists()
    assert not agent.book._terminal_path(job_id).exists()
    assert agent.book.is_live(job_id) is True
    assert job_id in {row["job_id"] for row in agent.book.admitted_job_records()}


def _durable_state(job_dir):
    return json.loads((job_dir / "state.json").read_text(encoding="utf-8"))


def _bounded_waiter(limit, name="the worker's retry waiter"):
    """A worker waiter that gives up instead of spinning until the lane limit.

    The worker's retry loops (`_finish_unstarted`, `_publish_terminal`,
    `_retry_state_save`) retry on `AdmissionError`/`OSError`/`ValueError`, so a
    waiter that gives up leaves them. A `BaseException` does not stop the worker
    by itself: `_handle_run_error` settles it through
    `_settle_worker_interruption`, which catches `BaseException` and retries. Each
    test worker therefore replaces that one error-handling method with
    `_reraising_settle`: a regression that reaches a retry in a test then fails
    there, quickly, instead of hanging until the lane limit (FD-104 M1).
    """

    calls = []

    def give_up(_seconds):
        calls.append(len(calls) + 1)
        if len(calls) >= limit:
            raise AssertionError(
                f"{name} was asked to wait {len(calls)} times: a retry loop is spinning "
                "instead of reaching its assertion"
            )

    return give_up, calls


def _reraising_settle(interrupted):
    """Re-raise a settled exception instead of retrying it.

    This replaces a worker's `_settle_worker_interruption` on the test workers
    only, so that a regression fails instead of hanging: the real method catches
    `BaseException`, retries, and would swallow the bounded waiter's failure and
    loop until the lane limit.
    """

    raise interrupted


class _CountedExecutor:
    """A delegating executor that counts every executor start it is asked to perform.

    The retried submits assert that a second worker never starts, so the count
    is bound to the start that actually happened: `start` delegates unchanged
    and records it. Every start after the first raises, so a retried submit that
    reached `executor.start` fails on its own rather than only on the assertion.
    """

    def __init__(self, inner):
        self.inner = inner
        self.starts = 0

    def start(self, request, admission):
        self.starts += 1
        if self.starts > 1:
            raise AssertionError(
                f"a retried submit asked the executor to start the job again (start #{self.starts})"
            )
        return self.inner.start(request, admission)

    def request_stop(self, job_id, reason):
        return self.inner.request_stop(job_id, reason)

    def read_state(self, job_id):
        return self.inner.read_state(job_id)


@pytest.mark.parametrize("fault", _UNCONFIRMED_FAULTS)
def test_a_start_requested_and_never_confirmed_keeps_its_charge_to_the_end(tmp_path, monkeypatch, fault):
    """FD-104 a-d: a confirmed start never happens, so the charge is retained to the end."""

    scenario = _faulted_start(tmp_path, monkeypatch, fault)
    job_id, job_dir = scenario.job_id, scenario.job_dir

    if fault == "write-interrupted":
        assert isinstance(scenario.raised, KeyboardInterrupt)
    else:
        assert isinstance(scenario.raised, AdmissionError)
        assert scenario.raised.exit_code == ExitCode.RUNNER_FAILURE
        assert "executor start failed; durable request and admission charge are retained" in (
            scenario.raised.reason
        )
    _held_charge(scenario.agent, job_id)
    assert scenario.handle.live

    durable = _durable_state(job_dir)
    assert durable["start_confirmed"] is False
    assert durable["start_error"] == _START_ERRORS[fault]
    # Nothing raises the state above `starting` before a lane runs: the start was
    # never confirmed, so the worker refuses the request instead of rewriting it.
    assert durable["state"] == "starting"

    # Retry 1 of the report's table: the same request, agent alive, before a
    # cancel. The reply is the durable state document and no second worker starts.
    retried_before_cancel = scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert retried_before_cancel["job_id"] == job_id
    assert retried_before_cancel["state"] == "starting"
    assert "start_error" in retried_before_cancel
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"

    answer = scenario.agent.status(job_id, scenario.identity, scenario.executor)
    assert answer["job_id"] == job_id
    assert answer["start_confirmed"] is False
    assert answer["start_error"] == _START_ERRORS[fault]

    # The cancel before any lane has run takes the ordinary stop path and answers
    # the stopped document: no lane has exited, so `request_stop` accepts it.
    cancelled = scenario.agent.cancel(job_id, "operator request", scenario.identity, scenario.executor)
    assert cancelled["state"] == "stopping"
    assert cancelled["cancel_requested"] is True
    cancelled_state = _durable_state(job_dir)
    assert cancelled_state["start_confirmed"] is False
    _held_charge(scenario.agent, job_id)

    # Retry 2: after a cancel the same request answers the cancelled document again.
    repeated = scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert repeated["state"] == "stopping"
    assert repeated == _durable_state(job_dir)
    assert scenario.executor.starts == 1, "a repeated submit launched the scope a second time"

    worker_lock_fd = os.dup(scenario.handle.fileno())
    worker = HostJobWorker(
        scenario.state_dir, scenario.policy, job_id, worker_lock_fd,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        runner_factory=lambda _identity: SimpleNamespace(),
        # The pre-lane finalization path, which only a regression that ignores
        # the start gate reaches, is bounded here: the Docker and procfs
        # boundaries answer "no container, this process is the scope", so that
        # path reaches its own publication and fails an assertion instead of
        # retrying a scope read that raises. The waiter alone cannot bound it
        # (FD-104 M5): `_settle_worker_interruption` catches every exception its
        # retry raises and loops, so this worker's copy of that method re-raises
        # instead (see the assignment below). Neither fake is used while the
        # gate refuses the request.
        docker=SimpleNamespace(
            job_containers=lambda _job_id: (),
            inspect=lambda _container_id: None,
            remove_stopped=lambda _container_id: None,
        ),
        scope_process_reader=lambda _unit: (os.getpid(),),
        run_gate_finder=lambda _name: None, waiter=_bounded_waiter(3)[0],
    )
    worker._settle_worker_interruption = _reraising_settle
    try:
        # The confirmed write never landed, so the worker refuses to consume
        # the request: exit 70, no result, nothing released.
        assert worker.run() == int(ExitCode.RUNNER_FAILURE)
        assert not (job_dir / "result.json").exists()
        assert not (job_dir / "terminal-pending.json").exists()
        assert not (job_dir / "result-pending.json").exists()
        # The cancelled job's state stays `stopping`: the worker refuses the
        # unconfirmed start before it consumes or rewrites anything.
        assert _durable_state(job_dir)["state"] == "stopping"

        # Retry 5: the agent restarts while the worker's descriptor holds the job
        # lock. `handoff()` closes the agent's fd without unlocking, so the
        # worker's descriptor of the same open file description keeps the lock; a
        # submit through a new AgentAdmission answers the state document and
        # starts nothing. `close()` here would unlock the live worker's lock.
        scenario.handle.handoff()
        assert scenario.handle.live is False
        assert scenario.agent.book.is_live(job_id) is True
        restarted_agent = AgentAdmission(
            scenario.state_dir, scenario.policy, lambda: {}, legacy_jobs_provider=lambda: (),
        )
        restarted_agent._capacity_call = scenario.agent._capacity_call
        while_worker_holds = restarted_agent.submit(
            scenario.request, scenario.identity, scenario.executor,
        )
        assert while_worker_holds["job_id"] == job_id
        assert while_worker_holds["state"] == "stopping"
        assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"
    finally:
        try:
            os.close(worker_lock_fd)
        except OSError:
            pass

    assert scenario.agent.book.is_live(job_id) is False
    recovered_agent = AgentAdmission(scenario.state_dir, scenario.policy, lambda: {}, legacy_jobs_provider=lambda: ())
    recovered_agent._capacity_call = scenario.agent._capacity_call

    # Retry 3: the agent is gone and nothing holds the job lock, so the record is
    # the whole answer. It is a success carrying this job's current state.
    without_a_holder = recovered_agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert without_a_holder["state"] == "stopping"
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"

    # A cancel with the lock free still releases nothing: only a record whose start
    # request provably never happened may be released, and this one requested it.
    cancelled_without_a_holder = recovered_agent.cancel(
        job_id, "operator request", scenario.identity, scenario.executor,
    )
    assert cancelled_without_a_holder["state"] == "stopping"
    assert recovered_agent.book._record_path(job_id).exists()
    assert not recovered_agent.book._terminal_path(job_id).exists()
    assert job_id in {row["job_id"] for row in recovered_agent.book.admitted_job_records()}

    def no_systemd(_argv, _timeout):
        # The scope proof is an out-of-process systemd query; this fake answers
        # only the refusal the real query answers off-systemd, so the recovery
        # pass never starts a process or asks docker anything.
        return SimpleNamespace(returncode=1, stdout=b"")

    outcomes = JobRecovery(
        recovered_agent.book, scenario.state_dir, scenario.policy, command=no_systemd,
    ).recover_jobs()
    assert outcomes[0]["job_id"] == job_id
    assert outcomes[0]["status"] == "retained"
    assert outcomes[0]["reason"] == "worker start was not confirmed"
    assert recovered_agent.book._record_path(job_id).exists()
    assert not recovered_agent.book._terminal_path(job_id).exists()
    assert job_id in {row["job_id"] for row in recovered_agent.book.admitted_job_records()}

    # Retry 4: after a recovery pass retained the job, the answer is unchanged and
    # still starts no second worker.
    after_recovery = recovered_agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert after_recovery["state"] == "stopping"
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"


def test_a_confirmed_write_that_fails_after_the_rename_lets_the_worker_finish_and_takes_the_lock(tmp_path, monkeypatch):
    """FD-104 e: `state.json` reads confirmed although `start` raised; the worker then owns the job."""

    scenario = _faulted_start(tmp_path, monkeypatch, _CONFIRMED_AFTER_RENAME)
    job_id, job_dir = scenario.job_id, scenario.job_dir
    assert isinstance(scenario.raised, AdmissionError)
    assert scenario.raised.exit_code == ExitCode.RUNNER_FAILURE
    # FD-120's title: the reply the caller gets claims the request and the charge
    # are retained, although this job's confirmed start makes it runnable.
    assert "executor start failed; durable request and admission charge are retained" in (
        scenario.raised.reason
    )
    # `_atomic_json` renames first and fsyncs the directory after, so its own
    # `except OSError` wraps the failing fsync into this exit-70 refusal.
    assert "simulated directory fsync failure after the rename" in scenario.raised.reason

    # `start` raised, but the confirmed record landed before the failing fsync.
    durable = _durable_state(job_dir)
    assert durable["start_confirmed"] is True
    assert "start_error" not in durable
    assert durable["executor_pid"] == 4242
    assert durable["state"] == "running"
    # The evidence the design assumes: the parent kept its handle.
    assert scenario.handle.live
    _held_charge(scenario.agent, job_id)

    answer = scenario.agent.status(job_id, scenario.identity, scenario.executor)
    assert answer["start_confirmed"] is True
    assert "start_error" not in answer

    # Retry 1 for case e: the same request before a cancel answers the `running`
    # state document and starts no second worker.
    before_cancel = scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert before_cancel["job_id"] == job_id
    assert before_cancel["state"] == "running"
    assert before_cancel["start_confirmed"] is True
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"

    cancelled = scenario.agent.cancel(job_id, "operator request", scenario.identity, scenario.executor)
    assert cancelled["cancel_requested"] is True
    cancelled_state = _durable_state(job_dir)
    assert cancelled_state["state"] == "stopping"
    assert cancelled_state["start_confirmed"] is True
    _held_charge(scenario.agent, job_id)

    # Retry 2 for case e: after a cancel the same request answers `stopping`.
    after_cancel = scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert after_cancel["state"] == "stopping"
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"

    # Who holds the job lock: the agent's own handle and the descriptor this test
    # duplicated below are two descriptors of one open file description, as
    # `pass_fds` gives a real worker, so its `flock` takes the same lock.
    assert scenario.agent.book.resume_job(job_id, scenario.identity.group).handle is None

    worker_lock_fd = os.dup(scenario.handle.fileno())

    class _NoContainers:
        """The Docker CLI boundary: this fake scope started no container."""

        def job_containers(self, _job_id):
            return ()

        def inspect(self, _container_id):
            return None

        def remove_stopped(self, _container_id):
            raise AssertionError("no container was started for this job")

    class _NoRunGate:
        """The host-executable boundary: this host has no usable Run-Gate."""

        answered: list = []

        def run(self, argv, **_kwargs):
            self.answered.append(list(argv))
            raise OSError("no run-gate on this host")

    worker = HostJobWorker(
        scenario.state_dir, scenario.policy, job_id, worker_lock_fd,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        runner_factory=lambda _identity: _NoRunGate(),
        docker=_NoContainers(),
        # The procfs/cgroup proof: this fake reader reports this process as the
        # scope's only member, standing in for a worker in its own cgroup.
        scope_process_reader=lambda _unit: (os.getpid(),),
        run_gate_finder=lambda _name: None, waiter=_bounded_waiter(3)[0],
    )
    worker._settle_worker_interruption = _reraising_settle

    # Retry 5 for case e: a submit that arrives while the worker is finishing. The
    # wrapper delegates to the real publisher and submits first, so the answer is
    # read while the terminal record exists and `result.json` is not yet published.
    completing_answers: list = []
    result_was_published = []
    publisher = worker._publish_completed_result

    def publish_then_answer(*args, **kwargs):
        try:
            if not completing_answers:
                result_was_published.append((job_dir / "result.json").exists())
                completing_answers.append(
                    scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
                )
        finally:
            publisher(*args, **kwargs)

    worker._publish_completed_result = publish_then_answer
    try:
        # The start is confirmed, so the worker proceeds past the start gate: it
        # consumes the request, records the cancel request, and only this host's
        # missing Run-Gate stops the lane. The worker then finalizes as a real
        # completion, so the book takes the job and releases the charge; the
        # verdict is NOT_RUN, because an unusable Run-Gate is a permanent
        # prerequisite failure, not the cancellation the caller asked for.
        assert worker.run() == int(ExitCode.PREREQUISITE_MISSING)
    finally:
        try:
            os.close(worker_lock_fd)
        except OSError:
            pass
    terminal = scenario.agent.book.status(job_id, scenario.identity.group)
    assert terminal is not None and terminal["schema"] == "fleet-admission-terminal/1"
    assert terminal["state"] == "completed"
    assert terminal["verdict"] == "NOT_RUN"
    assert terminal["exit_code"] == int(ExitCode.PREREQUISITE_MISSING)
    assert not scenario.agent.book._record_path(job_id).exists()
    assert (job_dir / "result.json").is_file()
    result_bytes = (job_dir / "result.json").read_bytes()
    assert terminal["result_size"] == len(result_bytes)
    assert terminal["result_sha256"] == hashlib.sha256(result_bytes).hexdigest()
    final = _durable_state(job_dir)
    assert final["state"] == "failed"
    assert final["verdict"] == "NOT_RUN"

    # The submit that raced the completion was answered from the book's durable
    # terminal record, which exists before `result.json` is published: the answer
    # is `completed` while the worker is still finishing, and nothing starts.
    assert completing_answers, "the worker never reached the result publisher"
    assert completing_answers[0]["job_id"] == job_id
    assert completing_answers[0]["state"] == "completed"
    assert completing_answers[0]["verdict"] == "NOT_RUN"
    assert result_was_published == [False], "this case no longer answers before result.json is published"
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"

    # Retry 3 for case e, after completion: the durable terminal record answers,
    # and no second worker starts even though the agent's handle is still open.
    completed_reply = scenario.agent.submit(scenario.request, scenario.identity, scenario.executor)
    assert completed_reply["job_id"] == job_id
    assert completed_reply["state"] == "completed"
    assert completed_reply["verdict"] == "NOT_RUN"
    assert completed_reply["exit_code"] == int(ExitCode.PREREQUISITE_MISSING)
    assert scenario.executor.starts == 1, "a retried submit launched the scope a second time"
    # After completion the terminal record decides liveness: the charge is
    # released while this process still holds an open descriptor, so `is_live`
    # and the listed charges are already empty before `close()`. `close()` then
    # only releases this process's descriptor; the lock itself went with the
    # worker's completion, not with this handle.
    assert scenario.handle.live
    assert scenario.agent.book.is_live(job_id) is False
    assert scenario.agent.book.admitted_job_records() == ()
    scenario.handle.close()
    assert scenario.agent.book.is_live(job_id) is False
    recovered_agent = AgentAdmission(scenario.state_dir, scenario.policy, lambda: {}, legacy_jobs_provider=lambda: ())
    def no_systemd(_argv, _timeout):
        # The scope proof is an out-of-process systemd query; this fake answers
        # the refusal the real query answers off-systemd.
        return SimpleNamespace(returncode=1, stdout=b"")

    outcomes = JobRecovery(
        recovered_agent.book, scenario.state_dir, scenario.policy, command=no_systemd,
    ).recover_jobs()
    assert outcomes == ()
    assert recovered_agent.book.admitted_job_records() == ()
