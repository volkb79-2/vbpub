"""Read-only proof and finalization for jobs whose scoped worker disappeared."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .admission import AdmissionBook, AdmissionError, ExitCode
from .executor_worker import (
    DockerClient, HostJobWorker, MAX_DOCKER_JOB_CONTAINER_IDS, MAX_EVENT_FILE_BYTES,
    _open_absolute_directory,
)

_ID = re.compile(r"[0-9a-f]{64}\Z")
_JOB = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def _systemctl(argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)


def _read_cgroup(path: Path) -> str:
    return path.read_text(encoding="ascii")


def _scope_stopped(
    job_id: str, scope: object, *, timeout: float, command: Callable[..., object],
    file_reader: Callable[[Path], str],
) -> tuple[bool, str]:
    unit = f"fleetd-job-{job_id}.scope"
    if scope != unit:
        return False, "scope identity does not match job"
    try:
        result = command(
            ["systemctl", "show", "--no-pager", "--property=LoadState", "--property=ActiveState",
             "--property=ControlGroup", unit], timeout,
        )
        rc = getattr(result, "returncode")
        stdout = getattr(result, "stdout")
        if rc != 0:
            return False, "systemd scope query failed"
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8")
        fields = dict(line.split("=", 1) for line in stdout.splitlines() if "=" in line)
        if not {"LoadState", "ActiveState", "ControlGroup"} <= fields.keys():
            return False, "systemd scope properties incomplete"
        if fields["ActiveState"] not in {"inactive", "failed"}:
            return False, "systemd scope is not stopped"
        cgroup = fields["ControlGroup"]
        if not cgroup:
            return True, ""
        parts = Path(cgroup).parts
        if not cgroup.startswith("/") or ".." in parts or parts[-1] != unit:
            return False, "systemd control group path is invalid"
        events = Path("/sys/fs/cgroup") / cgroup.lstrip("/") / "cgroup.events"
        try:
            content = file_reader(events)
        except FileNotFoundError:
            return True, ""
        values = dict(line.split(None, 1) for line in content.splitlines() if len(line.split()) == 2)
        if values.get("populated") == "0":
            return True, ""
        return False, "systemd control group is populated or unreadable"
    except Exception:
        return False, "systemd scope proof unavailable"


class JobRecovery:
    def __init__(self, book: AdmissionBook, state_dir: Path, policy: object, *,
                 command: Callable[..., object] = _systemctl,
                 file_reader: Callable[[Path], str] = _read_cgroup,
                 docker: DockerClient | None = None) -> None:
        self.book, self.state_dir, self.policy = book, Path(state_dir), policy
        self.command, self.file_reader = command, file_reader
        self.docker = docker or DockerClient(policy.query_timeout_s)

    def recover_jobs(self) -> tuple[Mapping[str, object], ...]:
        outcomes: list[Mapping[str, object]] = []
        try:
            records = self.book.admitted_job_records()
        except Exception as exc:
            return ({"job_id": None, "status": "retained", "reason": f"admission listing failed: {exc}"},)
        for record in records:
            job_id = record.get("job_id")
            group = record.get("group")
            if not isinstance(job_id, str) or not _JOB.fullmatch(job_id) or not isinstance(group, str):
                outcomes.append({"job_id": job_id, "status": "retained", "reason": "admission identity invalid"})
                continue
            handle = None
            try:
                resumed = self.book.resume_job(job_id, group)
                handle = resumed.handle
                if handle is None:
                    outcomes.append({"job_id": job_id, "status": "skipped", "reason": "live owner or terminal record"})
                    continue
                outcome = self._recover_one(job_id, record, handle)
                outcomes.append(outcome)
            except Exception as exc:
                reason = f"recovery proof or finalization failed: {str(exc)[:300]}"
                if handle is not None:
                    try:
                        self._blocked(job_id, handle.fileno(), reason)
                    except Exception:
                        pass
                outcomes.append({"job_id": job_id, "status": "retained", "reason": reason})
            finally:
                if handle is not None and handle.live:
                    handle.close()
        return tuple(outcomes)

    def _worker(self, job_id: str, handle: object) -> HostJobWorker:
        return HostJobWorker(self.state_dir, self.policy, job_id, handle.fileno(), docker=self.docker)

    def _blocked(self, job_id: str, lock_fd: int, reason: str) -> None:
        worker = self._worker(job_id, type("Handle", (), {"fileno": lambda _self: lock_fd})())
        state = worker._state()
        if state.get("recovery_blocked_reason") != reason:
            worker._save_state(recovery_blocked_reason=reason)
            worker._log(f"recovery retained: {reason}")

    def _recover_one(self, job_id: str, record: Mapping[str, object], handle: object) -> Mapping[str, object]:
        worker = self._worker(job_id, handle)
        state = worker._state()
        allowed = {"starting", "running", "lane-starting", "stopping"}
        reason = None
        if state.get("start_confirmed") is not True:
            reason = "worker start was not confirmed"
        elif state.get("state") not in allowed:
            reason = "job state is not recoverable"
        elif state.get("lane_may_be_live") is True and type(state.get("lane_pid")) is not int and state.get("lane_process_status") is None:
            reason = "ambiguous lane start is deferred to slice 2"
        else:
            worker._read_request()
            if worker.request_digest != record.get("digest") or worker.group != record.get("group"):
                reason = "durable request does not match admission record"
        if reason is None:
            stopped, scope_reason = _scope_stopped(
                job_id, state.get("scope"), timeout=self.policy.query_timeout_s,
                command=self.command, file_reader=self.file_reader,
            )
            if not stopped:
                reason = scope_reason
        if reason is None:
            containers, running = self._container_proof(worker, state)
            if containers is None:
                reason = running
        if reason is not None:
            self._blocked(job_id, handle.fileno(), reason)
            return {"job_id": job_id, "status": "retained", "reason": reason}
        leftovers = sorted(running)
        pending = worker.job_dir / "result-pending.json"
        superseded = worker.job_dir / "result-superseded.json"
        if pending.exists():
            if superseded.exists():
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "superseded result already exists")
            os.replace(pending, superseded)
        detail = "recovered-dead-worker: scoped worker died after lane completion"
        terminal = worker._simple_result("ERROR", int(ExitCode.IDENTITY_OR_TRANSPORT), detail)
        worker._persist_pending_terminal(terminal)
        handle.complete(terminal_details=terminal)
        os.replace(worker.job_dir / "result-pending.json", worker.job_dir / "result.json")
        _fsync_dir(worker.job_dir)
        try:
            (worker.job_dir / "terminal-pending.json").unlink()
        except FileNotFoundError:
            pass
        worker._save_state(
            state="failed", verdict="ERROR", exit_code=int(ExitCode.IDENTITY_OR_TRANSPORT),
            result_sha256=terminal["result_sha256"], result_size=terminal["result_size"],
            lane=terminal["lane"], api=terminal["api"], collected_at=terminal["collected_at"],
            reason=detail, ended_utc=worker.clock(), retry_required=False,
            recovery={"left_running_container_ids": leftovers, "checkout": state.get("checkout")},
        )
        return {"job_id": job_id, "status": "recovered", "left_running_container_ids": leftovers}

    def _container_proof(self, worker: HostJobWorker, state: Mapping[str, object]) -> tuple[set[str] | None, object]:
        may_live, pid, status = state.get("lane_may_be_live"), state.get("lane_pid"), state.get("lane_process_status")
        if may_live is not True and pid is None and status is None:
            return set(), set()
        path = state.get("event_file")
        parts = Path(path).parts if isinstance(path, str) else ()
        if len(parts) < 4 or parts[-3] != ".fleetd-events" or parts[-1] != f"{worker.job_id}.jsonl" or not Path(path).is_absolute() or ".." in parts:
            return None, "lane event path identity is invalid"
        parent = Path(path).parent
        try:
            parent_fd = _open_absolute_directory(parent)
            try:
                fd = os.open(Path(path).name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent_fd)
                try:
                    import stat
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        return None, "lane event file is not regular"
                    chunks: list[bytes] = []
                    size = 0
                    while True:
                        chunk = os.read(fd, min(65536, MAX_EVENT_FILE_BYTES + 1 - size))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > MAX_EVENT_FILE_BYTES:
                            return None, "lane event file exceeds size limit"
                    raw = b"".join(chunks)
                finally:
                    os.close(fd)
            finally:
                os.close(parent_fd)
        except (OSError, AdmissionError, ValueError):
            return None, "lane event file is unavailable"
        if len(raw) > MAX_EVENT_FILE_BYTES:
            return None, "lane event file exceeds size limit"
        lines = raw.splitlines()
        events = []
        for index, line in enumerate(lines):
            try:
                value = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                if index == len(lines) - 1:
                    continue
                return None, "lane event file has an invalid line"
            if not isinstance(value, dict) or value.get("api") != "fleet-host-agent/1" or value.get("job_id") != worker.job_id:
                return None, "lane event identity is invalid"
            events.append(value)
        verdicts = [event for event in events if event.get("event") == "lane-verdict"]
        if len(verdicts) != 1:
            return None, "lane event file must contain exactly one verdict"
        lane = worker.request.get("lane")
        ids: set[str] = set()
        observations = state.get("lane_event_observations", [])
        if not isinstance(observations, list):
            return None, "lane observations are invalid"
        modes: dict[str, str] = {}
        host_lanes: set[str] = set()
        for observation in observations:
            if not isinstance(observation, Mapping):
                return None, "lane observations are invalid"
            event, binding = observation.get("event"), observation.get("binding")
            if not isinstance(event, Mapping) or not isinstance(binding, Mapping):
                return None, "lane observations are invalid"
            ident, mode = binding.get("id"), binding.get("mode")
            observed_event_id = event.get("container_id")
            for value in (ident, observed_event_id):
                if value is not None:
                    if not isinstance(value, str):
                        return None, "lane container id is invalid"
                    ids.add(value)
                    if isinstance(mode, str):
                        modes[value] = mode
            if mode == "host" and isinstance(event.get("lane"), str):
                host_lanes.add(str(event["lane"]))
        for event in events:
            if event.get("event") != "lane-started":
                continue
            ident = event.get("container_id")
            if ident is None:
                if not (event.get("lane") == lane and state.get("lane_mode") == "host") and event.get("lane") not in host_lanes:
                    return None, "null lane container id lacks host-mode proof"
            elif isinstance(ident, str):
                ids.add(ident)
            else:
                return None, "lane container id is invalid"
        if len(ids) > MAX_DOCKER_JOB_CONTAINER_IDS or any(not _ID.fullmatch(ident) for ident in ids):
            return None, "lane container id set is invalid or exceeds limit"
        running: set[str] = set()
        for ident in sorted(ids):
            inspection = self.docker.inspect(ident)
            if inspection is None:
                continue
            if not isinstance(inspection, Mapping) or inspection.get("Id") != ident or not isinstance(inspection.get("State"), Mapping):
                return None, "container inspection shape is invalid"
            container_state = inspection["State"]
            if container_state.get("Restarting") is True:
                return None, "container is running or restarting"
            if container_state.get("Running") is True and modes.get(ident) == "exec":
                running.add(ident)
            elif container_state.get("Running") is not False:
                return None, "container is running or restarting"
        return running, running


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
