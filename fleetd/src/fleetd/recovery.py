"""Read-only proof and finalization for jobs whose scoped worker disappeared."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .admission import AdmissionBook, AdmissionError, ExitCode
from .executor_worker import (
    DockerClient, HostJobWorker, MAX_DOCKER_JOB_CONTAINER_IDS,
    RunnerIdentity, _close, _open_absolute_directory, _read_regular, _resolve_system_user,
)
from .executor_worker import _RUN_GATE_VERDICT_CODES
from .hostside import open_beneath

_ID = re.compile(r"[0-9a-f]{64}\Z")
_JOB = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
SCAN_LIMIT = 16


def _systemctl(argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)


def _read_cgroup(path: Path) -> str:
    return path.read_text(encoding="ascii")


def _clearing_hint(container_id: str) -> str:
    return (
        f"; to clear: check `docker inspect {container_id}`; if its `run-gate.job` label is not this "
        "job's id or it does not mount this job's checkout, do not stop or remove it and treat the event "
        f"line as suspect; only otherwise stop it if running (`docker stop {container_id}`), remove it "
        f"(`docker rm {container_id}`); a later serve tick then completes the job as ERROR"
    )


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
                 docker: DockerClient | None = None,
                 user_resolver: Callable[[str], RunnerIdentity] | None = None,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self.book, self.state_dir, self.policy = book, Path(state_dir), policy
        self.command, self.file_reader = command, file_reader
        self.docker = docker or DockerClient(policy.query_timeout_s)
        self.user_resolver = user_resolver or _resolve_system_user
        self.monotonic = monotonic
        self._last_examined_job_id: str | None = None
        self._pass_lock = threading.Lock()
        self._query_started: float | None = None

    def recover_jobs(self) -> tuple[Mapping[str, object], ...]:
        with self._pass_lock:
            outcomes: list[Mapping[str, object]] = []
            try:
                records = self.book.admitted_job_records()
            except Exception as exc:
                return ({"job_id": None, "status": "retained", "reason": f"admission listing failed: {exc}"},)
            records = tuple(sorted(records, key=lambda row: str(row.get("job_id", ""))))
            cursor = self._last_examined_job_id
            if cursor is not None:
                records = tuple(row for row in records if str(row.get("job_id", "")) > cursor) + tuple(
                    row for row in records if str(row.get("job_id", "")) <= cursor
                )
            tried = 0
            for record in records:
                if tried >= SCAN_LIMIT:
                    break
                tried += 1
                job_id, group = record.get("job_id"), record.get("group")
                if not isinstance(job_id, str) or not _JOB.fullmatch(job_id):
                    self._last_examined_job_id = str(job_id) if job_id is not None else cursor
                    return ({"job_id": job_id, "status": "retained", "reason": "admission identity invalid"},)
                if not isinstance(group, str):
                    self._last_examined_job_id = job_id
                    return ({"job_id": job_id, "status": "retained", "reason": "admission identity invalid"},)
                try:
                    resumed = self.book.resume_job(job_id, group)
                    handle = resumed.handle
                except Exception as exc:
                    self._last_examined_job_id = job_id
                    return ({"job_id": job_id, "status": "retained",
                             "reason": f"recovery proof or finalization failed: {str(exc)[:300]}"},)
                if handle is None:
                    outcomes.append({"job_id": job_id, "status": "skipped", "reason": "live owner or terminal record"})
                    continue
                self._last_examined_job_id = job_id
                self._query_started = self.monotonic()
                try:
                    outcome = self._recover_one(job_id, record, handle)
                except Exception as exc:
                    reason = f"recovery proof or finalization failed: {str(exc)[:300]}"
                    try:
                        self._blocked(job_id, handle.fileno(), reason)
                    except Exception:
                        pass
                    outcome = {"job_id": job_id, "status": "retained", "reason": reason}
                finally:
                    self._query_started = None
                    if handle.live:
                        handle.close()
                outcomes.append(outcome)
                return tuple(outcomes)
            if tried == SCAN_LIMIT:
                self._last_examined_job_id = str(records[tried - 1].get("job_id", ""))
            return tuple(outcomes)

    def _query_budget_exhausted(self) -> bool:
        return (
            self._query_started is not None
            and self.monotonic() - self._query_started >= 3 * self.policy.query_timeout_s
        )

    def _worker(self, job_id: str, handle: object) -> HostJobWorker:
        return HostJobWorker(
            self.state_dir, self.policy, job_id, handle.fileno(), docker=self.docker,
            user_resolver=self.user_resolver,
        )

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
        if False:  # MUTATION: the unconfirmed-start reason is removed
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
            if self._query_budget_exhausted():
                reason = "proof time budget exhausted"
            else:
                stopped, scope_reason = _scope_stopped(
                    job_id, state.get("scope"), timeout=self.policy.query_timeout_s,
                    command=self.command, file_reader=self.file_reader,
                )
                if not stopped:
                    reason = scope_reason
        retained: dict[str, tuple[list[str], Mapping[str, object]]] = {}
        if reason is None:
            containers, running = self._container_proof(worker, state, retained)
            if containers is None:
                reason = running
        if reason is not None:
            self._blocked(job_id, handle.fileno(), reason)
            return {"job_id": job_id, "status": "retained", "reason": reason}
        leftovers = sorted(running)
        pending = worker.job_dir / "result-pending.json"
        superseded = worker.job_dir / "result-superseded.json"
        if os.path.lexists(pending):
            if self._is_own_recovery_pending(pending, job_id):
                pass
            elif os.path.lexists(superseded):
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "superseded result already exists")
            else:
                os.replace(pending, superseded)
        detail = "recovered-dead-worker: scoped worker died after lane completion"
        removed: list[str] = []
        refusal = self._remove_retained(worker, job_id, handle, retained, removed)
        if refusal is not None:
            return refusal
        terminal = worker._simple_result("ERROR", int(ExitCode.IDENTITY_OR_TRANSPORT), detail)
        worker._persist_pending_terminal(terminal)
        handle.complete(terminal_details=terminal)
        os.replace(worker.job_dir / "result-pending.json", worker.job_dir / "result.json")
        _fsync_dir(worker.job_dir)
        try:
            (worker.job_dir / "terminal-pending.json").unlink()
        except FileNotFoundError:
            pass
        recovery_record: dict[str, object] = {
            "left_running_container_ids": leftovers, "checkout": state.get("checkout"),
        }
        outcome: dict[str, object] = {
            "job_id": job_id, "status": "recovered", "left_running_container_ids": leftovers,
        }
        if removed:
            recovery_record["removed_container_ids"] = list(removed)
            outcome["removed_container_ids"] = list(removed)
        worker._save_state(
            state="failed", verdict="ERROR", exit_code=int(ExitCode.IDENTITY_OR_TRANSPORT),
            result_sha256=terminal["result_sha256"], result_size=terminal["result_size"],
            lane=terminal["lane"], api=terminal["api"], collected_at=terminal["collected_at"],
            reason=detail, ended_utc=worker.clock(), retry_required=False,
            recovery=recovery_record,
        )
        return outcome

    def _remove_retained(
        self, worker: HostJobWorker, job_id: str, handle: object,
        retained: Mapping[str, tuple[list[str], Mapping[str, object]]], removed: list[str],
    ) -> Mapping[str, object] | None:
        """Verify every retained container, then remove each by its exact id."""

        if not retained:
            return None
        target = min(retained)
        worker.checkout_rel = f".fleetd-worktrees/{worker.job_id}"
        originals = (worker.repo_root_fd, worker.checkout_fd)
        root_fd = checkout_fd = -1
        detail: str | None = None
        try:
            for ident in sorted(retained):
                lanes = retained[ident][0]
                for lane in lanes:
                    target = ident
                    if lane != worker.request.get("lane") and root_fd < 0:
                        root_fd = _open_absolute_directory(worker.repo_root)
                        checkout_fd = open_beneath(root_fd, worker.checkout_rel, directory=True)
                        worker.repo_root_fd, worker.checkout_fd = root_fd, checkout_fd
                    mode, _name = worker._container_mode(lane)
                    if mode != "ephemeral":
                        raise AdmissionError(
                            ExitCode.IDENTITY_OR_TRANSPORT,
                            f"retained container {ident} belongs to a {mode}-mode lane and is not removable",
                        )
                    worker._verify_container_observation(
                        retained[ident][1], container_id=ident, event_lane=lane, mode="ephemeral",
                        persistent_name=None, expected_sha=worker.request.get("sha"),
                        require_stopped=True,
                    )
        except AdmissionError as exc:
            detail = exc.reason
        except Exception as exc:
            detail = str(exc)
        finally:
            _close(root_fd, checkout_fd)
            worker.repo_root_fd, worker.checkout_fd = originals
        if detail is not None:
            reason = f"retained container {target} not removed: {detail}{_clearing_hint(target)}"
            self._blocked(job_id, handle.fileno(), reason)
            return {"job_id": job_id, "status": "retained", "reason": reason}
        for ident in sorted(retained):
            target = ident
            detail = None
            try:
                if self._query_budget_exhausted():
                    raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "proof time budget exhausted")
                self.docker.remove_stopped(ident)
                if self._query_budget_exhausted():
                    raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "proof time budget exhausted")
                remaining = self.docker.inspect(ident)
                if remaining is not None:
                    raise AdmissionError(
                        ExitCode.IDENTITY_OR_TRANSPORT, "container is still present after removal",
                    )
            except AdmissionError as exc:
                detail = exc.reason
            except Exception as exc:
                detail = str(exc)
            if detail is not None:
                reason = f"retained container {target} not removed: {detail}{_clearing_hint(target)}"
                self._blocked(job_id, handle.fileno(), reason)
                return {"job_id": job_id, "status": "retained", "reason": reason}
            removed.append(ident)
            worker._log(f"recovery removed retained container {ident}")
        return None

    @staticmethod
    def _is_own_recovery_pending(path: Path, job_id: str) -> bool:
        try:
            value = json.loads(_read_regular(path).decode("utf-8"))
        except (AdmissionError, UnicodeDecodeError, json.JSONDecodeError):
            return False
        if not isinstance(value, Mapping) or value.get("job_id") != job_id:
            return False
        binding = value.get("binding")
        reasons = binding.get("reasons") if isinstance(binding, Mapping) else None
        return isinstance(reasons, list) and any(
            isinstance(reason, str) and reason.startswith("recovered-dead-worker:") for reason in reasons
        )

    def _container_proof(
        self, worker: HostJobWorker, state: Mapping[str, object],
        retained: dict[str, tuple[list[str], Mapping[str, object]]],
    ) -> tuple[set[str] | None, object]:
        may_live, pid, status = state.get("lane_may_be_live"), state.get("lane_pid"), state.get("lane_process_status")
        if may_live is not True and pid is None and status is None:
            return set(), set()
        lane_mode = state.get("lane_mode")
        if lane_mode not in {"exec", "ephemeral"}:
            return None, "FD-069: recovery requires captured exec or ephemeral lane mode"
        repo = worker.request.get("repo")
        if not isinstance(repo, str) or repo not in self.policy.repo_roots:
            return None, "durable request repo has no configured root"
        worker.repo_root = self.policy.repo_roots[repo]
        worker.event_rel = f".fleetd-events/{repo}/{worker.job_id}.jsonl"
        expected_path = worker.repo_root.parent / worker.event_rel
        if state.get("event_file") != str(expected_path):
            return None, "lane event path does not match the configured repository"
        try:
            runner_user = self.policy.runner_user
            if not isinstance(runner_user, str) or not runner_user:
                return None, "configured runner user is unavailable"
            worker.runner_identity = worker.user_resolver(runner_user)
            if worker.runner_identity.uid == 0:
                return None, "configured runner user resolves to root"
            events = worker._read_events(final=True)
        except Exception as exc:
            return None, f"Run-Gate event proof failed: {str(exc)[:200]}"
        verdicts = [event for event in events if event.get("event") == "lane-verdict"]
        if len(verdicts) != 1 or not events or events[-1] is not verdicts[0]:
            return None, "lane event file must contain exactly one verdict"
        lane = worker.request.get("lane")
        verdict = verdicts[0]
        if verdict.get("lane") != lane:
            return None, "lane-verdict event names a different lane"
        verdict_name, verdict_code = verdict.get("verdict"), verdict.get("exit_code")
        if not isinstance(verdict_name, str) or type(verdict_code) is not int \
                or _RUN_GATE_VERDICT_CODES.get(verdict_name) != verdict_code:
            return None, "lane-verdict event has inconsistent verdict and exit code"
        if type(status) is int and verdict_code != status:
            return None, "lane-verdict process status differs from recorded lane status"
        lane_started = [event for event in events if event.get("event") == "lane-started"]
        if not any(event.get("lane") == lane for event in lane_started):
            return None, "requested lane has no lane-started event"
        ids: set[str] = set()
        observations = state.get("lane_event_observations", [])
        if not isinstance(observations, list):
            return None, "lane observations are invalid"
        observations_by_id: dict[str, tuple[str, str]] = {}
        for observation in observations:
            if not isinstance(observation, Mapping):
                return None, "lane observations are invalid"
            event, binding = observation.get("event"), observation.get("binding")
            if not isinstance(event, Mapping) or not isinstance(binding, Mapping):
                return None, "lane observations are invalid"
            ident, mode = binding.get("id"), binding.get("mode")
            event_id = event.get("container_id")
            if (
                event.get("api") != "fleet-host-agent/1" or event.get("job_id") != worker.job_id
                or event.get("event") != "lane-started" or not isinstance(event.get("lane"), str)
                or not isinstance(ident, str)
                or not _ID.fullmatch(ident) or ident != event_id
                or not any(item.get("event") == "lane-started" and item.get("lane") == event.get("lane")
                           and item.get("container_id") == ident for item in lane_started)
            ):
                return None, "lane event observation does not match a durable lane-started event"
            if mode == "host":
                return None, "FD-069: host-mode observations cannot prove container completion"
            if mode not in {"exec", "ephemeral"}:
                return None, "lane event observation has an unknown container mode"
            ids.add(ident)
            observations_by_id[ident] = (str(mode), str(event.get("lane")))
        for event in lane_started:
            ident = event.get("container_id")
            if ident is None:
                return None, "lane-started event has no container id"
            elif isinstance(ident, str):
                ids.add(ident)
            else:
                return None, "lane container id is invalid"
        if len(ids) > MAX_DOCKER_JOB_CONTAINER_IDS or any(not _ID.fullmatch(ident) for ident in ids):
            return None, "lane container id set is invalid or exceeds limit"
        retained_lanes: dict[str, set[str]] = {}
        for event in lane_started:
            if event.get("retain") is True:
                ident = event.get("container_id")
                retained_lanes.setdefault(str(ident), set()).add(str(event.get("lane")))
        running: set[str] = set()
        for ident in sorted(ids):
            if self._query_budget_exhausted():
                return None, "proof time budget exhausted"
            inspection = self.docker.inspect(ident)
            if inspection is None:
                continue
            hint = _clearing_hint(ident) if ident in retained_lanes else ""
            if (
                not isinstance(inspection, Mapping) or inspection.get("Id") != ident
                or not isinstance(inspection.get("State"), Mapping)
            ):
                return None, "container inspection shape is invalid" + hint
            container_state = inspection["State"]
            if container_state.get("Restarting") is True:
                return None, "container is running or restarting" + hint
            if container_state.get("Running") is True:
                runner_name = state.get("runner_name")
                observation = observations_by_id.get(ident)
                container_name = inspection.get("Name")
                in_exec_runner = (
                    lane_mode == "exec" and observation == ("exec", str(lane))
                    and isinstance(runner_name, str) and runner_name
                    and isinstance(container_name, str) and container_name.removeprefix("/") == runner_name
                )
                if not in_exec_runner:
                    return None, "running container is not the recorded persistent runner" + hint
                running.add(ident)
            elif container_state.get("Running") is not False:
                return None, "container is running or restarting" + hint
            if hint:
                retained[ident] = (sorted(retained_lanes[ident]), inspection)
        return running, running


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
