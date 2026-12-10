"""Dead-worker recovery tests use only in-process command and Docker fakes."""

import hashlib
import json
import os
import stat
from types import SimpleNamespace
from pathlib import Path

import pytest
import fleetd.executor_worker as executor_worker_module

from fleetd.admission import AdmissionBook, AdmissionHandle
from fleetd.agent_admission import AgentAdmission
from fleetd.agent_server import AgentServer
from fleetd.agent_verbs import AgentVerbService
from fleetd.executor import RunnerIdentity
import fleetd.recovery as recovery_module
from fleetd.recovery import JobRecovery
from test_agent_executor import _ready_worker
from test_agent_protocol import _submit


@pytest.fixture(autouse=True)
def _fake_recovery_identity(monkeypatch):
    monkeypatch.setattr(
        recovery_module, "_resolve_system_user",
        lambda username: RunnerIdentity(username, os.getuid(), os.getgid(), (), str(Path.home())),
    )


def _event_root(worker, request, event_dir):
    repo = request["repo"]
    roots = dict(worker.policy.repo_roots)
    roots[repo] = event_dir.parents[1] / repo
    object.__setattr__(worker.policy, "repo_roots", roots)


def _write_events(path, events, *, suffix=""):
    lines = []
    for event in events:
        if isinstance(event, str):
            try:
                value = json.loads(event)
            except json.JSONDecodeError:
                lines.append(event)
                continue
        else:
            value = dict(event)
        if isinstance(value, dict) and value.get("event") == "lane-started":
            value.setdefault("image_id", None)
            value.setdefault("adopted", False)
        elif isinstance(value, dict) and value.get("event") == "lane-verdict":
            value.setdefault("lane_exit_code", None)
        lines.append(json.dumps(value) if not isinstance(event, str) or isinstance(value, dict) else event)
    path.write_text("\n".join(lines) + ("\n" if lines else "") + suffix, encoding="utf-8")
    path.chmod(0o600)
    return path


def _booked_job(tmp_path, *, state_updates=None, request_updates=None):
    request = dict(_submit())
    request.update(request_updates or {})
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path, request=request)
    policy = worker.policy
    worker.request.update(request)
    digest = AgentAdmission.request_model(request).digest()
    request_record = {"schema": "fleet-host-job-request/1", "group": "controller", "digest": digest,
                      "request": request}
    (job_dir / "request.json").write_text(json.dumps(request_record), encoding="utf-8")
    state = worker._state()
    state.update(state_updates or {})
    worker._save_state(**state)
    record = {"schema": "fleet-admission-job/1", "job_id": request["job_id"], "group": "controller",
              "digest": digest, "priority": "dev", "footprint": "small", "state": "admitted",
              "charged_bytes": 1, "current_warm_bytes": 0, "planned_cores": 1.0, "created_at": 1.0}
    book = AdmissionBook(worker.state_dir, clock=lambda: 1.0, waiter=lambda _s: None)
    book._record_path(request["job_id"]).write_text(json.dumps(record), encoding="utf-8")
    (job_dir / "job.log").touch()
    return worker, book, policy, request, job_dir, checkout


class _Docker:
    def __init__(self, values=None):
        self.values = values or {}
        self.calls = []

    def inspect(self, container_id):
        self.calls.append(container_id)
        return self.values.get(container_id)

    def __getattr__(self, name):
        if name != "inspect":
            raise AssertionError(f"recovery called forbidden Docker method {name}")
        raise AttributeError(name)


def _systemd(_argv, _timeout, *, active="inactive", group="", rc=0):
    return SimpleNamespace(returncode=rc, stdout=f"LoadState=loaded\nActiveState={active}\nControlGroup={group}\n".encode())


def test_recovery_releases_a_cancelled_job_without_consulting_guard_presence(tmp_path):
    """FD-109 M3: the charge release needs no guard presence, so an unknown one releases it."""

    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path,
        state_updates={
            "lane_may_be_live": False, "lane_pid": None, "lane_process_status": None,
            "cancel_requested": True, "guard": {"present": None, "reason": "not-collected"},
        },
    )
    worker._save_state(checkout={"path": str(checkout)})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert not book._record_path(request["job_id"]).exists()
    assert json.loads((job_dir / "result.json").read_text(encoding="utf-8"))["verdict"] == "ERROR"
    final_state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert final_state["state"] == "failed"
    assert final_state["reason"] == "recovered-dead-worker: scoped worker died after lane completion"


def test_recovery_finalizes_dead_worker_and_releases_admission(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    worker._save_state(checkout={"path": str(checkout)})
    pending_payload = b"older pending result stays preserved"
    (job_dir / "result-pending.json").write_bytes(pending_payload)
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert (job_dir / "result.json").is_file()
    result_bytes = (job_dir / "result.json").read_bytes()
    result_record = json.loads(result_bytes)
    terminal = json.loads(book._terminal_path(request["job_id"]).read_text())
    assert terminal["result_sha256"] == hashlib.sha256(result_bytes).hexdigest()
    assert terminal["result_size"] == len(result_bytes)
    assert result_record["verdict"] == "ERROR"
    assert result_record["binding"]["reasons"][0].startswith("recovered-dead-worker:")
    assert not book._record_path(request["job_id"]).exists()
    assert checkout.exists()
    assert (job_dir / "recovery_blocked_reason").exists() is False
    assert (job_dir / "result-superseded.json").read_bytes() == pending_payload
    final_state = json.loads((job_dir / "state.json").read_text())
    assert final_state["state"] == "failed" and final_state["retry_required"] is False
    assert final_state["ended_utc"] and final_state["recovery"]["checkout"] == {"path": str(checkout)}
    assert final_state["result_sha256"] == terminal["result_sha256"]


@pytest.mark.parametrize("interrupt_at", ["superseded", "result", "pending-terminal", "complete"])
def test_recovery_finalization_restarts_after_each_preterminal_interruption(tmp_path, monkeypatch, interrupt_at):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    original_payload = b"original foreign pending result\n"
    (job_dir / "result-pending.json").write_bytes(original_payload)
    (job_dir / "terminal-pending.json").write_text('{"old":"terminal"}', encoding="utf-8")

    if interrupt_at == "superseded":
        original = executor_worker_module.HostJobWorker._simple_result
        interrupted = [False]
        def fail_after_supersede(instance, *args):
            if not interrupted[0]:
                interrupted[0] = True
                raise OSError("interrupt after supersede")
            return original(instance, *args)
        monkeypatch.setattr(executor_worker_module.HostJobWorker, "_simple_result", fail_after_supersede)
    elif interrupt_at in {"result", "pending-terminal"}:
        original = executor_worker_module.HostJobWorker._persist_pending_terminal
        interrupted = [False]
        def interrupt_terminal(instance, terminal):
            if interrupt_at == "pending-terminal":
                original(instance, terminal)
            if not interrupted[0]:
                interrupted[0] = True
                raise OSError(f"interrupt after {interrupt_at}")
            return original(instance, terminal)
        monkeypatch.setattr(executor_worker_module.HostJobWorker, "_persist_pending_terminal", interrupt_terminal)
    else:
        original = AdmissionHandle.complete
        interrupted = [False]
        def interrupt_complete(instance, *, terminal_details=None):
            if not interrupted[0]:
                interrupted[0] = True
                raise OSError("interrupt before terminal durability")
            return original(instance, terminal_details=terminal_details)
        monkeypatch.setattr(AdmissionHandle, "complete", interrupt_complete)

    first = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert first[0]["status"] == "retained"
    assert book._record_path(request["job_id"]).exists()
    assert (job_dir / "result-superseded.json").read_bytes() == original_payload
    if interrupt_at == "superseded":
        assert not (job_dir / "result-pending.json").exists()
    else:
        pending_result = json.loads((job_dir / "result-pending.json").read_text())
        assert pending_result["job_id"] == request["job_id"]
        assert pending_result["binding"]["reasons"][0].startswith("recovered-dead-worker:")

    second = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert second[0]["status"] == "recovered"
    assert (job_dir / "result-superseded.json").read_bytes() == original_payload
    result_bytes = (job_dir / "result.json").read_bytes()
    terminal = json.loads(book._terminal_path(request["job_id"]).read_text())
    assert terminal["result_sha256"] == hashlib.sha256(result_bytes).hexdigest()
    assert terminal["result_size"] == len(result_bytes)
    assert not book._record_path(request["job_id"]).exists()
    assert checkout.exists()


def test_readable_pending_result_for_another_job_is_superseded(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    foreign_payload = json.dumps({
        "schema": "fleet-host-result/1", "job_id": "another-job",
        "binding": {"reasons": ["recovered-dead-worker: unrelated"]},
    }).encode()
    (job_dir / "result-pending.json").write_bytes(foreign_payload)
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert (job_dir / "result-superseded.json").read_bytes() == foreign_payload
    assert not book._record_path(request["job_id"]).exists() and checkout.exists()


@pytest.mark.parametrize(("updates", "reason"), [
    ({"start_confirmed": False}, "worker start was not confirmed"),
    ({"state": "collecting"}, "job state is not recoverable"),
    ({"lane_may_be_live": True, "lane_pid": None, "lane_process_status": None}, "ambiguous lane start"),
    ({"scope": "wrong.scope"}, "scope identity does not match job"),
])
def test_recovery_retains_unproven_jobs(tmp_path, updates, reason):
    worker, book, policy, request, job_dir, _checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None, **updates},
    )
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained"
    assert reason in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists()
    state = json.loads((job_dir / "state.json").read_text())
    assert state["recovery_blocked_reason"] == result[0]["reason"]
    assert not (job_dir / "result.json").exists()
    first_log = (job_dir / "job.log").read_bytes()
    result_again = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result_again[0]["reason"] == result[0]["reason"]
    assert (job_dir / "job.log").read_bytes() == first_log


