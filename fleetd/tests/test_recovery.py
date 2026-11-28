"""Dead-worker recovery tests use only in-process command and Docker fakes."""

import hashlib
import json
import subprocess

import pytest

from fleetd.admission import AdmissionBook
from fleetd.agent_admission import AgentAdmission
from fleetd.recovery import JobRecovery
from test_agent_executor import _policy, _ready_worker
from test_agent_protocol import _submit


def _booked_job(tmp_path, *, state_updates=None, request_updates=None):
    policy, _checkout = _policy(tmp_path)
    request = dict(_submit())
    request.update(request_updates or {})
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path, request=request)
    worker.request.update(request)
    digest = AgentAdmission.request_model(request).digest()
    request_record = {"schema": "fleet-host-job-request/1", "group": "controller", "digest": digest,
                      "request": request}
    (job_dir / "request.json").write_text(json.dumps(request_record), encoding="utf-8")
    state = worker._state()
    state.update(state_updates or {})
    worker._save_state(**state)
    record = {"schema": "fleet-admission-job/1", "job_id": request["job_id"], "group": "controller",
              "digest": digest, "priority": "normal", "footprint": "small", "state": "admitted",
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
    return subprocess.CompletedProcess([], rc, f"LoadState=loaded\nActiveState={active}\nControlGroup={group}\n".encode(), b"")


def test_recovery_finalizes_dead_worker_and_releases_admission(tmp_path):
    worker, book, policy, request, job_dir, checkout = _booked_job(
        tmp_path, state_updates={"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None,
                                "checkout": {"path": str(checkout) if False else "kept"}},
    )
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=_Docker()).recover_jobs()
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


def test_recovery_container_proof_uses_only_exact_inspect_ids(tmp_path):
    worker, book, policy, request, job_dir, _checkout = _booked_job(tmp_path)
    container_id = "a" * 64
    event_dir = tmp_path / "events" / ".fleetd-events" / "repo"
    event_dir.mkdir(parents=True)
    event_file = event_dir / f"{request['job_id']}.jsonl"
    events = [
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-started",
         "lane": request["lane"], "container_id": container_id},
        {"api": "fleet-host-agent/1", "job_id": request["job_id"], "event": "lane-verdict",
         "lane": request["lane"], "verdict": "PASS", "exit_code": 0},
    ]
    event_file.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    state = json.loads((job_dir / "state.json").read_text())
    state.update(lane_may_be_live=True, lane_pid=123, lane_process_status=0, event_file=str(event_file))
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    docker = _Docker({container_id: {"Id": container_id, "State": {"Running": False, "Restarting": False}}})
    result = JobRecovery(book, worker.state_dir, policy, command=_systemd, docker=docker).recover_jobs()
    assert result[0]["status"] == "recovered"
    assert docker.calls == [container_id]