def test_recovery_live_lock_is_skipped_without_writes(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    owner = book.resume_job(request["job_id"], "controller").handle
    before = (job_dir / "state.json").read_bytes()
    try:
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
        assert result[0]["status"] == "skipped"
        assert (job_dir / "state.json").read_bytes() == before
        assert book._record_path(request["job_id"]).exists()
    finally:
        owner.close()


@pytest.mark.parametrize(("active", "group", "rc", "reader", "reason"), [
    ("active", "", 0, lambda _p: "populated 0", "not stopped"),
    ("inactive", "", 1, lambda _p: "populated 0", "query failed"),
    ("inactive", "/x/fleetd-job-controller-run-1.scope", 0, lambda _p: "populated 1", "populated or unreadable"),
    ("inactive", "/wrong/unit.scope", 0, lambda _p: "populated 0", "path is invalid"),
    ("inactive", "relative/fleetd-job-controller-run-1.scope", 0, lambda _p: "populated 0", "path is invalid"),
    ("inactive", "/x/../fleetd-job-controller-run-1.scope", 0, lambda _p: "populated 0", "path is invalid"),
    ("inactive", "/x/fleetd-job-controller-run-1.scope", 0, lambda _p: (_ for _ in ()).throw(PermissionError()), "proof unavailable"),
])
def test_scope_proof_retains_unstopped_scope(tmp_path, active, group, rc, reader, reason):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    cmd = lambda _argv, _timeout: _systemd(_argv, _timeout, active=active, group=group, rc=rc)
    result = JobRecovery(book, worker.state_dir, policy, command=cmd, file_reader=reader, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained"
    assert reason in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists()
    assert checkout.exists()
    assert not (job_dir / "result.json").exists()


@pytest.mark.parametrize("stdout", [
    "LoadState=loaded\nActiveState=inactive\n",
    "LoadState=loaded\nActiveState=activating\nControlGroup=\n",
])
def test_scope_proof_requires_all_properties_and_stopped_state(tmp_path, stdout):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    result = JobRecovery(book, worker.state_dir, policy,
                        command=lambda *_args: SimpleNamespace(returncode=0, stdout=stdout), docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained"
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


def test_scope_proof_accepts_failed_state_and_absent_cgroup(tmp_path):
    worker, book, policy, request, _job_dir, _checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    cmd = lambda *_args: _systemd([], 1, active="failed", group=f"/x/fleetd-job-{request['job_id']}.scope")
    result = JobRecovery(book, worker.state_dir, policy, command=cmd,
                         file_reader=lambda _path: (_ for _ in ()).throw(FileNotFoundError()), docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "recovered"


def test_scope_proof_accepts_populated_zero_and_catches_command_shape_error(tmp_path):
    worker, book, policy, request, _job_dir, _checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    cmd = lambda *_args: _systemd([], 1, group=f"/x/fleetd-job-{request['job_id']}.scope")
    result = JobRecovery(book, worker.state_dir, policy, command=cmd,
                         file_reader=lambda _path: "unrelated x\npopulated 0\n", docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "recovered"
    other = tmp_path / "other"
    other.mkdir()
    worker, book, policy, request, _job_dir, checkout = _booked_job(other)
    result = JobRecovery(book, worker.state_dir, policy, command=lambda *_args: object(), docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained" and checkout.exists()


def test_default_systemctl_and_cgroup_readers_are_injectable(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(recovery_module.subprocess, "run", lambda *args, **kwargs:
                        calls.append((args, kwargs)) or SimpleNamespace(returncode=0, stdout=b"ok", stderr=b""))
    result = recovery_module._systemctl(["systemctl", "show"], 2.0)
    cgroup_file = tmp_path / "events"
    cgroup_file.write_text("populated 0\n", encoding="ascii")
    assert result.stdout == b"ok" and calls[0][1]["timeout"] == 2.0
    assert recovery_module._read_cgroup(cgroup_file) == "populated 0\n"


def test_each_job_exception_is_retained_and_next_job_continues():
    class Handle:
        live = True
        def fileno(self): return 15
        def close(self): self.live = False
    handles = [Handle(), Handle()]
    class Book:
        def admitted_job_records(self):
            return ({"job_id": "first", "group": "g"}, {"job_id": "second", "group": "g"})
        def resume_job(self, job_id, _group):
            return SimpleNamespace(handle=handles[0 if job_id == "first" else 1])
    recovery = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker())
    recovery._recover_one = lambda job_id, _record, _handle: (
        (_ for _ in ()).throw(RuntimeError("first failed")) if job_id == "first" else {"status": "recovered"}
    )
    recovery._blocked = lambda *_args: None
    first = recovery.recover_jobs()
    second = recovery.recover_jobs()
    assert first[0]["status"] == "retained" and "first failed" in first[0]["reason"]
    assert second == ({"status": "recovered"},)
    assert recovery._last_examined_job_id == "second"
    assert all(not handle.live for handle in handles)


def test_recovery_cursor_skips_live_jobs_orders_and_wraps():
    examined = []

    class Handle:
        live = True
        def fileno(self): return 19
        def close(self): self.live = False

    class Book:
        def admitted_job_records(self):
            return tuple({"job_id": job_id, "group": "g"} for job_id in ("third", "live", "first"))
        def resume_job(self, job_id, _group):
            return SimpleNamespace(handle=None if job_id == "live" else Handle())

    recovery = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker())
    def retain(job_id, _record, _handle):
        examined.append(job_id)
        return {"job_id": job_id, "status": "retained"}
    recovery._recover_one = retain
    first = recovery.recover_jobs()
    second = recovery.recover_jobs()
    third = recovery.recover_jobs()
    assert first == ({"job_id": "first", "status": "retained"},)
    assert second == (
        {"job_id": "live", "status": "skipped", "reason": "live owner or terminal record"},
        {"job_id": "third", "status": "retained"},
    )
    assert third == ({"job_id": "first", "status": "retained"},)
    assert examined == ["first", "third", "first"]


def test_recovery_bounds_skipped_records_and_reaches_later_job():
    job_ids = [f"job-{index:02d}" for index in range(40)] + ["job-40-target"]
    calls = []

    class Book:
        def admitted_job_records(self):
            return tuple({"job_id": job_id, "group": "g"} for job_id in job_ids)
        def resume_job(self, job_id, _group):
            calls.append(job_id)
            return SimpleNamespace(handle=None if job_id != "job-40-target" else Handle())

    class Handle:
        live = True
        def fileno(self): return 19
        def close(self): self.live = False

    recovery = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker())
    recovery._recover_one = lambda job_id, _record, _handle: {"job_id": job_id, "status": "recovered"}
    passes = []
    cumulative_calls = []
    for _ in range(3):
        passes.append(recovery.recover_jobs())
        cumulative_calls.append(len(calls))
    assert cumulative_calls == [16, 32, 41]
    assert [cumulative_calls[0], cumulative_calls[1] - cumulative_calls[0],
            cumulative_calls[2] - cumulative_calls[1]] == [16, 16, 9]
    assert passes[2][-1] == {"job_id": "job-40-target", "status": "recovered"}


def test_recovery_all_held_records_rotate_within_scan_limit():
    job_ids = [f"job-{index:02d}" for index in range(40)]
    calls = []

    class Book:
        def admitted_job_records(self):
            return tuple({"job_id": job_id, "group": "g"} for job_id in job_ids)
        def resume_job(self, job_id, _group):
            calls.append(job_id)
            return SimpleNamespace(handle=None)

    recovery = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker())
    first = recovery.recover_jobs()
    assert len(first) == 16
    assert calls == job_ids[:16]
    assert recovery._last_examined_job_id == "job-15"
    second = recovery.recover_jobs()
    assert len(second) == 16
    assert calls == job_ids[:32]
    assert recovery._last_examined_job_id == "job-31"
    third = recovery.recover_jobs()
    assert len(third) == 16
    assert calls == job_ids[:32] + job_ids[32:] + job_ids[:8]
    assert recovery._last_examined_job_id == "job-07"
    assert set(calls) == set(job_ids)
    assert len(calls) == 48


def test_recovery_finds_seventeenth_record_in_second_pass():
    job_ids = [f"job-{index:02d}" for index in range(16)] + ["target"]
    calls = []

    class Book:
        def admitted_job_records(self):
            return tuple({"job_id": job_id, "group": "g"} for job_id in job_ids)
        def resume_job(self, job_id, _group):
            calls.append(job_id)
            return SimpleNamespace(handle=Handle() if job_id == "target" else None)

    class Handle:
        live = True
        def fileno(self): return 20
        def close(self): self.live = False

    recovery = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker())
    recovery._recover_one = lambda job_id, _record, _handle: {"job_id": job_id, "status": "recovered"}
    first = recovery.recover_jobs()
    assert len(first) == 16
    assert len(calls) == 16
    assert recovery._last_examined_job_id == "job-15"
    second = recovery.recover_jobs()
    assert second == ({"job_id": "target", "status": "recovered"},)
    assert len(calls) == 17
    assert recovery._last_examined_job_id == "target"


def test_agent_service_keeps_recovery_cursor_instance_between_calls(monkeypatch):
    calls = []
    class Handle:
        live = True
        def fileno(self): return 12
        def close(self): self.live = False
    class Book:
        def admitted_job_records(self):
            return ({"job_id": "first", "group": "g"}, {"job_id": "second", "group": "g"})
        def resume_job(self, *_args): return SimpleNamespace(handle=Handle())
    monkeypatch.setattr(JobRecovery, "_recover_one", lambda _self, job_id, _record, _handle:
                        calls.append(job_id) or {"job_id": job_id, "status": "retained"})
    service = object.__new__(AgentVerbService)
    service.executor = object()
    service.admission = SimpleNamespace(book=Book(), state_dir=Path("/unused"))
    service.policy = SimpleNamespace(query_timeout_s=1)
    first = AgentVerbService.recover_jobs(service)
    recovery = service._job_recovery
    second = AgentVerbService.recover_jobs(service)
    assert first == ({"job_id": "first", "status": "retained"},)
    assert second == ({"job_id": "second", "status": "retained"},)
    assert calls == ["first", "second"] and service._job_recovery is recovery


@pytest.mark.parametrize(("clock_values", "expected_scope_calls"), [
    ([0.0, 3.0], 0),
    ([0.0, 0.0, 3.0], 1),
])
def test_proof_budget_refuses_before_next_external_query(tmp_path, clock_values, expected_scope_calls):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    object.__setattr__(policy, "query_timeout_s", 1)
    ident = "b" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="ephemeral", lane_may_be_live=True, lane_pid=9, lane_process_status=0,
                 event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    clock = iter(clock_values).__next__
    scope_calls = []
    def command(*args):
        scope_calls.append(args)
        return _systemd(*args)
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=command, docker=docker,
                         monotonic=clock).recover_jobs()
    assert result[0]["status"] == "retained" and result[0]["reason"] == "proof time budget exhausted"
    assert len(scope_calls) == expected_scope_calls and docker.calls == []
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


@pytest.mark.parametrize(("records", "resume_error", "expected"), [
    (({"job_id": "bad/id", "group": "g"},), None, "admission identity invalid"),
    (({"job_id": "valid", "group": None},), None, "admission identity invalid"),
    (({"job_id": "valid", "group": "g"},), RuntimeError("resume failed"), "resume failed"),
])
def test_discovery_and_resume_failures_return_small_retained_records(records, resume_error, expected):
    class Book:
        def admitted_job_records(self): return records
        def resume_job(self, *_args): raise resume_error
    outcomes = JobRecovery(Book(), Path("/unused"), SimpleNamespace(query_timeout_s=1), docker=_Docker()).recover_jobs()
    assert outcomes[0]["status"] == "retained" and expected in outcomes[0]["reason"]


def test_admission_listing_exception_is_reported_without_stopping(tmp_path):
    class BrokenBook:
        def admitted_job_records(self): raise OSError("admission directory unreadable")
    result = JobRecovery(BrokenBook(), tmp_path, SimpleNamespace(query_timeout_s=1), docker=_Docker()).recover_jobs()
    assert result == ({"job_id": None, "status": "retained", "reason": "admission listing failed: admission directory unreadable"},)


@pytest.mark.parametrize("event_case, reason", [
    ("missing", "path does not match"), ("missing-repo-root", "no configured root"),
    ("bad-line", "event proof failed"), ("wrong-api", "event proof failed"),
    ("wrong-job", "event proof failed"), ("no-verdict", "exactly one verdict"),
    ("two-verdicts", "exactly one verdict"), ("bad-id", "id set is invalid"),
    ("null-id", "no container id"), ("bad-observation", "observations are invalid"),
    ("observations-nonlist", "observations are invalid"),
    ("bad-observation-id", "observation does not match"), ("bad-observation-shape", "observations are invalid"),
    ("observation-mode-shape", "unknown container mode"),
    ("bad-observation-event", "observation does not match"), ("bad-nonstring-id", "event proof failed"),
    ("relative-path", "repository"), ("dotdot-path", "repository"),
    ("short-path", "repository"), ("missing-file", "event proof failed"),
    ("bad-event-object", "event proof failed"), ("wrong-verdict-lane", "different lane"),
    ("started-after-verdict", "exactly one verdict"), ("verdict-status-mismatch", "inconsistent verdict"),
    ("recorded-status-mismatch", "recorded lane status"), ("no-requested-lane-start", "requested lane has no lane-started"),
    ("observation-id-mismatch", "observation does not match"),
])
def test_event_proof_rejects_incomplete_or_invalid_evidence(tmp_path, event_case, reason):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    event_dir = tmp_path / "evidence" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    good = {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
            "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}
    started = {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": "a" * 64, "image_id": None, "adopted": False}
    lines = [json.dumps(started), json.dumps(good)]
    state_update = {"event_file": str(event_path), "lane_may_be_live": True, "lane_pid": 7, "lane_mode": "ephemeral",
                    "lane_process_status": 0}
    if event_case == "missing":
        state_update["event_file"] = str(event_dir / "elsewhere.jsonl")
    elif event_case == "short-path":
        state_update["event_file"] = "/x"
    elif event_case == "missing-file":
        pass
    elif event_case == "missing-repo-root":
        object.__setattr__(policy, "repo_roots", {})
    elif event_case == "relative-path":
        state_update["event_file"] = f"events/.fleetd-events/repo/{request['job_id']}.jsonl"
    elif event_case == "dotdot-path":
        state_update["event_file"] = f"{tmp_path}/x/../.fleetd-events/repo/{request['job_id']}.jsonl"
    elif event_case == "bad-line":
        lines[0] = "not-json"
    elif event_case == "bad-event-object":
        lines[0] = "[]"
    elif event_case == "wrong-api":
        lines[0] = json.dumps({**started, "api": "wrong"})
    elif event_case == "wrong-job":
        lines[0] = json.dumps({**started, "job_id": "other"})
    elif event_case == "no-verdict":
        lines = [json.dumps(started)]
    elif event_case == "two-verdicts":
        lines.append(json.dumps(good))
    elif event_case == "wrong-verdict-lane":
        lines[1] = json.dumps({**good, "lane": "another-lane"})
    elif event_case == "verdict-status-mismatch":
        lines[1] = json.dumps({**good, "exit_code": 1})
    elif event_case == "recorded-status-mismatch":
        state_update["lane_process_status"] = 1
    elif event_case == "no-requested-lane-start":
        lines[0] = json.dumps({**started, "lane": "nested"})
    elif event_case == "observation-id-mismatch":
        state_update["lane_event_observations"] = [{
            "event": {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
                      "lane": request["lane"], "container_id": "b" * 64},
            "binding": {"id": "b" * 64, "mode": "exec"},
        }]
    elif event_case == "started-after-verdict":
        lines.reverse()
    elif event_case == "bad-id":
        lines[0] = json.dumps({**started, "container_id": "ABC"})
    elif event_case == "null-id":
        lines[0] = json.dumps({**started, "container_id": None})
    elif event_case == "bad-observation":
        state_update["lane_event_observations"] = ["not an observation"]
    elif event_case == "observations-nonlist":
        state_update["lane_event_observations"] = {"bad": "shape"}
    elif event_case == "bad-observation-id":
        state_update["lane_event_observations"] = [{"event": {"api": "fleet-host-agent/1", "job_id": request["job_id"],
                                                                "event": "lane-started", "lane": request["lane"],
                                                                "container_id": 7},
                                                    "binding": {"id": None, "mode": "host"}}]
    elif event_case == "bad-observation-shape":
        state_update["lane_event_observations"] = [{"event": {}, "binding": None}]
    elif event_case == "bad-observation-event":
        state_update["lane_event_observations"] = [{
            "event": {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
                      "lane": request["lane"], "container_id": "a" * 64},
            "binding": {"id": "a" * 64, "mode": "exec"},
        }]
    elif event_case == "observation-mode-shape":
        state_update["lane_event_observations"] = [{
            "event": {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
                      "lane": request["lane"], "container_id": "a" * 64},
            "binding": {"id": "a" * 64, "mode": 7},
        }]
    elif event_case == "bad-nonstring-id":
        lines[0] = json.dumps({**started, "container_id": 7})
    if event_case not in {"missing", "missing-file", "short-path"}:
        _write_events(event_path, lines)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(state_update)
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained"
    assert reason in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()
    assert docker.calls == []


def test_strict_event_reader_retains_incomplete_last_line(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    container_id = "b" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": container_id, "image_id": None, "adopted": False},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": "nested", "container_id": container_id, "image_id": None, "adopted": False},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ]
    _write_events(event_path, events, suffix="{")
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=77, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path),
                 lane_event_observations=[{"event": {"api": "fleet-host-agent/1", "job_id": request["job_id"],
                                                      "event": "lane-started", "lane": "nested", "container_id": container_id},
                                           "binding": {"id": container_id, "mode": "exec"}}])
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({container_id: {"Id": container_id, "State": {"Running": True, "Restarting": False}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "incomplete" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and docker.calls == []


def test_container_proof_retains_unexpected_id_shape_from_event_reader(tmp_path, monkeypatch):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": "a" * 64},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="ephemeral", lane_may_be_live=True, lane_pid=8, lane_process_status=0,
                 event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    original_reader = executor_worker_module.HostJobWorker._read_events

    def unexpected_shape(instance, *, final=True):
        events = original_reader(instance, final=final)
        return [{**events[0], "container_id": 7}, *events[1:]]

    monkeypatch.setattr(executor_worker_module.HostJobWorker, "_read_events", unexpected_shape)
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "container id is invalid" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists() and docker.calls == []


def test_forged_host_mode_event_does_not_inspect_unannounced_running_container(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "9" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident, "image_id": None, "adopted": False},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="host", lane_may_be_live=True, lane_pid=22, lane_process_status=0,
                 event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({ident: {"Id": ident, "Name": "/unannounced", "State": {"Running": True}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "FD-069" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()
    assert docker.calls == []


@pytest.mark.parametrize("lane_mode", [None, "unknown"])
def test_missing_or_unknown_captured_lane_mode_is_retained(tmp_path, lane_mode):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "8" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=8, lane_process_status=0, event_file=str(event_path))
    if lane_mode is not None:
        state["lane_mode"] = lane_mode
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "FD-069" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists() and docker.calls == []


@pytest.mark.parametrize(("resolver", "reason"), [
    (lambda _name: (_ for _ in ()).throw(LookupError("missing runner")), "missing runner"),
    (lambda name: RunnerIdentity(name, 0, 0, (), "/root"), "resolves to root"),
])
def test_unknown_or_root_runner_identity_retains_job(tmp_path, resolver, reason):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "5" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="ephemeral", lane_may_be_live=True, lane_pid=5, lane_process_status=0,
                 event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker,
                         user_resolver=resolver).recover_jobs()
    assert result[0]["status"] == "retained" and reason in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists() and docker.calls == []


def test_missing_configured_runner_user_retains_job(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "4" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="ephemeral", lane_may_be_live=True, lane_pid=4, lane_process_status=0,
                 event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    object.__setattr__(policy, "runner_user", None)
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "runner user is unavailable" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists() and docker.calls == []


@pytest.mark.parametrize(("mode", "observation_mode", "event_id", "binding_id", "runner_name", "inspect_name", "expected", "reason", "inspected"), [
    ("exec", "exec", "7" * 64, "7" * 64, "persist", "/persist", "recovered", None, True),
    ("exec", "exec", "7" * 64, "6" * 64, "persist", "/persist", "retained", "observation does not match", False),
    ("exec", "exec", "7" * 64, "7" * 64, "persist", "/other", "retained", "running container", True),
    ("ephemeral", "exec", "7" * 64, "7" * 64, "persist", "/persist", "retained", "running container", True),
    ("exec", "ephemeral", "7" * 64, "7" * 64, "persist", "/persist", "retained", "running container", True),
    ("exec", "exec", "7" * 64, "7" * 64, "", "/persist", "retained", "running container", True),
])
def test_running_container_exception_requires_bound_persistent_runner(
    tmp_path, mode, observation_mode, event_id, binding_id, runner_name, inspect_name, expected, reason, inspected,
):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": event_id},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode=mode, runner_name=runner_name, lane_may_be_live=True, lane_pid=7,
                 lane_process_status=0, event_file=str(event_path),
                 lane_event_observations=[{
                     "event": {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
                               "lane": request["lane"], "container_id": binding_id},
                     "binding": {"id": binding_id, "mode": observation_mode},
                 }])
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({event_id: {"Id": event_id, "Name": inspect_name,
                                 "State": {"Running": True, "Restarting": False}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == expected
    assert docker.calls == ([event_id] if inspected else [])
    if expected == "recovered":
        assert result[0]["left_running_container_ids"] == [event_id]
        assert not book._record_path(request["job_id"]).exists()
    else:
        assert reason in result[0]["reason"]
        assert book._record_path(request["job_id"]).exists() and checkout.exists()


def test_exec_observation_for_another_lane_cannot_authorize_running_container(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "3" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    nested = {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
              "lane": "nested", "container_id": ident}
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": "2" * 64},
        nested,
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="exec", runner_name="persist", lane_may_be_live=True, lane_pid=3,
                 lane_process_status=0, event_file=str(event_path),
                 lane_event_observations=[{"event": nested, "binding": {"id": ident, "mode": "exec"}}])
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({ident: {"Id": ident, "Name": "/persist", "State": {"Running": True}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "running container" in result[0]["reason"]
    assert docker.calls == ["2" * 64, ident]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


def test_host_observation_is_rejected_with_fd069_reason(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [{"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": "a" * 64, "image_id": None, "adopted": False},
              {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
               "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=12, lane_process_status=0, event_file=str(event_path),
                 lane_mode="exec", lane_event_observations=[{"event": {"api": "fleet-host-agent/1", "job_id": request["job_id"],
                                                     "event": "lane-started", "lane": request["lane"], "container_id": "a" * 64},
                                           "binding": {"id": "a" * 64, "mode": "host"}}])
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "FD-069" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and docker.calls == []


def test_pending_and_superseded_collision_retains_charge(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    pending_bytes = b"pending"
    superseded_bytes = b"already preserved"
    (job_dir / "result-pending.json").write_bytes(pending_bytes)
    (job_dir / "result-superseded.json").write_bytes(superseded_bytes)
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained" and "superseded result already exists" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()
    assert (job_dir / "result-pending.json").read_bytes() == pending_bytes
    assert (job_dir / "result-superseded.json").read_bytes() == superseded_bytes


def test_recovery_tolerates_missing_pending_terminal_after_complete(tmp_path, monkeypatch):
    worker, book, policy, request, job_dir, _checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None},
    )
    original = worker._persist_pending_terminal
    def remove_after_write(instance, terminal):
        original(terminal)
        (instance.job_dir / "terminal-pending.json").unlink()
    monkeypatch.setattr("fleetd.recovery.HostJobWorker._persist_pending_terminal", remove_after_write)
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert not book._record_path(request["job_id"]).exists()
    assert (job_dir / "result.json").exists()


@pytest.mark.parametrize("inspection", [
    [],
    {"Id": "wrong", "State": {"Running": False}},
    {"Id": "a" * 64, "State": {}},
    {"Id": "a" * 64, "State": {"Running": True}},
    {"Id": "a" * 64, "State": {"Running": False, "Restarting": True}},
    {"Id": "a" * 64, "State": {"Running": 0}},
])
def test_container_inspection_must_prove_stopped(tmp_path, inspection):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "a" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [{"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": ident, "image_id": None, "adopted": False},
              {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
               "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=9, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({ident: inspection})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained"
    assert book._record_path(request["job_id"]).exists() and checkout.exists()
    assert docker.calls == [ident]


def test_admission_listing_skips_bad_and_terminal_records(tmp_path):
    worker, book, _policy_value, request, _job_dir, _checkout = _booked_job(tmp_path)
    (book.admitted_dir / "bad.json").write_text("not json", encoding="utf-8")
    terminal_path = book.completed_dir / "finished.json"
    terminal_path.write_text("ignored because admission is terminal", encoding="utf-8")
    listed = book.admitted_job_records()
    assert [item["job_id"] for item in listed] == [request["job_id"]]


def test_service_recovery_noop_and_catches_setup_failure():
    service = object.__new__(AgentVerbService)
    service.executor = None
    assert AgentVerbService.recover_jobs(service) == ()
    service.executor = object()
    service.admission = SimpleNamespace(
        container_inspector=None, book=SimpleNamespace(admitted_job_records=lambda: (_ for _ in ()).throw(OSError("broken"))),
        state_dir=Path("/unused"),
    )
    service.policy = SimpleNamespace()
    outcome = AgentVerbService.recover_jobs(service)
    assert outcome[0]["status"] == "retained" and "recovery unavailable" in outcome[0]["reason"]


def test_service_recovery_uses_docker_client_not_admission_identity_inspector(tmp_path, monkeypatch):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    ident = "f" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident, "image_id": "sha256:fake", "adopted": False},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_mode="ephemeral", runner_name="runner", lane_may_be_live=True, lane_pid=99,
                 lane_process_status=0, event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({ident: {"Id": ident, "Name": "/short-lived", "State": {"Running": False, "Restarting": False}}})
    monkeypatch.setattr(recovery_module, "DockerClient", lambda _timeout: docker)
    monkeypatch.setattr(recovery_module, "_scope_stopped", lambda *_args, **_kwargs: (True, ""))
    service = object.__new__(AgentVerbService)
    service.executor = object()
    service.policy = policy
    service.admission = SimpleNamespace(
        book=book, state_dir=worker.state_dir,
        container_inspector=lambda _ident: pytest.fail("admission identity inspector must not serve recovery"),
    )
    result = AgentVerbService.recover_jobs(service)
    assert result[0]["status"] == "recovered"
    assert docker.calls == [ident]
    assert not book._record_path(request["job_id"]).exists()


def test_admission_listing_skips_terminal_and_unreadable_rows_and_wraps_listing_error(tmp_path, monkeypatch):
    worker, book, _policy_value, request, _job_dir, _checkout = _booked_job(tmp_path)
    (book.admitted_dir / "broken.json").write_text("{", encoding="utf-8")
    terminal_record = book._record_path("done")
    terminal_record.write_text(json.dumps({"job_id": "done"}), encoding="utf-8")
    (book.completed_dir / "done.json").write_text("present", encoding="utf-8")
    assert [row["job_id"] for row in book.admitted_job_records()] == [request["job_id"]]
    real_iterdir = Path.iterdir
    def fail_admitted(path):
        if path == book.admitted_dir:
            raise OSError("listing denied")
        return real_iterdir(path)
    monkeypatch.setattr(Path, "iterdir", fail_admitted)
    with pytest.raises(Exception, match="cannot list admitted jobs"):
        book.admitted_job_records()


@pytest.mark.parametrize(("mode", "reason"), [
    ("missing", "event proof failed"), ("directory", "event proof failed"),
    ("symlink", "event proof failed"), ("oversize", "MAX_EVENT_FILE_BYTES"),
    ("unsafe-mode", "unsafe ownership or links"),
])
def test_event_file_open_type_and_size_are_proved(tmp_path, monkeypatch, mode, reason):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    if mode == "directory":
        event_path.mkdir()
    elif mode == "symlink":
        outside = tmp_path / "outside.jsonl"
        outside.write_text("{}\n", encoding="utf-8")
        event_path.symlink_to(outside)
    elif mode == "oversize":
        event_path.write_text("x" * 40, encoding="utf-8")
        event_path.chmod(0o600)
        monkeypatch.setattr(executor_worker_module, "MAX_EVENT_FILE_BYTES", 10)
    elif mode == "unsafe-mode":
        _write_events(event_path, [
            {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
             "lane": request["lane"], "container_id": "a" * 64},
            {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
             "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
        ])
        event_path.chmod(0o644)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=10, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and reason in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists() and docker.calls == []


def test_docker_inspection_exception_retains_exact_admission(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "c" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [{"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": ident, "image_id": None, "adopted": False},
              {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
               "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=10, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    class RaisingDocker(_Docker):
        def inspect(self, container_id):
            super().inspect(container_id)
            raise OSError("daemon unavailable")
    docker = RaisingDocker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained"
    assert docker.calls == [ident]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


def test_recovery_rejects_container_id_count_over_limit(tmp_path, monkeypatch):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "d" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [{"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": ident, "image_id": None, "adopted": False},
              {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
               "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=10, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(recovery_module, "MAX_DOCKER_JOB_CONTAINER_IDS", 0)
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "retained" and "exceeds limit" in result[0]["reason"]
    assert docker.calls == []
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


def test_request_mismatch_and_unreadable_state_retain_charge(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    request_path = job_dir / "request.json"
    request_record = json.loads(request_path.read_text())
    request_record["group"] = "different"
    request_path.write_text(json.dumps(request_record), encoding="utf-8")
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained"
    assert "durable request does not match" in result[0]["reason"]
    assert book._record_path(request["job_id"]).exists() and checkout.exists()
    request_record["group"] = "controller"
    request_path.write_text(json.dumps(request_record), encoding="utf-8")
    (job_dir / "state.json").write_text("not-json", encoding="utf-8")
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
    assert result[0]["status"] == "retained"
    assert book._record_path(request["job_id"]).exists() and checkout.exists()


@pytest.mark.parametrize("with_recovery", [True, False])
def test_server_reconcile_tick_calls_optional_recovery_and_survives_failure(with_recovery):
    calls = []
    class Service:
        def reconcile_leases(self): calls.append("leases")
        def recover_jobs(self):
            calls.append("recovery")
            raise RuntimeError("fake failure")
    service = Service() if with_recovery else SimpleNamespace(reconcile_leases=lambda: calls.append("leases"))
    listener = SimpleNamespace(close=lambda: None)
    server = AgentServer(listener, service, SimpleNamespace(lease_reconcile_interval_s=1),
                         monotonic=iter([0, 1, 2, 3]).__next__,
                         select_waiter=lambda *_args: ([], [], []) if calls.count("leases") == 0 else ([server._wake_read], [], []))
    try:
        server.serve_forever()
        assert calls == (["leases", "recovery"] if with_recovery else ["leases"])
    finally:
        server.close()


def test_recovery_container_proof_uses_only_exact_inspect_ids(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    container_id = "a" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_file = event_dir / f"{request['job_id']}.jsonl"
    events = [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": container_id, "image_id": None, "adopted": False},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ]
    _write_events(event_file, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=123, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_file))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({container_id: {"Id": container_id, "State": {"Running": False, "Restarting": False}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert docker.calls == [container_id]


def test_recovery_accepts_absent_exact_container_id(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    ident = "e" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / request["repo"]
    event_dir.mkdir(parents=True)
    _event_root(worker, request, event_dir)
    event_path = event_dir / f"{request['job_id']}.jsonl"
    events = [{"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
               "lane": request["lane"], "container_id": ident, "image_id": None, "adopted": False},
              {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
               "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}]
    _write_events(event_path, events)
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=10, lane_process_status=0, lane_mode="ephemeral", event_file=str(event_path))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker()
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "recovered" and docker.calls == [ident]


@pytest.mark.parametrize("retain", [True, False])
def test_retain_bearing_lane_started_event_survives_observation_proof_and_binding(tmp_path, retain):
    worker, book, policy, request, job_dir, checkout = _booked_job(tmp_path)
    ident = "a" * 64
    event_path = worker.repo_root.parent / ".fleetd-events" / request["repo"] / f"{request['job_id']}.jsonl"
    event_path.parent.mkdir(parents=True)
    worker.event_rel = f".fleetd-events/{request['repo']}/{request['job_id']}.jsonl"
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    _write_events(event_path, [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": ident, "retain": retain},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0},
    ])
    worker._save_state(
        lane_mode="ephemeral", runner_name=None, lane_may_be_live=True, lane_pid=8,
        lane_process_status=0, event_file=str(event_path),
    )
    answer = {
        "Id": ident,
        "Mounts": [{"Type": "bind", "Source": str(worker.repo_root / worker.checkout_rel),
                    "Destination": "/workspace"}],
        "Config": {"Labels": {
            "run-gate.repo": request["repo"], "run-gate.project": request["project"],
            "run-gate.lane": request["lane"], "run-gate.commit": request["sha"],
            "run-gate.name-schema": "fleet", "run-gate.started": "1",
            "run-gate.job": request["job_id"],
        }},
        "State": {"Running": False, "Restarting": False},
    }
    docker = _Docker({ident: answer})
    worker.docker = docker
    try:
        worker._follow_lane_events(final=False)
        assert worker.lane_error is None
        saved = worker._state()
        assert saved["lane_event_observations"][0]["event"]["retain"] is retain
        events = worker._read_events(final=True)
        bindings = worker._bind_container_events(events, expected_sha=request["sha"])
        assert len(bindings) == 1 and bindings[0]["status"] == "verified" and bindings[0]["id"] == ident
        recovery_docker = _Docker({ident: answer})
        removed = []
        if retain:
            def remove_stopped(target):
                removed.append(target)
                del recovery_docker.values[target]
            recovery_docker.remove_stopped = remove_stopped
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=recovery_docker).recover_jobs()
        assert result[0]["status"] == "recovered"
        assert recovery_docker.calls == ([ident, ident] if retain else [ident])
        assert removed == ([ident] if retain else [])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


# --- FD-067 slice 4: dead-worker recovery removes retained containers ---------

_AdmissionError = executor_worker_module.AdmissionError
_ExitCode = executor_worker_module.ExitCode


class _RetainedDocker:
    """Fake Docker that records every call and refuses any query other than inspect."""

    def __init__(self, values=None, *, admission_exists=lambda: True, rm_error=None, keep=()):
        self.values = dict(values or {})
        self.log = []
        self.admission_exists = admission_exists
        self.rm_error = rm_error
        self.keep = set(keep)

    def inspect(self, container_id):
        self.log.append(("inspect", container_id))
        return self.values.get(container_id)

    def remove_stopped(self, container_id):
        self.log.append(("rm", container_id, self.admission_exists()))
        if self.rm_error is not None:
            raise self.rm_error
        if container_id not in self.keep:
            del self.values[container_id]

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"recovery called forbidden Docker method {name}")


def _close_worker_fds(worker):
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def _retained_job(tmp_path, *, state_updates=None, request_updates=None):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, request_updates=request_updates,
    )
    event_path = worker.repo_root.parent / ".fleetd-events" / request["repo"] / f"{request['job_id']}.jsonl"
    event_path.parent.mkdir(parents=True)
    worker.event_rel = f".fleetd-events/{request['repo']}/{request['job_id']}.jsonl"
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    updates = {
        "lane_mode": "ephemeral", "runner_name": None, "lane_may_be_live": True, "lane_pid": 8,
        "lane_process_status": 0, "event_file": str(event_path),
    }
    updates.update(state_updates or {})
    worker._save_state(**updates)
    return worker, book, policy, request, job_dir, checkout, event_path


def _starts(request, *specs):
    events = []
    for lane, ident, retain in specs:
        event = {
            "api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
            "lane": lane, "container_id": ident, "image_id": None, "adopted": False,
        }
        if retain is not None:
            event["retain"] = retain
        events.append(event)
    return events


def _verdict(request, *, lane=None, verdict="PASS", exit_code=0):
    return {
        "api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
        "lane": request["lane"] if lane is None else lane, "verdict": verdict,
        "exit_code": exit_code, "lane_exit_code": 0,
    }


def _retained_answer(worker, request, ident, *, lane=None, mounts=None, labels=None, state=None):
    if mounts is None:
        mounts = [{"Type": "bind", "Source": str(worker.repo_root / worker.checkout_rel),
                   "Destination": "/workspace"}]
    if labels is None:
        labels = {
            "run-gate.repo": request["repo"], "run-gate.project": request["project"],
            "run-gate.lane": request["lane"] if lane is None else lane,
            "run-gate.commit": request["sha"], "run-gate.name-schema": "fleet",
            "run-gate.started": "1", "run-gate.job": request["job_id"],
        }
    if state is None:
        state = {"Running": False, "Restarting": False}
    return {"Id": ident, "Mounts": mounts, "Config": {"Labels": labels}, "State": state}


def test_retained_container_is_removed_by_its_event_file_id(tmp_path):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, True)), _verdict(request)])
        docker = _RetainedDocker(
            {ident: _retained_answer(worker, request, ident)},
            admission_exists=lambda: book._record_path(request["job_id"]).exists(),
        )
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert result[0]["status"] == "recovered"
        assert docker.log == [("inspect", ident), ("rm", ident, True), ("inspect", ident)]
        assert ident not in docker.values
        assert not book._record_path(request["job_id"]).exists()
        assert json.loads((job_dir / "result.json").read_text())["verdict"] == "ERROR"
        state = json.loads((job_dir / "state.json").read_text())
        assert state["recovery"]["removed_container_ids"] == [ident]
        assert result[0]["removed_container_ids"] == [ident]
        assert f"recovery removed retained container {ident}" in (job_dir / "job.log").read_text()
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("case", [
    "wrong-id", "mount-elsewhere", "mount-type", "no-mounts", "missing-label", "wrong-lane",
    "wrong-commit", "wrong-job", "wrong-repo", "wrong-project", "running", "restarting",
    "running-non-bool", "exec-mode", "two-lanes", "second-fails",
])
def test_retained_container_proof_refusal_keeps_the_charge(tmp_path, case):
    ident, second = "a" * 64, "b" * 64
    state_updates = {"lane_mode": "exec"} if case == "exec-mode" else None
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(
        tmp_path, state_updates=state_updates,
    )
    try:
        lane = request["lane"]
        values = {ident: _retained_answer(worker, request, ident)}
        expected, hinted, toml = "does not mount this job's checkout", ident, None
        events = [*_starts(request, (lane, ident, True)), _verdict(request)]
        if case == "wrong-id":
            values[ident]["Id"] = "9" * 64
            expected = "container inspection shape is invalid"
        elif case == "mount-elsewhere":
            values[ident]["Mounts"][0]["Source"] = "/elsewhere/checkout"
        elif case == "mount-type":
            values[ident]["Mounts"][0]["Type"] = "volume"
        elif case == "no-mounts":
            values[ident]["Mounts"] = []
        elif case == "missing-label":
            del values[ident]["Config"]["Labels"]["run-gate.started"]
            expected = "has incomplete run-gate labels"
        elif case == "wrong-lane":
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.lane"] = "member"
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "wrong-commit":
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.commit"] = "1" * 40
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "wrong-job":
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.job"] = "another-job"
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "wrong-repo":
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.repo"] = "another-repo"
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "wrong-project":
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.project"] = "another-project"
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "running":
            values[ident]["State"] = {"Running": True, "Restarting": False}
            expected = "running container is not the recorded persistent runner"
        elif case == "restarting":
            values[ident]["State"] = {"Running": False, "Restarting": True}
            expected = "container is running or restarting"
        elif case == "running-non-bool":
            values[ident]["State"] = {"Running": "False", "Restarting": False}
            expected = "container is running or restarting"
        elif case == "exec-mode":
            expected = "belongs to a exec-mode lane and is not removable"
        elif case == "two-lanes":
            events = [
                *_starts(request, ("other", ident, True), (lane, ident, True)), _verdict(request),
            ]
            toml = (
                "[lanes.other]\nenvironment = 'tester'\n\n[lanes.r0-r1]\nenvironment = 'tester'\n\n"
                "[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n"
            )
            labels = dict(values[ident]["Config"]["Labels"])
            labels["run-gate.lane"] = "other"
            values[ident]["Config"]["Labels"] = labels
            expected = "run-gate labels do not bind"
        elif case == "second-fails":
            values[second] = _retained_answer(worker, request, second)
            values[second]["Mounts"][0]["Source"] = "/elsewhere/checkout"
            events = [*_starts(request, (lane, ident, True), (lane, second, True)), _verdict(request)]
            expected, hinted = f"retained container {second} not removed", second
        if toml is not None:
            (checkout / "run-gate.toml").write_text(toml, encoding="utf-8")
        _write_events(event_path, events)
        docker = _RetainedDocker(values)
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        reason = result[0]["reason"]
        assert result[0]["status"] == "retained"
        assert expected in reason
        assert f"docker rm {hinted}" in reason
        assert "do not stop or remove it" in reason
        assert all(entry[0] == "inspect" for entry in docker.log)
        assert reason.endswith("a later serve tick then completes the job as ERROR")
        state = json.loads((job_dir / "state.json").read_text())
        assert state["recovery_blocked_reason"] == reason
        assert book._record_path(request["job_id"]).exists()
        assert not (job_dir / "result.json").exists()
        assert not book._terminal_path(request["job_id"]).exists()
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("failure", ["rm-error", "rm-os-error", "still-present"])
def test_retained_removal_failure_keeps_the_charge(tmp_path, failure):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, True)), _verdict(request)])
        values = {ident: _retained_answer(worker, request, ident)}
        if failure == "rm-error":
            docker = _RetainedDocker(
                values, rm_error=_AdmissionError(_ExitCode.QUEUED_WITHDRAWN, "Docker could not remove stopped container"),
            )
            expected_log = [("inspect", ident), ("rm", ident, True)]
        elif failure == "rm-os-error":
            docker = _RetainedDocker(values, rm_error=OSError("fake removal failure"))
            expected_log = [("inspect", ident), ("rm", ident, True)]
        else:
            docker = _RetainedDocker(values, keep={ident})
            expected_log = [("inspect", ident), ("rm", ident, True), ("inspect", ident)]
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        reason = result[0]["reason"]
        assert result[0]["status"] == "retained"
        assert f"retained container {ident} not removed" in reason
        assert f"docker rm {ident}" in reason
        assert docker.log == expected_log
        assert ident in docker.values
        state = json.loads((job_dir / "state.json").read_text())
        assert state["recovery_blocked_reason"] == reason
        assert book._record_path(request["job_id"]).exists()
        assert not (job_dir / "result.json").exists()
        assert not book._terminal_path(request["job_id"]).exists()
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("clock_values", [
    [0.0, 0.0, 0.0, 3.0],
    [0.0, 0.0, 0.0, 0.0, 3.0],
])
def test_retained_removal_stops_at_the_proof_budget(tmp_path, clock_values):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    object.__setattr__(policy, "query_timeout_s", 1)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, True)), _verdict(request)])
        docker = _RetainedDocker({ident: _retained_answer(worker, request, ident)})
        result = JobRecovery(
            book, worker.state_dir, policy, command=_systemd, docker=docker,
            monotonic=iter(clock_values).__next__,
        ).recover_jobs()
        reason = result[0]["reason"]
        assert result[0]["status"] == "retained"
        assert "proof time budget exhausted" in reason
        assert f"docker rm {ident}" in reason
        assert len(docker.log) == (1 if len(clock_values) == 4 else 2)
        assert book._record_path(request["job_id"]).exists()
    finally:
        _close_worker_fds(worker)


def test_absent_retained_container_recovers_as_absence_not_proof(tmp_path):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, True)), _verdict(request)])
        docker = _RetainedDocker()
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert result[0]["status"] == "recovered"
        assert docker.log == [("inspect", ident)]
        assert "removed_container_ids" not in result[0]
        state = json.loads((job_dir / "state.json").read_text())
        assert "removed_container_ids" not in state["recovery"]
        assert json.loads((job_dir / "result.json").read_text())["verdict"] == "ERROR"
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("retain", [False, None])
def test_non_retained_lane_started_event_recovers_as_before(tmp_path, retain):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, retain)), _verdict(request)])
        docker = _RetainedDocker({ident: _retained_answer(worker, request, ident)})
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert result[0]["status"] == "recovered"
        assert docker.log == [("inspect", ident)]
        state = json.loads((job_dir / "state.json").read_text())
        assert set(state["recovery"]) == {"left_running_container_ids", "checkout"}
        assert set(result[0]) == {"job_id", "status", "left_running_container_ids"}
    finally:
        _close_worker_fds(worker)


_MEMBER_TOML = (
    "[lanes.member]\nenvironment = 'tester'\n\n[environments.tester]\n"
    "mode = 'ephemeral'\nimage = 'tester:local'\n"
)


def test_retained_member_lane_container_is_verified_and_removed(tmp_path):
    member, absent = "c" * 64, "d" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        (checkout / "run-gate.toml").write_text(_MEMBER_TOML, encoding="utf-8")
        _write_events(event_path, [
            *_starts(request, ("member", member, True)),
            *_starts(request, (request["lane"], absent, None)),
            _verdict(request),
        ])
        docker = _RetainedDocker({member: _retained_answer(worker, request, member, lane="member")})
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert result[0]["status"] == "recovered"
        assert docker.log == [
            ("inspect", member), ("inspect", absent), ("rm", member, True), ("inspect", member),
        ]
        state = json.loads((job_dir / "state.json").read_text())
        assert state["recovery"]["removed_container_ids"] == [member]
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize(("case", "expected"), [
    ("no-config", "Run-Gate lane 'member' is not declared"),
    ("removed-checkout", None),
    ("exec", "belongs to a exec-mode lane and is not removable"),
    ("host", "belongs to a host-mode lane and is not removable"),
])
def test_retained_member_lane_refusal_keeps_the_charge(tmp_path, case, expected):
    member, absent = "c" * 64, "d" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        if case == "exec":
            (checkout / "run-gate.toml").write_text(
                "[lanes.member]\nenvironment = 'tester'\n\n[environments.tester]\n"
                "mode = 'exec'\ncontainer_name = 'persistent-runner'\n",
                encoding="utf-8",
            )
        elif case == "host":
            (checkout / "run-gate.toml").write_text(
                "[lanes.member]\nenvironment = 'tester'\n\n[environments.tester]\nmode = 'host'\n",
                encoding="utf-8",
            )
        elif case == "removed-checkout":
            pass
        _write_events(event_path, [
            *_starts(request, ("member", member, True)),
            *_starts(request, (request["lane"], absent, None)),
            _verdict(request),
        ])
        if case == "removed-checkout":
            checkout.rmdir()
        docker = _RetainedDocker({member: _retained_answer(worker, request, member, lane="member")})
        result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        reason = result[0]["reason"]
        assert result[0]["status"] == "retained"
        assert f"retained container {member} not removed" in reason
        if expected is not None:
            assert expected in reason
        assert f"docker rm {member}" in reason
        assert all(entry[0] == "inspect" for entry in docker.log)
        assert member in docker.values
        assert book._record_path(request["job_id"]).exists()
        assert not (job_dir / "result.json").exists()
        assert not book._terminal_path(request["job_id"]).exists()
    finally:
        _close_worker_fds(worker)


def test_operator_clears_a_refused_retained_container_between_ticks(tmp_path):
    ident = "a" * 64
    worker, book, policy, request, job_dir, checkout, event_path = _retained_job(tmp_path)
    try:
        _write_events(event_path, [*_starts(request, (request["lane"], ident, True)), _verdict(request)])
        values = {ident: _retained_answer(worker, request, ident)}
        values[ident]["Mounts"][0]["Source"] = "/elsewhere/checkout"
        docker = _RetainedDocker(values)
        first = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert first[0]["status"] == "retained"
        assert f"docker rm {ident}" in first[0]["reason"]
        del docker.values[ident]
        second = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
        assert second[0]["status"] == "recovered"
        assert docker.log == [("inspect", ident), ("inspect", ident)]
        assert json.loads((job_dir / "result.json").read_text())["verdict"] == "ERROR"
        assert "removed_container_ids" not in second[0]
    finally:
        _close_worker_fds(worker)
