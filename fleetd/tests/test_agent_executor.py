import dataclasses
import hashlib
import contextlib
import errno
import fcntl
import io
import json
import os
import shutil
import subprocess
import threading
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import fleetd.admission as admission_module
import fleetd.executor_worker as executor_worker_module
import fleetd.executor as executor_module

from fleetd.admission import AdmissionError, AdmissionResult, ExitCode, Fact
from fleetd.agent_providers import DockerInspectionError
from fleetd.agent_admission import AgentAdmission
from fleetd.agent_protocol import validate_request
from fleetd.agent_policy import load_agent_policy
from fleetd.contracts import ContractError
from fleetd.recovery import JobRecovery
from fleetd.executor import (
    HostJobExecutor,
    RunnerIdentity,
    ScopeState,
    SystemdScopeLauncher,
    _atomic_json,
    _job_state_lock,
    _read_pid_cgroup,
    _start_reaper,
    validate_job_request,
)
from fleetd.executor_worker import (
    CommandResult,
    DockerClient,
    HostJobWorker,
    SubprocessRunnerCommands,
    _extract_seed,
    _measure_checkout_tree,
    _remove_checkout_beneath,
    _version_from_output,
    _version_key,
    _write_stdin_file,
    main as worker_main,
)
from test_admission import _capacity
from test_agent_protocol import SHA, _policy as _protocol_policy, _submit


def test_measure_checkout_tree_ceilings_links_symlinks_stop_and_depth(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "large").write_bytes(b"outside" * 100)
    (root / "one").write_bytes(b"x" * 4096)
    os.link(root / "one", root / "two")
    (root / "outside-link").symlink_to(outside, target_is_directory=True)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        stop = threading.Event()
        reason, allocated, entries = _measure_checkout_tree(
            root_fd, max_bytes=10**9, max_entries=4, stop_event=stop,
        )
        assert reason is None
        assert entries == 3
        assert _measure_checkout_tree(
            root_fd, max_bytes=allocated, max_entries=entries, stop_event=stop,
        )[0] is None
        assert allocated == os.stat(root).st_blocks * 512 + os.stat(root / "one").st_blocks * 512 + os.stat(
            root / "outside-link", follow_symlinks=False,
        ).st_blocks * 512
        reason, _allocated, _entries = _measure_checkout_tree(
            root_fd, max_bytes=10**9, max_entries=2, stop_event=stop,
        )
        assert reason == "entries"
        reason, _allocated, _entries = _measure_checkout_tree(
            root_fd, max_bytes=allocated - 1, max_entries=4, stop_event=stop,
        )
        assert reason == "bytes"
        stop.set()
        assert _measure_checkout_tree(root_fd, max_bytes=10**9, max_entries=10, stop_event=stop)[0] == "stopped"
        stop.clear()
        (root / "nested").mkdir()
        monkeypatch.setattr(executor_worker_module, "MAX_TREE_DEPTH", 0)
        assert _measure_checkout_tree(root_fd, max_bytes=10**9, max_entries=10, stop_event=stop)[0] == "depth"
    finally:
        os.close(root_fd)


def test_measure_checkout_tree_counts_root_blocks_before_empty_listing(tmp_path, monkeypatch):
    root = tmp_path / "empty-tree"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_fstat = os.fstat
    monkeypatch.setattr(
        executor_worker_module.os, "fstat",
        lambda fd: __import__("types").SimpleNamespace(st_dev=real_fstat(fd).st_dev, st_blocks=8)
        if fd == root_fd else real_fstat(fd),
    )
    try:
        assert _measure_checkout_tree(
            root_fd, max_bytes=4095, max_entries=0, stop_event=threading.Event(),
        ) == ("bytes", 4096, 0)
    finally:
        os.close(root_fd)


def test_measure_checkout_tree_closes_open_directory_after_walk_error(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    (root / "nested").mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    opened = []
    real_open = os.open

    def tracking_open(*args, **kwargs):
        fd = real_open(*args, **kwargs)
        opened.append(fd)
        return fd

    real_scandir = os.scandir

    def fail_child_listing(fd):
        if fd != root_fd:
            raise PermissionError("denied")
        return real_scandir(fd)

    monkeypatch.setattr(executor_worker_module.os, "open", tracking_open)
    monkeypatch.setattr(executor_worker_module.os, "scandir", fail_child_listing)
    try:
        with pytest.raises(PermissionError, match="denied"):
            _measure_checkout_tree(root_fd, max_bytes=100000, max_entries=10, stop_event=threading.Event())
        assert len(opened) == 1
        assert all(_fd_is_closed(fd) for fd in opened)
    finally:
        os.close(root_fd)


@pytest.mark.parametrize("failure", [FileNotFoundError("changed"), NotADirectoryError("changed"), OSError(errno.ELOOP, "loop")])
def test_measure_checkout_tree_skips_entries_changed_before_stat(tmp_path, monkeypatch, failure):
    root = tmp_path / "tree"
    root.mkdir()
    (root / "changed").touch()
    (root / "keep").write_bytes(b"written payload")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_stat = os.stat

    def changed_stat(path, *args, **kwargs):
        if path == "changed":
            raise failure
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "stat", changed_stat)
    try:
        reason, allocated, entries = _measure_checkout_tree(
            root_fd, max_bytes=10**9, max_entries=10, stop_event=threading.Event(),
        )
        assert reason is None
        assert entries == 1
        assert allocated == (os.fstat(root_fd).st_blocks + real_stat(root / "keep").st_blocks) * 512
    finally:
        os.close(root_fd)


@pytest.mark.parametrize("failure", [FileNotFoundError("changed"), NotADirectoryError("changed"), OSError(errno.ELOOP, "loop")])
def test_measure_checkout_tree_skips_directory_changed_before_open(tmp_path, monkeypatch, failure):
    root = tmp_path / "tree"
    root.mkdir()
    nested = root / "nested"
    nested.mkdir()
    (nested / "child").touch()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_open = os.open

    def changed_open(path, flags, *args, **kwargs):
        if path == "nested" and kwargs.get("dir_fd") == root_fd:
            raise failure
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "open", changed_open)
    try:
        reason, _allocated, entries = _measure_checkout_tree(
            root_fd, max_bytes=10**9, max_entries=10, stop_event=threading.Event(),
        )
        assert reason is None
        assert entries == 1
    finally:
        os.close(root_fd)


def test_measure_checkout_tree_propagates_non_transient_stat_and_open_errors(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    (root / "leaf").touch()
    (root / "nested").mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_stat = os.stat

    def denied_stat(path, *args, **kwargs):
        if path == "leaf":
            raise PermissionError("stat denied")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "stat", denied_stat)
    try:
        with pytest.raises(PermissionError, match="stat denied"):
            _measure_checkout_tree(root_fd, max_bytes=10**9, max_entries=10, stop_event=threading.Event())
    finally:
        monkeypatch.setattr(executor_worker_module.os, "stat", real_stat)

    real_open = os.open

    def denied_open(path, flags, *args, **kwargs):
        if path == "nested" and kwargs.get("dir_fd") == root_fd:
            raise PermissionError("open denied")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "open", denied_open)
    try:
        with pytest.raises(PermissionError, match="open denied"):
            _measure_checkout_tree(root_fd, max_bytes=10**9, max_entries=10, stop_event=threading.Event())
    finally:
        os.close(root_fd)


def test_measure_checkout_tree_counts_but_does_not_descend_to_other_device(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    nested = root / "nested"
    nested.mkdir()
    (nested / "child").touch()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_stat = os.stat

    class OtherDevice:
        def __init__(self, info):
            self.info = info

        def __getattr__(self, name):
            if name == "st_dev":
                return self.info.st_dev + 1
            return getattr(self.info, name)

    def other_device_stat(path, *args, **kwargs):
        info = real_stat(path, *args, **kwargs)
        return OtherDevice(info) if path == "nested" else info

    monkeypatch.setattr(executor_worker_module.os, "stat", other_device_stat)
    try:
        reason, allocated, entries = _measure_checkout_tree(
            root_fd, max_bytes=10**9, max_entries=10, stop_event=threading.Event(),
        )
        assert reason is None
        assert entries == 1
        assert allocated == (os.fstat(root_fd).st_blocks + real_stat(nested).st_blocks) * 512
    finally:
        os.close(root_fd)


def test_measure_checkout_tree_propagates_a_nested_ceiling_result(tmp_path):
    root = tmp_path / "tree"
    nested = root / "nested"
    nested.mkdir(parents=True)
    (nested / "written").write_bytes(b"allocated content")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        reason, _allocated, entries = _measure_checkout_tree(
            root_fd, max_bytes=None, max_entries=1, stop_event=threading.Event(),
        )
        assert reason == "entries"
        assert entries == 2
    finally:
        os.close(root_fd)


def test_checkout_limit_requests_normal_stop_and_final_measurement_binds_error(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    (checkout / "allocated").write_bytes(b"checkout overage")
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=0)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    process = LiveProcess()
    worker.runner_process = process
    monkeypatch.setattr(worker, "_request_worker_stop", lambda observed: stopped.append(observed))
    worker._checkout_monitor_reason = "checkout-storage-limit-exceeded: bytes"
    worker._check_checkout_limit(process)
    assert worker.lane_error == "checkout-storage-limit-exceeded: bytes"
    assert stopped == [process]
    worker._checkout_monitor_reason = None
    worker.runner_process = None
    worker._stop_checkout_monitor(final_measurement=True)
    assert worker.lane_error == "checkout-storage-limit-exceeded: bytes"
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_sets_error_and_requests_stop_on_live_overage(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    (checkout / "allocated").write_bytes(b"checkout overage")
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=0)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    process = LiveProcess()
    worker.runner_process = process
    worker._request_worker_stop = lambda observed: stopped.append(observed)
    duplicate = os.dup(worker.checkout_fd)
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason == "checkout-storage-limit-exceeded: bytes"
    assert worker.lane_error is None
    assert stopped == []
    worker._check_checkout_limit(process)
    assert worker.lane_error == worker._checkout_monitor_reason
    assert stopped == [process]
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_maps_walk_error_to_unmeasurable(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    process = LiveProcess()
    worker.runner_process = process
    worker._request_worker_stop = lambda observed: stopped.append(observed)
    duplicate = os.dup(worker.checkout_fd)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("denied")),
    )
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason == "checkout-storage-unmeasurable: denied"
    assert worker.lane_error is None
    assert stopped == []
    worker._check_checkout_limit(process)
    assert worker.lane_error == worker._checkout_monitor_reason
    assert stopped == [process]
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_start_success_and_join_close_its_duplicate(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    calls = []

    class StopAfterWait:
        stopped = False

        def clear(self):
            self.stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            calls.append(seconds)
            self.stopped = True
            return True

        def set(self):
            self.stopped = True

    stop = StopAfterWait()
    worker._checkout_monitor_stop = stop
    worker.monotonic = iter((0.0, 0.1)).__next__
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: (None, 0, 0),
    )

    class InlineThread:
        def __init__(self, *, target, args, daemon):
            self.target = target
            self.args = args
            self.daemon = daemon
            self.started = False
            self.joined = False

        def start(self):
            self.started = True
            self.target(*self.args)

        def join(self):
            self.joined = True

    monkeypatch.setattr(executor_worker_module, "_REAL_THREAD", InlineThread)

    class ExitedProcess:
        def poll(self):
            return 0

    worker._start_checkout_monitor(ExitedProcess())
    thread = worker._checkout_monitor_thread
    assert thread is not None and thread.started and thread.daemon
    worker._stop_checkout_monitor(final_measurement=False)
    assert thread.joined
    assert calls == [30]
    assert worker._checkout_monitor_reason is None
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_stopped_walk_does_not_bind_a_checkout_reason(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=1048576)
    duplicate = os.dup(worker.checkout_fd)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: ("stopped", 0, 0),
    )
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason is None
    assert worker.lane_error is None
    assert _fd_is_closed(duplicate)

    worker._checkout_monitor_stop.set()
    duplicate = os.dup(worker.checkout_fd)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: pytest.fail("a pre-stopped monitor must not start a walk"),
    )
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason is None
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_repeats_after_a_false_wait_result(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    walk_count = []
    pause_calls = []

    class StopOnSecondWait:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, duration):
            pause_calls.append(duration)
            if len(pause_calls) == 2:
                self.stopped = True
                return True
            return False

    stop = StopOnSecondWait()
    worker._checkout_monitor_stop = stop
    ticks = iter((0.0, 0.1, 1.0, 1.1))
    worker.monotonic = lambda: next(ticks)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: (walk_count.append(True) or None, 0, 0),
    )
    duplicate = os.dup(worker.checkout_fd)
    worker._checkout_monitor(duplicate)
    assert len(walk_count) == 2
    assert pause_calls == [30, 30]
    assert worker._checkout_monitor_reason is None
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_unexpected_baseexception_requests_stop(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=1048576)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    process = LiveProcess()
    worker.runner_process = process
    worker._request_worker_stop = lambda observed: stopped.append(observed)
    worker.monotonic = lambda: (_ for _ in ()).throw(KeyboardInterrupt("clock interrupted"))
    duplicate = os.dup(worker.checkout_fd)
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason == "checkout-storage-unmeasurable: KeyboardInterrupt: clock interrupted"
    assert worker.lane_error is None
    assert stopped == []
    worker._check_checkout_limit(process)
    assert worker.lane_error == worker._checkout_monitor_reason
    assert stopped == [process]
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_limit_ignores_an_already_exited_process_and_preserves_first_error(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.lane_error = "prior lane failure"
    worker._checkout_monitor_reason = "checkout-storage-limit-exceeded: entries"
    stopped = []

    class ExitedProcess:
        def poll(self):
            return 0

    worker.runner_process = ExitedProcess()
    worker._request_worker_stop = lambda process: stopped.append(process)
    worker._check_checkout_limit(worker.runner_process)
    assert worker.lane_error == "prior lane failure"
    assert stopped == []
    worker._checkout_monitor_reason = None
    worker._check_checkout_limit(worker.runner_process)
    assert stopped == []


def test_checkout_final_measurement_maps_walk_error_to_unmeasurable(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("final walk denied")),
    )
    worker._stop_checkout_monitor(final_measurement=True)
    assert worker._checkout_monitor_reason == "checkout-storage-unmeasurable: final walk denied"
    assert worker.lane_error == worker._checkout_monitor_reason
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


@pytest.mark.parametrize("where", ["monitor", "final"])
@pytest.mark.parametrize("change", ["replaced", "missing", "symlink", "error", "unchanged"])
def test_checkout_identity_is_checked_after_monitor_and_final_walk(tmp_path, monkeypatch, where, change):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    moved = checkout.with_name("moved-checkout")
    if change == "replaced":
        checkout.rename(moved)
        checkout.mkdir()
    elif change == "missing":
        checkout.rmdir()
    elif change == "symlink":
        outside = tmp_path / "outside-checkout"
        outside.mkdir()
        checkout.rmdir()
        checkout.symlink_to(outside, target_is_directory=True)
    elif change == "error":
        monkeypatch.setattr(
            executor_worker_module, "_open_parent",
            lambda *_args: (_ for _ in ()).throw(PermissionError("identity denied")),
        )
    monkeypatch.setattr(executor_worker_module, "_measure_checkout_tree", lambda *_a, **_kw: (None, 0, 0))
    if where == "monitor":
        worker._checkout_monitor_stop.wait = lambda _pause: True
        worker._checkout_monitor(os.dup(worker.checkout_fd))
    else:
        worker._stop_checkout_monitor(final_measurement=True)
    if change in {"replaced", "missing", "symlink"}:
        expected = "checkout-storage-unmeasurable: checkout directory was moved or replaced"
    elif change == "error":
        expected = "checkout-storage-unmeasurable: checkout directory was moved or replaced: identity denied"
    else:
        expected = None
    assert worker._checkout_monitor_reason == expected
    if where == "monitor":
        assert worker.lane_error is None  # the monitor thread only publishes; the worker thread binds
        worker._check_checkout_limit(type("ExitedProcess", (), {"poll": lambda _self: 0})())
    assert worker.lane_error == expected
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_identity_is_not_checked_when_both_ceilings_are_absent(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(worker.repo_root / worker.checkout_rel, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(worker, "_checkout_identity_reason", lambda *_a: (_ for _ in ()).throw(AssertionError("identity check ran")))
    monkeypatch.setattr(executor_worker_module, "_measure_checkout_tree", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("walk ran")))
    worker._start_checkout_monitor(type("Exited", (), {"poll": lambda _self: 0})())
    assert worker._checkout_monitor_thread is None
    worker._stop_checkout_monitor(final_measurement=True)
    assert worker._checkout_monitor_reason is None
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_start_failure_is_fail_closed(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=1048576)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    process = LiveProcess()
    worker.runner_process = process
    worker._request_worker_stop = lambda observed: stopped.append(observed)
    monkeypatch.setattr(
        executor_worker_module.os, "dup",
        lambda _fd: (_ for _ in ()).throw(OSError("dup refused")),
    )
    worker._start_checkout_monitor(process)
    assert worker._checkout_monitor_reason == "checkout-storage-unmeasurable: thread start failed: dup refused"
    assert worker.lane_error == worker._checkout_monitor_reason
    assert stopped == [process]
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


@pytest.mark.parametrize(("walk_duration", "expected_pause"), [(0.1, 30), (4, 36)])
def test_checkout_monitor_pause_scales_to_interval_and_walk_duration(tmp_path, monkeypatch, walk_duration, expected_pause):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    calls = []

    class StopAfterWait:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            self.stopped = True
            calls.append(seconds)
            return True

    stop = StopAfterWait()
    worker._checkout_monitor_stop = stop
    ticks = iter((0.0, walk_duration))
    worker.monotonic = lambda: next(ticks)
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **kwargs: (calls.append(kwargs["stop_event"]) or None, 0, 0),
    )
    duplicate = os.dup(worker.checkout_fd)
    worker._checkout_monitor(duplicate)
    assert calls == [stop, expected_pause]
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_limits_are_opt_in_and_enforced_independently(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    (checkout / "allocated").write_bytes(b"payload")
    stop = threading.Event()
    bytes_only = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=0, checkout_max_entries=None)
    worker.policy = bytes_only
    assert _measure_checkout_tree(
        worker.checkout_fd, max_bytes=bytes_only.checkout_max_bytes,
        max_entries=bytes_only.checkout_max_entries, stop_event=stop,
    )[0] == "bytes"
    entries_only = __import__("dataclasses").replace(
        worker.policy, checkout_max_bytes=None, checkout_max_entries=0,
    )
    worker.policy = entries_only
    assert _measure_checkout_tree(
        worker.checkout_fd, max_bytes=entries_only.checkout_max_bytes,
        max_entries=entries_only.checkout_max_entries, stop_event=stop,
    )[0] == "entries"
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_monitor_thread_start_failure_is_fail_closed(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    stopped = []

    class LiveProcess:
        def poll(self):
            return None

    class BrokenThread:
        def __init__(self, **_kwargs):
            pass

        def start(self):
            raise RuntimeError("start refused")

    process = LiveProcess()
    worker.runner_process = process
    worker._request_worker_stop = lambda observed: stopped.append(observed)
    monkeypatch.setattr(executor_worker_module, "_REAL_THREAD", BrokenThread)
    worker._start_checkout_monitor(process)
    assert worker._checkout_monitor_reason == "checkout-storage-unmeasurable: thread start failed: start refused"
    assert worker.lane_error == worker._checkout_monitor_reason
    assert stopped == [process]
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_no_checkout_limits_start_no_thread_and_do_no_measurement(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    assert worker.policy.checkout_max_bytes is None
    assert worker.policy.checkout_max_entries is None
    monkeypatch.setattr(
        executor_worker_module, "_measure_checkout_tree",
        lambda *_args, **_kwargs: pytest.fail("disabled checkout measurement must not walk"),
    )

    class ExitedProcess:
        def poll(self):
            return 0

    worker._start_checkout_monitor(ExitedProcess())
    assert worker._checkout_monitor_thread is None
    worker._stop_checkout_monitor(final_measurement=True)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def _fd_is_closed(fd):
    try:
        os.fstat(fd)
    except OSError:
        return True
    return False


def test_checkout_removal_ignores_old_tree_bounds_and_never_follows_links(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    checkout = root / ".fleetd-worktrees" / "job"
    outside = tmp_path / "outside"
    checkout.mkdir(parents=True)
    outside.mkdir()
    (outside / "keep").write_text("outside", encoding="utf-8")
    deep = checkout
    for index in range(6):
        deep = deep / f"d{index}"
        deep.mkdir()
    for index in range(20):
        (checkout / f"f{index}").write_text("payload", encoding="utf-8")
    (deep / "outside-link").symlink_to(outside, target_is_directory=True)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(executor_worker_module, "MAX_TREE_ENTRIES", 1)
    monkeypatch.setattr(executor_worker_module, "MAX_DIRECTORY_ENTRIES", 1)
    monkeypatch.setattr(executor_worker_module, "MAX_TREE_DEPTH", 1)
    try:
        _remove_checkout_beneath(root_fd, ".fleetd-worktrees/job")
    finally:
        os.close(root_fd)
    assert not checkout.exists()
    assert (outside / "keep").read_text(encoding="utf-8") == "outside"


@pytest.mark.parametrize("target_kind", ["file", "directory-link", "file-link"])
def test_checkout_removal_unlinks_a_non_directory_without_following_it(tmp_path, target_kind):
    root = tmp_path / "repo"
    root.mkdir()
    target = root / "checkout"
    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    outside_content = outside_dir / "keep"
    outside_content.write_text("outside", encoding="utf-8")
    outside_file = tmp_path / "outside-file"
    outside_file.write_text("outside-file", encoding="utf-8")
    if target_kind == "file":
        target.write_text("checkout-file", encoding="utf-8")
    elif target_kind == "directory-link":
        target.symlink_to(outside_dir, target_is_directory=True)
    else:
        target.symlink_to(outside_file)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        _remove_checkout_beneath(root_fd, "checkout")
    finally:
        os.close(root_fd)
    assert not target.exists() and not target.is_symlink()
    assert outside_content.read_text(encoding="utf-8") == "outside"
    assert outside_file.read_text(encoding="utf-8") == "outside-file"


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        ("walk", "checkout-storage-unmeasurable: denied"),
        ("limit", "checkout-storage-limit-exceeded: bytes"),
        ("base", "checkout-storage-unmeasurable: KeyboardInterrupt: denied"),
    ],
)
def test_checkout_monitor_without_a_runner_process_only_records_the_reason(tmp_path, monkeypatch, failure, expected):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=1048576)

    def measure(*_args, **_kwargs):
        if failure == "walk":
            raise PermissionError("denied")
        if failure == "base":
            raise KeyboardInterrupt("denied")
        return "bytes", 0, 0

    monkeypatch.setattr(executor_worker_module, "_measure_checkout_tree", measure)
    stopped = []
    worker.runner_process = None
    worker._request_worker_stop = stopped.append
    # A monitor that wrongly goes on to its pause ends here instead of hanging.
    worker._checkout_monitor_stop.wait = lambda _pause: True
    duplicate = os.dup(worker.checkout_fd)
    worker._checkout_monitor(duplicate)
    assert worker._checkout_monitor_reason == expected
    assert worker.lane_error is None
    assert stopped == []
    assert _fd_is_closed(duplicate)
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


@pytest.mark.parametrize("memory_settle", [False, True])
def test_checkout_reason_is_handled_on_worker_thread_in_wait_and_memory_settle(
    tmp_path, memory_settle,
):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1", "extra_argv": [], "base": None}
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    worker.repo_root = repo
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": worker.job_id, "state": "running",
        "guard": {"present": False}, "lane_mode": "host",
    }), encoding="utf-8")
    worker._helper = lambda _mode, *args, cwd_fd=None: (
        executor_worker_module._prepare_event(cwd_fd, args[1]), CommandResult(0),
    )[1]
    worker._read_events = lambda *, final=True: []
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_bytes=1048576)
    reason = "checkout-storage-limit-exceeded: bytes"
    worker._checkout_monitor_reason = None
    worker._checkout_monitor_wakeup.clear()
    stops = []
    joins = []

    class Process:
        pid = 998
        status = None
        stdout = None

        def poll(self):
            return self.status

    process = Process()

    class Runner:
        def start(self, *_args, **_kwargs):
            return process

    class Signals:
        def terminate_group(self, pid):
            stops.append(pid)
            process.status = 143

    class MonitorThread:
        def join(self):
            joins.append(True)

    worker.runner = Runner()
    worker.process_signals = Signals()

    def start_monitor(_process):
        worker._checkout_monitor_thread = MonitorThread()
        if memory_settle:
            worker._checkout_monitor_reason = reason
            worker._checkout_monitor_wakeup.set()

    worker._start_checkout_monitor = start_monitor
    waits = []

    def waiter(_duration):
        waits.append(True)
        if memory_settle or len(waits) > 1:
            pytest.fail("worker loop did not stop at its own fake sequence")
        worker._publish_checkout_monitor_reason(reason)

    worker.waiter = waiter
    memory_lock = os.open(tmp_path / "memory.lock", os.O_CREAT | os.O_RDWR, 0o600) if memory_settle else None
    try:
        status = worker._run_lane("run-gate", "host", {"runner_name": None}, memory_lock)
        assert status == 143
        assert worker.lane_error == reason
        assert stops == [process.pid]
        assert joins == [True]
        assert waits == ([] if memory_settle else [True])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_resumed_lane_handles_checkout_reason_on_worker_thread(tmp_path):
    class StopAfterAction(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner_process = type("Process", (), {"poll": lambda _self: None})()
    worker._checkout_monitor_reason = "checkout-storage-limit-exceeded: entries"
    worker._save_post_start_retry = lambda _reason: None
    worker._state = lambda: {"lane_process_status": None}
    worker._follow_lane_events = lambda **_kwargs: None
    stops = []
    worker._request_worker_stop = lambda process: stops.append(process)
    worker.waiter = lambda _duration: (_ for _ in ()).throw(StopAfterAction())
    with pytest.raises(StopAfterAction):
        worker._resume_lane_after_worker_error("recovery")
    assert worker.lane_error == "worker-post-start-error: recovery"
    assert stops == [worker.runner_process, worker.runner_process, worker.runner_process]


def test_resumed_lane_checks_state_again_after_error_without_process_handle(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    reads = []
    waits = []
    retries = []

    def state():
        reads.append(True)
        if len(reads) == 1:
            raise OSError("state unavailable")
        return {"lane_process_status": None}

    worker._state = state
    worker._save_post_start_retry = lambda _reason: None
    worker._retry_state_save = lambda **updates: retries.append(updates)
    worker.waiter = waits.append
    result = worker._resume_lane_after_worker_error("worker recovery")
    assert result == int(ExitCode.QUEUED_WITHDRAWN)
    assert len(reads) == 2
    assert waits == [1]
    assert retries == [{
        "state": "stopping", "exit_code": ExitCode.QUEUED_WITHDRAWN,
        "reason": "lane-start-outcome-uncertain-no-worker-handle", "retry_required": True,
    }]


@pytest.mark.parametrize("failing", ["poll", "stop"])
def test_checkout_limit_binds_the_error_when_poll_or_stop_request_fails(tmp_path, failing):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._checkout_monitor_reason = "checkout-storage-limit-exceeded: bytes"
    stopped = []

    class Process:
        def poll(self):
            if failing == "poll":
                raise OSError("poll failed")
            return None

    def request_stop(process):
        stopped.append(process)
        if failing == "stop":
            raise AdmissionError(70, "stop refused")

    process = Process()
    worker.runner_process = process
    worker._request_worker_stop = request_stop
    worker._check_checkout_limit(process)
    assert worker.lane_error == "checkout-storage-limit-exceeded: bytes"
    assert stopped == [process]


def test_a_ceiling_stop_alone_binds_error_without_a_cancel_even_with_unknown_presence(tmp_path):
    """FD-109 M2: only a cancel is refused; an unrequested ceiling stop still ends ERROR."""

    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    (checkout / "allocated").write_bytes(b"checkout overage")
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="ephemeral", guard={"present": None}, cancel_requested=False)
    worker.lane_error = "checkout-storage-limit-exceeded: bytes"
    event = {
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    try:
        bound = worker._bind_verdict([event], 0, [])
        assert bound["verdict"] == "ERROR"
        assert bound["exit_code"] == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert "checkout-storage-limit-exceeded: bytes" in bound["binding_reasons"]
    finally:
        os.close(worker.checkout_fd)
        worker.checkout_fd = -1
        for fd in (worker.project_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_checkout_final_measurement_under_the_ceiling_binds_nothing(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.policy = __import__("dataclasses").replace(worker.policy, checkout_max_entries=1024)
    worker._stop_checkout_monitor(final_measurement=True)
    assert worker._checkout_monitor_reason is None
    assert worker.lane_error is None
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1


def test_checkout_removal_refuses_a_target_that_became_a_directory_after_its_stat(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "checkout").mkdir(parents=True)
    kept = root / "checkout" / "kept"
    kept.write_text("keep", encoding="utf-8")
    file_info = os.stat(kept)
    real_stat = os.stat

    def stat_before_swap(path, *args, **kwargs):
        if path == "checkout" and kwargs.get("dir_fd") is not None:
            return file_info
        return real_stat(path, *args, **kwargs)

    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with monkeypatch.context() as patched:
            patched.setattr(executor_worker_module.os, "stat", stat_before_swap)
            with pytest.raises(IsADirectoryError):
                _remove_checkout_beneath(root_fd, "checkout")
    finally:
        os.close(root_fd)
    assert kept.read_text(encoding="utf-8") == "keep"


def _policy(tmp_path, identities="", extra_argv='[["--verbose"]]'):
    _policy_value, checkout = _protocol_policy(tmp_path, identities=identities, extra_argv=extra_argv)
    path = tmp_path / "agent.toml"
    text = path.read_text(encoding="utf-8").replace(
        "max_connections = 4\n",
        'max_connections = 4\nrunner_user = "vscode"\nexecutor_enabled = true\n',
    )
    path.write_text(text, encoding="utf-8")
    return load_agent_policy(path), checkout


class _Handle:
    def __init__(self, fd=37):
        self.fd = fd
        self.handed_off = False
        self.live = True

    def fileno(self):
        return self.fd

    def handoff(self):
        self.handed_off = True
        self.live = False


class _Scope:
    def __init__(self, state=None):
        self.state = state
        self.calls = []

    def launch(self, unit, argv, lock_fd, handshake_read_fd, handshake_write_fd):
        self.calls.append((unit, list(argv), lock_fd, handshake_read_fd, handshake_write_fd))
        return self.state or ScopeState(unit, True, 412)


def _executor(tmp_path, *, scope=None, user_resolver=None, guard_presence=None):
    policy, _ = _policy(tmp_path)
    state = tmp_path / "state"
    jobs = state / "jobs"
    jobs.mkdir(parents=True)
    jobs.chmod(0o700)
    return HostJobExecutor(
        state, policy, policy_path=tmp_path / "agent.toml",
        scope_launcher=scope or _Scope(),
        user_resolver=user_resolver or (lambda name: RunnerIdentity(name, 1001, 1001, (1001, 44))),
        guard_presence=guard_presence,
        clock=lambda: "2026-11-27T00:00:00Z",
    ), policy, state


def _durable_job(state, request):
    job_dir = state / "jobs" / request["job_id"]
    job_dir.mkdir(mode=0o700)
    (job_dir / "request.json").write_text("{}", encoding="utf-8")
    return job_dir


def test_policy_requires_runner_user_and_retains_the_configured_value(tmp_path):
    policy, _ = _policy(tmp_path)
    assert policy.runner_user == "vscode"

    path = tmp_path / "agent.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('runner_user = "vscode"\n', ""), encoding="utf-8")
    with pytest.raises(ContractError, match="missing key.*runner_user"):
        load_agent_policy(path)


def test_store_collection_accepts_multiple_nonoverlapping_repository_relative_paths(tmp_path):
    policy, _checkout = _policy(tmp_path)
    identity = policy.resolve_peer(1000, 100)
    request = _submit()
    request["stores"] = {"collect": ["scripts/netcup/.run-gate/assay-shards", "fleetd/.assay"] , "seed": None}
    assert validate_request(request, identity, policy) is request

    request["stores"] = {"collect": ["fleetd", "fleetd/tests"], "seed": None}
    with pytest.raises(AdmissionError, match="may not overlap"):
        validate_request(request, identity, policy)


def test_executor_start_hands_off_flock_only_after_scope_confirmation(tmp_path):
    scope = _Scope()
    executor, policy, state = _executor(tmp_path, scope=scope)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state, request)
    handle = _Handle()

    result = executor.start(request, handle)

    unit, argv, lock_fd, _read_fd, _write_fd = scope.calls[0]
    assert unit == f"fleetd-job-{request['job_id']}.scope"
    assert argv[:4] == [executor.python_executable, "-m", "fleetd.executor_worker", "worker"]
    assert "--state-dir" in argv and str(state) in argv
    assert "--policy" in argv and str(executor.policy_path) in argv
    assert "--job-id" in argv and request["job_id"] in argv
    assert "--lock-fd" in argv and str(handle.fd) in argv
    assert "--handshake-fd" in argv
    assert lock_fd == handle.fd
    assert handle.handed_off and not handle.live
    assert result["state"] == "running"
    assert result["executor_pid"] == 412
    assert result["started_utc"] == "2026-11-27T00:00:00Z"
    assert json.loads((job_dir / "state.json").read_text(encoding="utf-8"))["scope"] == unit


def test_executor_holds_worker_start_gate_until_scope_confirmation(tmp_path):
    observed = []
    executor, _policy_value, state = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state, request)

    class _CheckingScope:
        def launch(self, unit, argv, lock_fd, _read_fd, _write_fd):
            gate_fd = os.open(job_dir / "start.lock", os.O_RDWR)
            try:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(gate_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                observed.append((unit, list(argv), lock_fd))
            finally:
                os.close(gate_fd)
            return ScopeState(unit, True, 413)

    executor.scope_launcher = _CheckingScope()
    handle = _Handle()

    result = executor.start(request, handle)

    assert handle.handed_off is True
    assert result["start_confirmed"] is True
    assert result["executor_pid"] == 413
    gate_fd = os.open(job_dir / "start.lock", os.O_RDWR)
    try:
        fcntl.flock(gate_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert observed[0][2] == handle.fd
    finally:
        fcntl.flock(gate_fd, fcntl.LOCK_UN)
        os.close(gate_fd)


def test_cancel_during_scope_start_survives_confirmation_state_write(tmp_path):
    executor, _policy_value, state = _executor(tmp_path, guard_presence=lambda: False)
    request = _submit()
    job_dir = _durable_job(state, request)

    class _CancelDuringLaunch:
        def launch(self, unit, _argv, _lock_fd, _read_fd, _write_fd):
            stopped = executor.request_stop(request["job_id"], "cancel during start")
            assert stopped["cancel_requested"] is True
            return ScopeState(unit, True, 414)

    executor.scope_launcher = _CancelDuringLaunch()
    result = executor.start(request, _Handle())
    durable = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))

    assert result["start_confirmed"] is True
    assert durable["state"] == "stopping"
    assert durable["cancel_requested"] is True


def test_executor_keeps_the_admission_handle_when_scope_start_is_unconfirmed(tmp_path):
    executor, _policy_value, state = _executor(
        tmp_path, scope=_Scope(ScopeState("fleetd-job-controller-run-1.scope", False, 0)),
    )
    request = _submit()
    _durable_job(state, request)
    handle = _Handle()

    with pytest.raises(AdmissionError, match="not confirmed"):
        executor.start(request, handle)

    assert handle.live
    assert not handle.handed_off
    assert json.loads((state / "jobs" / request["job_id"] / "state.json").read_text())["state"] == "starting"


def test_worker_does_not_consume_or_complete_an_unconfirmed_start(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "start.lock").touch(mode=0o600)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1",
        "state": "starting", "start_confirmed": False,
    }), encoding="utf-8")

    try:
        assert worker.run() == 70
        assert not (worker.job_dir / "result.json").exists()
        assert json.loads((worker.job_dir / "state.json").read_text(encoding="utf-8"))["state"] == "starting"
    finally:
        os.close(worker.repo_root_fd)


def test_worker_accepts_a_confirmed_scope_start(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "start.lock").touch(mode=0o600)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1",
        "state": "running", "start_confirmed": True,
    }), encoding="utf-8")

    try:
        assert worker._await_scope_confirmation() is True
    finally:
        os.close(worker.repo_root_fd)


def test_executor_refuses_unknown_and_root_runner_users_before_launch(tmp_path):
    for resolver, message in (
        (lambda _name: (_ for _ in ()).throw(LookupError("no such user")), "unknown"),
        (lambda name: RunnerIdentity(name, 0, 0, (0,)), "non-root uid"),
    ):
        scope = _Scope()
        scenario = tmp_path / message.replace(" ", "-")
        scenario.mkdir()
        executor, _policy_value, state = _executor(scenario, scope=scope, user_resolver=resolver)
        request = _submit()
        _durable_job(state, request)
        with pytest.raises(AdmissionError, match=message):
            executor.start(request, _Handle())
        assert scope.calls == []


def test_executor_rechecks_job_commit_project_and_repository_paths(tmp_path):
    policy, _ = _policy(tmp_path)
    request = _submit()
    assert validate_job_request(request, policy) == (request["job_id"], policy.repo_roots["vbpub"])

    for update, message in (
        ({"job_id": "../outside"}, "job id"),
        ({"repo": "missing"}, "unknown repository"),
        ({"sha": "deadbeef"}, "full commit id"),
        ({"project": "../outside"}, "unsafe component"),
        ({"project": "/outside"}, "relative"),
    ):
        invalid = dict(request)
        invalid.update(update)
        with pytest.raises(AdmissionError, match=message):
            validate_job_request(invalid, policy)


def test_read_state_returns_none_for_missing_and_rejects_symlink_or_invalid_state(tmp_path):
    executor, _policy_value, state = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state, request)
    assert executor.read_state(request["job_id"]) is None

    target = job_dir / "target.json"
    target.write_text("{}", encoding="utf-8")
    (job_dir / "state.json").symlink_to(target)
    with pytest.raises(AdmissionError, match="symlink"):
        executor.read_state(request["job_id"])

    (job_dir / "state.json").unlink()
    (job_dir / "state.json").write_text('{"schema":"wrong","job_id":"controller-run-1"}', encoding="utf-8")
    with pytest.raises(AdmissionError, match="invalid identity"):
        executor.read_state(request["job_id"])


@pytest.mark.parametrize("denied", ["fstat", "read"])
def test_state_record_descriptor_errors_are_wrapped_and_the_descriptor_is_closed(
    tmp_path, monkeypatch, denied,
):
    """An fstat or read failure of an opened state record answers 75 and still closes it."""

    executor, _policy_value, state = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state, request)
    state_path = job_dir / "state.json"
    state_path.write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"], "state": "running",
    }), encoding="utf-8")
    assert executor.read_state(request["job_id"])["state"] == "running"

    real_open = os.open
    real_fstat = os.fstat
    real_read = os.read
    opened = []
    # The descriptor of the state record currently open; it is emptied when the
    # kernel call is denied, because the number is reused by the next open.
    subject = []

    def record_state_open(path, *args, **kwargs):
        fd = real_open(path, *args, **kwargs)
        if Path(path) == state_path:
            opened.append(fd)
            subject[:] = [fd]
        return fd

    def deny_fstat(fd):
        if denied == "fstat" and subject and fd == subject[0]:
            subject.clear()
            raise OSError(errno.EIO, "state record fstat failed")
        return real_fstat(fd)

    def deny_read(fd, size):
        if denied == "read" and subject and fd == subject[0]:
            subject.clear()
            raise OSError(errno.EIO, "state record read failed")
        return real_read(fd, size)

    monkeypatch.setattr(executor_module.os, "open", record_state_open)
    monkeypatch.setattr(executor_module.os, "fstat", deny_fstat)
    monkeypatch.setattr(executor_module.os, "read", deny_read)

    with pytest.raises(AdmissionError, match="cannot read executor state record") as refused:
        executor.read_state(request["job_id"])
    assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert "executor state record" in refused.value.reason

    assert opened, "the state record descriptor was never opened"
    with pytest.raises(OSError) as closed:
        real_fstat(opened[-1])
    assert closed.value.errno == errno.EBADF, "the refused state read left its descriptor open"

    with pytest.raises(AdmissionError, match="cannot read executor state record") as stopped:
        executor.request_stop(request["job_id"], "stop")
    assert stopped.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert stopped.value.reason == refused.value.reason
    assert "cannot lock executor state" not in stopped.value.reason

    with pytest.raises(OSError) as closed_stop:
        real_fstat(opened[-1])
    assert closed_stop.value.errno == errno.EBADF, "the refused stop read left its descriptor open"


def test_systemd_scope_launcher_uses_argv_and_inherits_only_the_job_lock():
    popen_calls = []
    command_calls = []

    def popen(argv, **kwargs):
        popen_calls.append((argv, kwargs))
        os.write(kwargs["pass_fds"][1], b"515\n")
        return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()

    def run(argv, **kwargs):
        command_calls.append((argv, kwargs))
        return subprocess.CompletedProcess(
            argv, 0, "ActiveState=active\nMainPID=999\n", "",
        )

    read_fd, write_fd = os.pipe()
    reaped = []
    launcher = SystemdScopeLauncher(
        3, popen=popen, run=run,
        pid_cgroup=lambda pid: f"/user.slice/fleetd-job-controller-run-1.scope" if pid == 515 else "/wrong",
        reaper_start=lambda wait: reaped.append(wait),
    )
    state = launcher.launch(
        "fleetd-job-controller-run-1.scope", ["/usr/bin/python3", "-m", "worker"],
        37, read_fd, write_fd,
    )

    argv, options = popen_calls[0]
    assert argv == [
        "systemd-run", "--scope", "--quiet", "--collect", "--unit",
        "fleetd-job-controller-run-1.scope", "--", "/usr/bin/python3", "-m", "worker",
    ]
    assert options["pass_fds"] == (37, write_fd)
    assert options["start_new_session"] is True
    query, query_options = command_calls[0]
    assert query[:2] == ["systemctl", "show"]
    assert query[-1] == "fleetd-job-controller-run-1.scope"
    assert 0 < query_options["timeout"] <= 3
    assert state == ScopeState("fleetd-job-controller-run-1.scope", True, 515)
    assert len(reaped) == 1
    os.close(read_fd)


def test_systemd_scope_launcher_refuses_failed_or_unreadable_confirmation():
    def launch_with(run):
        read_fd, write_fd = os.pipe()
        def popen(_argv, **kwargs):
            os.write(kwargs["pass_fds"][1], b"515\n")
            return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()
        now = [0.0]
        launcher = SystemdScopeLauncher(
            1, popen=popen, run=run, pid_cgroup=lambda _pid: "/x/fleetd-job-x.scope",
            waiter=lambda amount: now.__setitem__(0, now[0] + amount),
            monotonic=lambda: now[0], reaper_start=lambda _wait: None,
        )
        try:
            launcher.launch("fleetd-job-x.scope", ["python3", "worker"], 8, read_fd, write_fd)
        finally:
            os.close(read_fd)

    with pytest.raises(AdmissionError, match="timed out confirming active job scope"):
        launch_with(lambda _argv, **_kwargs: (_ for _ in ()).throw(OSError("systemctl unavailable")))

    with pytest.raises(AdmissionError, match="timed out confirming active job scope"):
        launch_with(lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, "ActiveState=activating\n", ""))


def test_systemd_scope_launcher_refuses_when_scope_command_cannot_start():
    launcher = SystemdScopeLauncher(
        1,
        popen=lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("systemd-run missing")),
        run=lambda *_args, **_kwargs: pytest.fail("systemctl must not run after spawn failure"),
    )
    read_fd, write_fd = os.pipe()
    try:
        with pytest.raises(AdmissionError, match="cannot start job scope"):
            launcher.launch("fleetd-job-x.scope", ["python3", "worker"], 8, read_fd, write_fd)
    finally:
        os.close(read_fd)


def test_systemd_scope_launcher_requires_handshake_pid_and_matching_cgroup():
    def launch_with(*, handshake, cgroup):
        read_fd, write_fd = os.pipe()

        def popen(_argv, **kwargs):
            if handshake is not None:
                os.write(kwargs["pass_fds"][1], handshake)
            return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()

        launcher = SystemdScopeLauncher(
            1,
            popen=popen,
            run=lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, "ActiveState=active\nMainPID=999\n", ""),
            pid_cgroup=lambda _pid: cgroup,
            reaper_start=lambda _wait: None,
        )
        try:
            return launcher.launch("fleetd-job-x.scope", ["python3", "worker"], 8, read_fd, write_fd)
        finally:
            os.close(read_fd)

    with pytest.raises(AdmissionError, match="handshake pid 516 differs"):
        launch_with(handshake=b"516\n", cgroup="/x/fleetd-job-x.scope")
    with pytest.raises(AdmissionError, match="not scope fleetd-job-x.scope"):
        launch_with(handshake=b"515\n", cgroup="/x/other.scope")


def test_scope_reaper_starts_a_daemon_waiter_thread_without_waiting_in_the_agent():
    calls = []

    class _Thread:
        def __init__(self, *, target, daemon):
            calls.append((target, daemon))

        def start(self):
            calls.append("start")

    def wait():
        return 0

    _start_reaper(wait, thread_factory=_Thread)
    assert calls == [(wait, True), "start"]


def test_scope_launcher_refuses_unreapable_worker_and_unreadable_worker_cgroup():
    read_fd, write_fd = os.pipe()

    def popen(_argv, **kwargs):
        os.write(kwargs["pass_fds"][1], b"515\n")
        return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()

    active = lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, "ActiveState=active\n", "")
    try:
        unreapable = SystemdScopeLauncher(
            1, popen=popen, run=lambda *_args, **_kwargs: pytest.fail("scope query ran before reaper startup"),
            reaper_start=lambda _wait: (_ for _ in ()).throw(RuntimeError("thread unavailable")),
        )
        with pytest.raises(AdmissionError, match="cannot reap job scope command"):
            unreapable.launch("fleetd-job-x.scope", ["worker"], 8, read_fd, write_fd)
    finally:
        os.close(read_fd)

    read_fd, write_fd = os.pipe()
    try:
        unreadable = SystemdScopeLauncher(
            1, popen=popen, run=active,
            pid_cgroup=lambda _pid: (_ for _ in ()).throw(OSError("procfs unavailable")),
            reaper_start=lambda _wait: None,
        )
        with pytest.raises(AdmissionError, match="cannot read worker 515 cgroup"):
            unreadable.launch("fleetd-job-x.scope", ["worker"], 8, read_fd, write_fd)
    finally:
        os.close(read_fd)


def test_scope_launcher_retries_reaper_setup_after_baseexception(monkeypatch):
    read_fd, write_fd = os.pipe()
    reaper_calls = []

    def popen(_argv, **kwargs):
        os.write(kwargs["pass_fds"][1], b"516\n")
        return type("WorkerProcess", (), {"pid": 516, "wait": lambda _self: 0})()

    def reaper(wait):
        reaper_calls.append(wait)
        if len(reaper_calls) == 1:
            raise KeyboardInterrupt("reaper setup interrupted")

    launcher = SystemdScopeLauncher(1, popen=popen, reaper_start=reaper)
    try:
        with pytest.raises(KeyboardInterrupt, match="reaper setup interrupted"):
            launcher.launch("fleetd-job-x.scope", ["worker"], 8, read_fd, write_fd)
        assert len(reaper_calls) == 2
    finally:
        for fd in (read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass


def test_scope_launcher_refuses_when_reaper_retry_also_fails():
    read_fd, write_fd = os.pipe()
    reaper_calls = []

    def popen(_argv, **_kwargs):
        return type("WorkerProcess", (), {"pid": 517, "wait": lambda _self: 0})()

    def reaper(_wait):
        reaper_calls.append(True)
        if len(reaper_calls) == 1:
            raise KeyboardInterrupt("first reaper setup interrupted")
        raise RuntimeError("retry could not own wait")

    launcher = SystemdScopeLauncher(1, popen=popen, reaper_start=reaper)
    try:
        with pytest.raises(AdmissionError, match="after interrupted reaper setup"):
            launcher.launch("fleetd-job-y.scope", ["worker"], 8, read_fd, write_fd)
        assert reaper_calls == [True, True]
    finally:
        for fd in (read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass


def test_worker_main_verifies_flock_before_handshake_and_execution(tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    lock_path = state_dir / "admission.lock"
    lock_path.touch()
    lock_fd = os.open(lock_path, os.O_RDWR)
    read_fd, write_fd = os.pipe()
    order = []
    real_flock = fcntl.flock
    real_write = os.write

    class _Policy:
        executor_enabled = True

    class _Worker:
        def __init__(self, _state_dir, _policy, _job_id, _lock_fd):
            pass

        def run(self):
            order.append("run")
            return 0

    def flock(fd, operation):
        order.append("flock")
        return real_flock(fd, operation)

    def write(fd, body):
        order.append("write")
        return real_write(fd, body)

    monkeypatch.setattr(executor_worker_module, "load_agent_policy", lambda _path: _Policy())
    monkeypatch.setattr(executor_worker_module, "HostJobWorker", _Worker)
    monkeypatch.setattr(executor_worker_module.fcntl, "flock", flock)
    monkeypatch.setattr(executor_worker_module.os, "write", write)
    try:
        status = worker_main([
            "worker", "--state-dir", str(state_dir), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        handshake = os.read(read_fd, 64)
        assert status == 0
        assert handshake == f"{os.getpid()}\n".encode()
        assert order == ["flock", "write", "run"]
    finally:
        os.close(lock_fd)
        os.close(read_fd)
        try:
            os.close(write_fd)
        except OSError:
            pass


def test_worker_main_settles_interruption_after_handshake_before_run(tmp_path, monkeypatch):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    lock_path = state_dir / "admission.lock"
    lock_path.touch()
    lock_fd = os.open(lock_path, os.O_RDWR)
    read_fd, write_fd = os.pipe()
    settled = []
    real_write = os.write

    class _Policy:
        executor_enabled = True

    class _Worker:
        def __init__(self, *_args):
            self.interruption_settled = False

        def _settle_interruption_before_run(self, interrupted):
            settled.append(str(interrupted))
            self.interruption_settled = True

        def run(self):
            pytest.fail("interrupted worker must settle before entering run")

    def write(fd, body):
        written = real_write(fd, body)
        if fd == write_fd:
            raise KeyboardInterrupt("after handshake")
        return written

    monkeypatch.setattr(executor_worker_module, "load_agent_policy", lambda _path: _Policy())
    monkeypatch.setattr(executor_worker_module, "HostJobWorker", _Worker)
    monkeypatch.setattr(executor_worker_module.os, "write", write)
    try:
        with pytest.raises(KeyboardInterrupt, match="after handshake"):
            worker_main([
                "worker", "--state-dir", str(state_dir), "--policy", str(tmp_path / "agent.toml"),
                "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
            ])
        assert os.read(read_fd, 64) == f"{os.getpid()}\n".encode()
        assert settled == ["after handshake"]
    finally:
        for fd in (lock_fd, read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass


def test_worker_main_refuses_disabled_policy_before_touching_confirmed_worker(tmp_path, monkeypatch, capsys):
    _policy, _checkout = _protocol_policy(tmp_path)
    state_dir = tmp_path / "state"
    job_dir = state_dir / "jobs" / "controller-run-1"
    job_dir.mkdir(parents=True)
    durable_state = {
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1",
        "state": "running", "start_confirmed": True,
    }
    state_path = job_dir / "state.json"
    state_path.write_text(json.dumps(durable_state), encoding="utf-8")
    original_state = state_path.read_bytes()
    lock_path = state_dir / "admission.lock"
    lock_path.touch()
    lock_fd = os.open(lock_path, os.O_RDWR)
    read_fd, write_fd = os.pipe()
    calls = []

    class _Worker:
        def __init__(self, *_args):
            calls.append("constructed")

        def run(self):
            calls.append("run")
            return 0

    monkeypatch.setattr(executor_worker_module, "HostJobWorker", _Worker)
    flags = fcntl.fcntl(read_fd, fcntl.F_GETFL)
    fcntl.fcntl(read_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    try:
        status = worker_main([
            "worker", "--state-dir", str(state_dir), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        captured = capsys.readouterr()
        assert status == int(ExitCode.REFUSAL)
        assert "executor-disabled-by-agent-policy" in captured.err
        assert calls == []
        assert state_path.read_bytes() == original_state
        with pytest.raises(BlockingIOError):
            os.read(read_fd, 64)
    finally:
        for fd in (lock_fd, read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass


def test_executor_state_read_accepts_records_larger_than_legacy_64k_limit(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    state = {
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"], "state": "running",
        "large_log_excerpt": "x" * 70_000,
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert executor.read_state(request["job_id"])["large_log_excerpt"] == "x" * 70_000


def test_docker_client_queries_exact_job_label_and_accepts_only_explicit_missing_objects():
    calls = []
    container_id = "c" * 64

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, f"{container_id}\n".encode(), b"")

    docker = DockerClient(3, run=run)
    assert docker.job_containers("controller-run-1") == (container_id,)
    assert calls[0][0] == [
        "/usr/bin/docker", "--host", "unix:///var/run/docker.sock", "ps", "-a", "--no-trunc",
        "--quiet", "--filter", "label=run-gate.job=controller-run-1",
    ]
    assert calls[0][1]["timeout"] == 3

    for detail in (
        f"Error: No such object: {container_id}",
        f"Error response from daemon: No such object: {container_id}",
        f"error: no such object: {container_id}",
        f"  ERROR response from daemon:   NO SUCH OBJECT: {container_id}  ",
    ):
        absent = DockerClient(
            3,
            run=lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 1, b"", f"{detail}\n".encode()),
        )
        assert absent.inspect(container_id) is None

    unrelated = DockerClient(
        3,
        run=lambda argv, **_kwargs: subprocess.CompletedProcess(
            argv, 1, b"", f"Error: No such object: {'d' * 64}\n".encode(),
        ),
    )
    with pytest.raises(AdmissionError, match="Docker inspect.*failed"):
        unrelated.inspect(container_id)

    for detail in (
        f"Error: No such container: {container_id}",
        f"Error response from daemon: No such container: {container_id}",
    ):
        absent = DockerClient(
            3,
            run=lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 1, b"", f"{detail}\n".encode()),
        )
        absent.remove_stopped(container_id)


def test_docker_job_container_query_refuses_more_than_the_named_id_limit(monkeypatch):
    first, second = "a" * 64, "b" * 64
    monkeypatch.setattr(executor_worker_module, "MAX_DOCKER_JOB_CONTAINER_IDS", 1)
    docker = DockerClient(
        2,
        run=lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, f"{first}\n{second}\n".encode(), b""),
    )
    with pytest.raises(AdmissionError, match="MAX_DOCKER_JOB_CONTAINER_IDS"):
        docker.job_containers("controller-run-1")


def test_executor_docker_client_uses_fixed_host_closed_environment_and_absolute_binary(monkeypatch):
    calls = []

    for name, value in {
        "DOCKER_HOST": "tcp://attacker.example:2375",
        "DOCKER_CONTEXT": "attacker-context",
        "DOCKER_CONFIG": "/tmp/attacker-docker-config",
        "DOCKER_TLS_VERIFY": "1",
        "DOCKER_CERT_PATH": "/tmp/attacker-certs",
    }.items():
        monkeypatch.setenv(name, value)

    def run(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, b"[]", b"")

    DockerClient(2, run=run).command("version")

    argv, kwargs = calls[0]
    assert argv == ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock", "version"]
    assert kwargs["env"] == {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C"}
    assert kwargs["cwd"] == "/"
    assert kwargs["shell"] is False and kwargs["start_new_session"] is True
    assert kwargs["timeout"] == 2
    assert kwargs["check"] is False and kwargs["capture_output"] is True and kwargs["text"] is False


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DOCKER_HOST", "tcp://attacker.example:2375"),
        ("DOCKER_CONTEXT", "attacker-context"),
        ("DOCKER_CONFIG", "/tmp/attacker-docker-config"),
        ("DOCKER_TLS_VERIFY", "1"),
        ("DOCKER_CERT_PATH", "/tmp/attacker-certs"),
    ],
)
def test_lane_environment_uses_fixed_docker_endpoint_and_rejects_request_selectors(
    tmp_path, name, value,
):
    request = _submit()
    request["env"] = {}
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, request=request)

    environment = worker._environment()
    assert environment["DOCKER_HOST"] == "unix:///var/run/docker.sock"
    assert not ({"DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"} & environment.keys())

    worker.request["env"] = {name: value}
    with pytest.raises(AdmissionError, match=name):
        worker._environment()


def test_lane_environment_refuses_host_allowed_docker_selector_by_name(tmp_path):
    request = _submit()
    request["env"] = {}
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, request=request)
    worker.policy.env_values["DOCKER_HOST"] = frozenset({"tcp://attacker.example:2375"})

    with pytest.raises(AdmissionError, match="agent.toml.env_values.DOCKER_HOST"):
        worker._environment()


def test_executor_stop_records_cancel_intent_without_signaling_the_lane_group(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path, guard_presence=lambda: False)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "lane_pid": 412, "guard": {"present": None, "reason": "not-collected"},
    }), encoding="utf-8")

    stopped = executor.request_stop(request["job_id"], "operator request")

    assert stopped["state"] == "stopping"
    assert stopped["cancel_requested"] is True
    assert stopped["cancel_reason"] == "operator request"
    assert "stop_signal" not in stopped


def test_executor_persists_cancel_intent_when_guard_is_present_or_unknown(tmp_path):
    for name, presence in (
        ("present", lambda: True),
        ("unknown", lambda: None),
    ):
        scenario = tmp_path / name
        scenario.mkdir()
        executor, _policy_value, state_dir = _executor(
            scenario, guard_presence=presence,
        )
        request = _submit()
        job_dir = _durable_job(state_dir, request)
        (job_dir / "state.json").write_text(json.dumps({
            "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
            "state": "running", "lane_pid": 412,
        }), encoding="utf-8")
        stopped = executor.request_stop(request["job_id"], "operator request")
        state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["state"] == "stopping"
        assert state["cancel_requested"] is True
        assert stopped["cancel_requested"] is True


def test_executor_stop_records_intent_for_running_and_pending_lanes(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path, guard_presence=lambda: False)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "lane_pid": 412,
    }), encoding="utf-8")
    stopped = executor.request_stop(request["job_id"], "operator request")
    assert stopped["state"] == "stopping"
    assert stopped["cancel_requested"] is True

    other = tmp_path / "pending"
    other.mkdir()
    executor, _policy_value, state_dir = _executor(other, guard_presence=lambda: False)
    job_dir = _durable_job(state_dir, request)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"], "state": "running",
    }), encoding="utf-8")
    stopped = executor.request_stop(request["job_id"], "operator request")
    assert stopped["cancel_requested"] is True
    assert "stop_signal" not in stopped


def _worker(
    tmp_path, runner, *, finder=lambda _name: "/usr/bin/run-gate",
    gate_cgroup_parent="test-gates.slice", gate_unit_loaded=lambda _unit: True,
):
    policy, _ = _policy(tmp_path)
    worker = HostJobWorker(
        tmp_path / "state", policy, "controller-run-1", 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,)),
        runner_factory=lambda _identity: runner,
        run_gate_finder=finder,
        gate_cgroup_parent=gate_cgroup_parent,
        gate_unit_loaded=gate_unit_loaded,
        allowed_lane_modes=frozenset({"host", "exec", "ephemeral"}),
    )
    worker.runner_identity = RunnerIdentity("vscode", 1001, 1001, (1001,), "/home/vscode")
    worker.runner = runner
    worker.repo_root_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    return worker


def test_subprocess_runner_drops_groups_gid_uid_before_fchdir(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "setgroups", lambda groups: calls.append(("groups", tuple(groups))))
    monkeypatch.setattr(os, "setgid", lambda gid: calls.append(("gid", gid)))
    monkeypatch.setattr(os, "setuid", lambda uid: calls.append(("uid", uid)))
    monkeypatch.setattr(os, "fchdir", lambda fd: calls.append(("chdir", fd)))
    runner = SubprocessRunnerCommands(RunnerIdentity("runner", 1001, 1002, (1002, 44)))
    runner._preexec(27)()
    assert calls == [
        ("groups", (1002, 44)), ("gid", 1002), ("uid", 1001), ("chdir", 27),
    ]


def test_ephemeral_prerequisites_use_lane_environment_image_override_and_admission_show(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[admission]\nenabled = true\n\n"
        "[lanes.r0-r1]\nenvironment = 'tester'\n\n"
        "[environments.tester]\nmode = 'ephemeral'\nimage = 'declared:local'\n"
        "image_env = 'FLEET_TEST_IMAGE'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("FLEET_TEST_IMAGE", "root-agent:wrong")

    class _Runner:
        def __init__(self):
            self.calls = []

        def run(self, argv, *, cwd_fd, env, timeout=None):
            if argv[1:] == ["--retain-lane-container"]:
                return _RETAIN_PROBE
            self.calls.append((list(argv), cwd_fd, dict(env), timeout))
            if argv[1:] == ["--version"]:
                return CommandResult(0, b"run-gate 25.11.0\n")
            if argv[1:] == ["admission", "show"]:
                return CommandResult(0, b"admission: enabled=true max_concurrent=2\n")
            return CommandResult(1, b"", b"unexpected command")

    class _Docker:
        def __init__(self):
            self.image_refs = []

        def image(self, image):
            self.image_refs.append(image)
            return {"Config": {"User": "root"}}

    runner = _Runner()
    docker = _Docker()
    worker = _worker(tmp_path, runner)
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    worker.request = {
        "project": ".", "lane": "r0-r1", "env": {"FLEET_TEST_IMAGE": "request:chosen"},
    }
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.docker = docker
    try:
        _binary, mode, facts = worker._prerequisites()
        assert mode == "ephemeral"
        assert facts["image"] == "request:chosen"
        assert docker.image_refs == ["request:chosen"]
        admission_call = next(call for call in runner.calls if call[0][1:3] == ["admission", "show"])
        assert admission_call[2]["FLEET_TEST_IMAGE"] == "request:chosen"
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_invoker_lane_user_checks_runner_uid_and_gid_in_image(tmp_path):
    class _Docker:
        def __init__(self):
            self.checked = []

        def check_passwd(self, image, username_or_uid, job_id, *, expected_gid=None):
            self.checked.append((image, username_or_uid, job_id, expected_gid))

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002, 44))
    docker = _Docker()
    worker.docker = docker
    try:
        worker._check_lane_user("tester:local", {}, {"user": "invoker"})
        assert docker.checked == [("tester:local", "1001", "controller-run-1", 1002)]
    finally:
        os.close(worker.repo_root_fd)


def test_cancel_after_lane_starting_record_but_before_start_clears_live_marker(tmp_path):
    class _Runner:
        def start(self, *_args, **_kwargs):
            pytest.fail("cancel checkpoint must prevent lane start")

    worker = _worker(tmp_path, _Runner())
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    worker.repo_root = repo
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.request = {
        "repo": "vbpub", "project": ".", "lane": "r0-r1", "extra_argv": [], "base": None,
    }
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "stopping",
        "cancel_requested": True, "cancel_reason": "operator request",
        "guard": {"present": False},
    }), encoding="utf-8")

    def helper(mode, *args, cwd_fd=None):
        assert mode == "prepare-event"
        executor_worker_module._prepare_event(cwd_fd, args[1])
        return CommandResult(0)

    worker._helper = helper
    try:
        with pytest.raises(AdmissionError, match="operator request"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
        state = json.loads((worker.job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["lane_may_be_live"] is False
        assert state["lane_start_attempted"] is False
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)
def test_worker_handles_cancel_after_wait_without_signaling_an_exited_child(tmp_path):
    process_state = {"exit_status": None, "polls": 0}
    signal_pids = []

    class _Process:
        pid = 733

        def poll(self):
            process_state["polls"] += 1
            return process_state["exit_status"]

    class _Runner:
        def start(self, *_args, **_kwargs):
            return _Process()

    class _Signals:
        def terminate_group(self, pid):
            signal_pids.append(pid)

    worker = _worker(tmp_path, _Runner())
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    worker.request = {
        "repo": "vbpub", "project": ".", "lane": "r0-r1", "extra_argv": [], "base": None,
    }
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    worker.repo_root = repo
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "running",
        "guard": {"present": False}, "lane_mode": "host",
    }), encoding="utf-8")

    def helper(mode, *args, cwd_fd=None):
        assert mode == "prepare-event"
        executor_worker_module._prepare_event(cwd_fd, args[1])
        return CommandResult(0)

    worker._helper = helper
    # This test isolates child wait/cancel ordering.  The event-file reader is
    # injected separately because the fake helper does not switch to the
    # synthetic runner uid configured above.
    worker._read_events = lambda *, final=True: []
    worker.process_signals = _Signals()
    waits = []

    def waiter(duration):
        waits.append(duration)
        if len(waits) == 1:
            process_state["exit_status"] = 143
            worker._save_state(cancel_requested=True, cancel_reason="test cancel")

    worker.waiter = waiter
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 143
        assert signal_pids == []
        assert process_state["polls"] == 2
        state = json.loads((worker.job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["lane_process_status"] == 143
        assert state["lane_status_owner"] == "worker"
        assert "stop_signal" not in state
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)
@pytest.mark.parametrize("cancel", [False, True])
def test_worker_run_checks_out_runs_and_publishes_only_after_terminal_record(tmp_path, cancel):
    policy, empty_seed = _policy(tmp_path)
    seed_source = tmp_path / "seed-source"
    seed_source.mkdir()
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(seed_source)], check=True)
    (seed_source / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'host'\n\n[environments.host]\nmode = 'host'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(seed_source), "add", "run-gate.toml"], check=True)
    subprocess.run([
        "git", "-C", str(seed_source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "seed",
    ], check=True)
    commit = subprocess.run(
        ["git", "-C", str(seed_source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    host_seed = policy.repo_roots["vbpub"] / commit
    shutil.copytree(seed_source, host_seed)

    request = _submit()
    request["sha"] = commit
    state_dir = tmp_path / "state"
    jobs_dir = state_dir / "jobs"
    jobs_dir.mkdir(parents=True)
    jobs_dir.chmod(0o700)
    job_dir = jobs_dir / request["job_id"]
    job_dir.mkdir(mode=0o700)
    (job_dir / "start.lock").touch(mode=0o600)
    digest = AgentAdmission.request_model(request).digest()
    (job_dir / "request.json").write_text(json.dumps({
        "schema": "fleet-host-job-request/1", "group": "controller",
        "digest": digest, "request": request,
    }), encoding="utf-8")
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "start_confirmed": True,
        "scope": f"fleetd-job-{request['job_id']}.scope",
        "guard": {"present": False, "reason": "thrashguard-absent"},
    }), encoding="utf-8")
    lock_fd = os.open(state_dir / "admission.lock", os.O_CREAT | os.O_RDWR, 0o600)
    lifecycle = []
    processes = []

    class _Process:
        pid = 734

        def __init__(self):
            self.terminated = False

        def poll(self):
            if cancel and not self.terminated:
                return None
            lifecycle.append("lane-exit")
            return 143 if cancel else 0

        def wait(self):
            return 0

    class _Runner:
        def __init__(self):
            self.artifact_attempts = 0

        def run(self, argv, *, cwd_fd, env, timeout=None):
            if argv[0] == "/usr/bin/run-gate":
                if argv[1:] == ["--retain-lane-container"]:
                    return _RETAIN_PROBE
                return CommandResult(0, b"run-gate 25.11.0\n", b"")
            if argv[0] == "git":
                answer = subprocess.run(argv, capture_output=True, check=False)
                return CommandResult(answer.returncode, answer.stdout, answer.stderr)
            if len(argv) > 6 and argv[1:4] == ["-I", "-P", "-c"]:
                return self._helper(argv, cwd_fd)
            return CommandResult(127, b"", b"unhandled fake runner command")

        def run_with_input(self, argv, *, cwd_fd, env, source_fd, timeout=None):
            return CommandResult(127, b"", b"unexpected input stream")

        def run_to_fd(self, argv, *, cwd_fd, env, output_fd):
            mode = next(value for value in argv if value in {"archive-artifacts", "archive-store"})
            if mode == "archive-artifacts":
                self.artifact_attempts += 1
                if self.artifact_attempts == 1:
                    return CommandResult(1, b"", b"transient archive helper failure")
            answer = self._helper(argv, cwd_fd)
            if mode == "archive-artifacts" and answer.returncode == 0:
                lifecycle.append("collect")
            return answer

        def _helper(self, argv, cwd_fd):
            helper_args = argv[6:]
            if (
                helper_args and helper_args[0] == "remove-tree" and len(helper_args) > 2
                and helper_args[2] == f".fleetd-worktrees/{request['job_id']}"
                and "lane-start" in lifecycle
            ):
                lifecycle.append("checkout-remove")
            saved = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            stdout, stderr = io.StringIO(), io.StringIO()
            try:
                os.fchdir(cwd_fd)
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    status = worker_main(helper_args)
            finally:
                os.fchdir(saved)
                os.close(saved)
            return CommandResult(status, stdout.getvalue().encode(), stderr.getvalue().encode())

        def start(self, argv, *, cwd_fd, env, output_fd):
            lifecycle.append("lane-start")
            event_path = Path(argv[argv.index("--event-file") + 1])
            event_path.write_text(json.dumps({
                "api": "fleet-host-agent/1", "job_id": request["job_id"],
                "event": "lane-verdict", "lane": request["lane"],
                "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
            }) + "\n", encoding="utf-8")
            os.write(output_fd, b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n")
            process = _Process()
            processes.append(process)
            return process

    class _Docker:
        def __init__(self):
            self.queries = 0

        def job_containers(self, _job_id):
            self.queries += 1
            lifecycle.append("docker-query")
            if self.queries == 1:
                raise AdmissionError(75, "transient Docker query failure")
            return ()

        def inspect(self, _target):
            return None

        def remove_stopped(self, _container_id):
            return None

    runner = _Runner()
    docker = _Docker()
    waits = []

    class _Signals:
        def terminate_group(self, pid):
            assert pid == 734
            lifecycle.append("term")
            processes[0].terminated = True

    worker = None

    def waiter(duration):
        waits.append(duration)
        if cancel and not any(item == "cancel-request" for item in lifecycle):
            lifecycle.append("cancel-request")
            worker._save_state(cancel_requested=True, cancel_reason="operator request")

    worker = HostJobWorker(
        state_dir, policy, request["job_id"], lock_fd,
        user_resolver=lambda name: RunnerIdentity(name, os.getuid(), os.getgid(), (os.getgid(),), str(tmp_path)),
        runner_factory=lambda _identity: runner, docker=docker,
        pressure_reader=lambda _path: "some avg10=0.00 avg60=0.00 total=0\nfull avg10=0.00 avg60=0.00 total=0\n",
        waiter=waiter,
        run_gate_finder=lambda _name: "/usr/bin/run-gate",
        scope_process_reader=lambda _unit: (os.getpid(),),
        process_signals=_Signals(),
        allowed_lane_modes=frozenset({"host", "exec", "ephemeral"}),
    )
    terminal_records = []

    def complete(details):
        assert not (job_dir / "result.json").exists()
        assert (job_dir / "result-pending.json").is_file()
        lifecycle.append("terminal-write")
        terminal_records.append(dict(details))
        fcntl.flock(worker.lock_fd, fcntl.LOCK_UN)
        os.close(worker.lock_fd)
        worker.lock_fd = -1

    worker._complete_admission = complete
    result_code = worker.run()
    expected_exit = 143 if cancel else 0
    assert result_code == expected_exit, (
        result_code,
        (job_dir / "state.json").read_text(encoding="utf-8"),
        (job_dir / "job.log").read_text(encoding="utf-8"),
    )
    state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
    expected_verdict = "CANCELLED" if cancel else "PASS"
    assert state["state"] == ("cancelled" if cancel else "done")
    assert state["verdict"] == result["verdict"] == expected_verdict
    assert terminal_records[0]["verdict"] == expected_verdict
    assert terminal_records[0]["result_sha256"] == hashlib.sha256((job_dir / "result.json").read_bytes()).hexdigest()
    assert runner.artifact_attempts == 2
    assert docker.queries >= 2
    assert waits.count(1) >= 2
    assert state["lane_mode"] == "host"
    assert state["lane_status_owner"] == "worker"
    assert lifecycle.index("lane-exit") < lifecycle.index("collect")
    assert lifecycle.index("collect") < lifecycle.index("checkout-remove")
    assert lifecycle.index("checkout-remove") < lifecycle.index("terminal-write")
    if cancel:
        assert lifecycle.index("cancel-request") < lifecycle.index("term")
        assert lifecycle.index("term") < lifecycle.index("lane-exit")
    assert not (policy.repo_roots["vbpub"] / ".fleetd-worktrees" / request["job_id"]).exists()


_RETAIN_PROBE = CommandResult(2, b"", b"run-gate: --retain-lane-container requires --event-file and --job-id\n")


class _VersionRunner:
    def __init__(self, responses, probes=None):
        self.responses = responses
        self.calls = []
        self.probes = {} if probes is None else probes
        self.probe_calls = []

    def run(self, argv, **kwargs):
        if list(argv[1:]) == ["--retain-lane-container"]:
            self.probe_calls.append((list(argv), kwargs))
            response = self.probes.get(argv[0], _RETAIN_PROBE)
        else:
            self.calls.append(list(argv))
            response = self.responses[argv[0]]
        if isinstance(response, BaseException):
            raise response
        return response


def test_run_gate_version_parser_handles_host_header_and_floor_order():
    assert _version_from_output(b"run-gate (python 3.14) 25.0.2\n") == "25.0.2"
    assert _version_key("25.0.1") == _version_key("25.0.1+local")
    assert _version_key("25.0.1rc1") < _version_key("25.0.1")
    assert _version_key("25.0.2.dev1") < _version_key("25.0.2")
    assert _version_from_output(b"") is None
    with pytest.raises(ValueError, match="unsupported run-gate version"):
        _version_key("not-a-version")


def test_run_gate_selection_uses_supported_fallback_and_refuses_old_tools(tmp_path):
    from fleetd.executor_worker import _RG_FALLBACK

    runner = _VersionRunner({
        "/usr/bin/run-gate": CommandResult(0, b"run-gate 24.3.0\n"),
        _RG_FALLBACK: CommandResult(0, b"run-gate 25.11.0\n"),
    })
    worker = _worker(tmp_path, runner)
    try:
        assert worker._select_run_gate() == (_RG_FALLBACK, "25.11.0")
        assert [call[0] for call in runner.calls] == ["/usr/bin/run-gate", _RG_FALLBACK]
    finally:
        os.close(worker.repo_root_fd)

    no_tools_dir = tmp_path / "none"
    no_tools_dir.mkdir()
    runner = _VersionRunner({
        _RG_FALLBACK: CommandResult(0, b"run-gate 25.0.0\n"),
    })
    worker = _worker(no_tools_dir, runner, finder=lambda _name: None)
    try:
        with pytest.raises(AdmissionError, match="no usable run-gate >= 25.11.0"):
            worker._select_run_gate()
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize(("version", "probe"), [
    ("25.10.0", None),
    ("25.10.3", None),
    ("25.11.0", CommandResult(2, b"", b"usage: run-gate ... error: unrecognized arguments: --verbose\n")),
    ("25.11.0", CommandResult(0, b"", b"run-gate: --retain-lane-container requires --event-file and --job-id\n")),
    ("25.11.0", CommandResult(1, b"", b"run-gate: --retain-lane-container requires --event-file and --job-id\n")),
    ("25.11.0", CommandResult(2, b"run-gate: --retain-lane-container requires --event-file and --job-id\n", b"")),
    ("25.11.0", AdmissionError(ExitCode.QUEUED_WITHDRAWN, "runner query failed: timed out")),
    ("25.11.0", subprocess.TimeoutExpired(["run-gate", "--retain-lane-container"], 1)),
    ("25.11.0", OSError("probe executable disappeared")),
])
def test_worker_run_refuses_an_unusable_run_gate_before_checkout(tmp_path, version, probe):
    from fleetd.executor_worker import _RG_FALLBACK

    responses = {
        "/usr/bin/run-gate": CommandResult(0, f"run-gate {version}\n".encode()),
        _RG_FALLBACK: CommandResult(0, f"run-gate {version}\n".encode()),
    }
    probes = {} if probe is None else {"/usr/bin/run-gate": probe}
    runner = _VersionRunner(responses, probes)
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, runner)
    worker.request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    finalized = []
    worker._finish_unstarted = lambda code, reason: finalized.append((code, reason)) or int(code)
    worker._create_checkout = lambda: pytest.fail("an unusable run-gate must be refused before checkout")
    worker._helper = lambda *_args, **_kwargs: pytest.fail("an unusable run-gate must be refused before any helper call")
    result = worker.run()
    assert result == int(ExitCode.PREREQUISITE_MISSING)
    assert [code for code, _reason in finalized] == [ExitCode.PREREQUISITE_MISSING]
    reason = finalized[0][1]
    assert "/usr/bin/run-gate" in reason
    assert "Run-Gate" not in reason  # _finish_unstarted then publishes NOT_RUN, as for the earlier below-floor refusal
    if version == "25.10.0" or version == "25.10.3":
        assert "25.11.0" in reason and runner.probe_calls == []
    else:
        assert len(runner.probe_calls) == 1
        assert [call[0] for call in runner.probe_calls] == [["/usr/bin/run-gate", "--retain-lane-container"]]


def test_worker_check_run_gate_stores_the_probed_selection(tmp_path):
    runner = _VersionRunner({"/usr/bin/run-gate": CommandResult(0, b"run-gate 25.11.0\n")})
    worker = _worker(tmp_path, runner)
    try:
        worker.request = {"repo": "vbpub", "sha": SHA}
        worker._check_run_gate()
        assert worker.run_gate_selection == ("/usr/bin/run-gate", "25.11.0")
        assert len(runner.probe_calls) == 1
        argv, kwargs = runner.probe_calls[0]
        assert argv == ["/usr/bin/run-gate", "--retain-lane-container"]
        assert kwargs["timeout"] == worker.policy.query_timeout_s
        assert kwargs["cwd_fd"] == worker.repo_root_fd
    finally:
        os.close(worker.repo_root_fd)


def test_require_retain_probe_passes_a_policy_refusal_through(tmp_path):
    runner = _VersionRunner({})
    worker = _worker(tmp_path, runner)

    def refuse():
        raise AdmissionError(ExitCode.REFUSAL, "policy refusal")

    worker._environment = refuse
    with pytest.raises(AdmissionError) as caught:
        worker._require_retain_probe("/usr/bin/run-gate")
    assert caught.value.exit_code == ExitCode.REFUSAL
    assert runner.probe_calls == []


def test_prerequisites_use_the_stored_run_gate_selection_for_a_host_lane(tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text("[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n", encoding="utf-8")
    worker = _worker(tmp_path, _VersionRunner({}))
    worker._select_run_gate = lambda: pytest.fail("a stored selection must not be selected again")
    worker.run_gate_selection = ("/usr/bin/run-gate", "25.11.0")
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1"}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    try:
        binary, mode, facts = worker._prerequisites()
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)
    assert (binary, mode) == ("/usr/bin/run-gate", "host")
    assert facts["run_gate_version"] == "25.11.0"
    assert facts["environment"]["mode"] == "host"


def test_collection_streams_and_verifies_artifacts_and_one_store_archive(tmp_path):
    class _ArchiveRunner:
        def run_to_fd(self, argv, *, cwd_fd, output_fd, **_kwargs):
            mode = next(value for value in argv if value in {"archive-artifacts", "archive-store"})
            helper_args = list(argv[argv.index(mode):])
            cwd_save = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            stdout = io.StringIO()
            try:
                os.fchdir(cwd_fd)
                with contextlib.redirect_stdout(stdout):
                    status = worker_main(helper_args)
            finally:
                os.fchdir(cwd_save)
                os.close(cwd_save)
            return CommandResult(status, stdout.getvalue().encode("utf-8"), b"")

    checkout = tmp_path / "checkout"
    (checkout / ".assay").mkdir(parents=True)
    (checkout / ".run-gate").mkdir()
    (checkout / "store" / "nested").mkdir(parents=True)
    (checkout / ".assay" / "progress-x.jsonl").write_text('{"done":1}\n', encoding="utf-8")
    (checkout / ".run-gate" / "verdict-x.json").write_text('{"verdict":"PASS"}\n', encoding="utf-8")
    (checkout / "store" / "nested" / "payload.bin").write_bytes(b"payload")
    (checkout / "carry" / "subdir").mkdir(parents=True)
    (checkout / "carry" / "subdir" / "second.bin").write_bytes(b"second")
    worker = _worker(tmp_path, _ArchiveRunner())
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "collecting",
    }), encoding="utf-8")
    worker.request = {"project": ".", "stores": {"collect": ["store", "carry"]}}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    try:
        first = worker._collect()
        second = worker._collect()
        assert first == second
        assert first["artifact_files"] == 2
        assert first["store"]["status"] == "collected"
        checksum = (worker.job_dir / "assay-store.tgz.sha256").read_text(encoding="ascii")
        assert checksum == f"{first['store']['sha256']}  assay-store.tgz\n"
        with tarfile.open(worker.job_dir / "artifacts.tgz", "r:gz") as archive:
            assert set(archive.getnames()) >= {".assay/progress-x.jsonl", ".run-gate/verdict-x.json"}
        with tarfile.open(worker.job_dir / "assay-store.tgz", "r:gz") as archive:
            assert set(archive.getnames()) >= {
                "store/nested/payload.bin", "carry/subdir/second.bin",
            }
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_store_collection_rejects_symlinks_without_losing_artifacts(tmp_path):
    class _ArchiveRunner:
        def run_to_fd(self, argv, *, cwd_fd, output_fd, **_kwargs):
            mode = next(value for value in argv if value in {"archive-artifacts", "archive-store"})
            helper_args = list(argv[argv.index(mode):])
            cwd_save = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            stdout = io.StringIO()
            try:
                os.fchdir(cwd_fd)
                with contextlib.redirect_stdout(stdout):
                    status = worker_main(helper_args)
            finally:
                os.fchdir(cwd_save)
                os.close(cwd_save)
            return CommandResult(status, stdout.getvalue().encode("utf-8"), b"")

    checkout = tmp_path / "checkout"
    (checkout / ".assay").mkdir(parents=True)
    (checkout / ".assay" / "coverage.json").write_text("{}", encoding="utf-8")
    (checkout / "store").mkdir()
    (checkout / "store" / "escape").symlink_to(tmp_path / "outside")
    worker = _worker(tmp_path, _ArchiveRunner())
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "collecting",
    }), encoding="utf-8")
    worker.request = {"project": ".", "stores": {"collect": "store"}}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    try:
        result = worker._collect()
        assert result["store"]["status"] == "none"
        assert result["store"]["stores"] == [{"path": "store", "status": "failed", "reason": "symlink"}]
        assert (worker.job_dir / "artifacts.tgz").is_file()
        assert not (worker.job_dir / "assay-store.tgz").exists()
        assert any("STORE-COLLECT-FAILED store symlink" in line for line in (worker.job_dir / "job.log").read_text().splitlines())
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_worker_persists_start_observation_then_waits_for_lane_container_without_a_deadline(tmp_path):
    container_id = "a" * 64
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'tester'\n\n[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n",
        encoding="utf-8",
    )
    expected_source = str(repo / ".fleetd-worktrees/controller-run-1")

    class _Docker:
        def __init__(self):
            self.calls = []

        def inspect(self, target):
            self.calls.append(target)
            return {
                "Id": container_id,
                "State": {"Running": len(self.calls) < 3},
                "Mounts": [{"Type": "bind", "Source": expected_source, "Destination": "/workspace"}],
                "Config": {"Labels": {
                    "run-gate.repo": "vbpub", "run-gate.project": ".", "run-gate.lane": "r0-r1",
                    "run-gate.commit": SHA, "run-gate.name-schema": "2",
                    "run-gate.started": "2026-11-27T00:00:00Z", "run-gate.job": "controller-run-1",
                }},
            }

    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event = event_dir / "controller-run-1.jsonl"
    event.write_text(json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
        "lane": "r0-r1", "container_id": container_id, "image_id": None, "adopted": False,
    }) + "\n", encoding="utf-8")
    event.chmod(0o600)
    docker = _Docker()
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    worker.request = {"repo": "vbpub", "project": ".", "sha": SHA, "lane": "r0-r1"}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "collecting",
        "lane_mode": "ephemeral", "runner_name": None,
    }), encoding="utf-8")
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.docker = docker
    waits = []
    worker.waiter = waits.append
    try:
        events = worker._wait_for_lane_containers()
        assert len(events) == 1
        assert docker.calls == [container_id, container_id, container_id]
        assert waits == [1]
        state = json.loads((worker.job_dir / "state.json").read_text(encoding="utf-8"))
        observation = state["lane_event_observations"][0]
        assert observation["binding"]["id"] == container_id
        assert observation["binding"]["checkout_mount"] == expected_source
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_worker_records_gone_container_at_lane_started_observation_as_error(tmp_path):
    container_id = "d" * 64

    class _Docker:
        def inspect(self, target):
            assert target == container_id
            return None

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    worker.request = {"repo": "vbpub", "project": ".", "sha": SHA, "lane": "r0-r1"}
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "running",
        "lane_mode": "ephemeral", "runner_name": None,
    }), encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'tester'\n\n[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n",
        encoding="utf-8",
    )
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event = event_dir / "controller-run-1.jsonl"
    event.write_text(json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
        "lane": "r0-r1", "container_id": container_id, "image_id": None, "adopted": False,
    }) + "\n", encoding="utf-8")
    event.chmod(0o600)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    worker.docker = _Docker()
    try:
        worker._follow_lane_events(final=False)
        state = json.loads((worker.job_dir / "state.json").read_text(encoding="utf-8"))
        assert "gone at observation" in worker.lane_error
        assert state["lane_event_observations"][0]["error"] == worker.lane_error
        assert worker.event_cursor == 1
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("mode, expected_status", [
    ("host", "no-container"),
    ("ephemeral", "inspection-error"),
])
def test_event_follower_records_host_without_container_and_refuses_container_without_id(
    tmp_path, mode, expected_status,
):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    worker.request.update(sha=SHA, lane="r0-r1")
    worker._save_state(lane_mode=mode)
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id,
        "event": "lane-started", "lane": "r0-r1", "container_id": None,
        "image_id": None, "adopted": False,
    }
    worker._read_events = lambda **_kwargs: [event]
    try:
        worker._follow_lane_events(final=False)
        state = worker._state()
        observation = state["lane_event_observations"][0]
        binding = worker._bind_container_events([event], expected_sha=SHA)[0]
        assert binding["status"] == expected_status
        if mode == "host":
            assert observation["binding"]["status"] == expected_status
            assert worker.lane_error is None
        else:
            assert "no full lane-started id" in observation["error"]
            assert worker.lane_error == observation["error"]
        assert worker.event_cursor == 1
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("exit_code, expected_error", [
    (ExitCode.QUEUED_WITHDRAWN, None),
    (ExitCode.IDENTITY_OR_TRANSPORT, "event transport damaged"),
])
def test_event_follower_retries_transport_failures_and_records_permanent_errors(
    tmp_path, exit_code, expected_error,
):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(exit_code, "event transport damaged")
    )
    try:
        worker._follow_lane_events(final=False)
        assert worker.lane_error == expected_error
        assert worker.event_cursor == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("cancel", [True, False])
def test_exec_cancel_or_missing_verdict_cannot_release_the_job(tmp_path, cancel):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(lane_mode="exec", runner_name="persistent-runner", cancel_requested=cancel)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker._ensure_scope_is_only_worker = lambda: pytest.fail("exec proof failure must stop before teardown")
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("stop retry loop in test"))
    with pytest.raises(StopRetry):
        worker._finalize_lane(0)
    state = worker._state()
    expected = (
        "exec-cancel-cannot-prove-runner-process-stopped" if cancel
        else "exec-end-without-run-gate-verdict-cannot-prove-runner-process-stopped"
    )
    assert state["state"] == "stopping" and expected in state["reason"]
    assert not (job_dir / "terminal-pending.json").exists()
    assert not (job_dir / "result.json").exists()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_worker_requires_exact_job_label_and_stopped_full_ids_before_release(tmp_path):
    container_id = "e" * 64

    class _Docker:
        def __init__(self):
            self.removed = []
            self.enumerations = 0

        def job_containers(self, job_id):
            assert job_id == "controller-run-1"
            self.enumerations += 1
            return (container_id,) if self.enumerations == 1 else ()

        def inspect(self, target):
            assert target == container_id
            return {
                "Id": container_id,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": False},
            }

        def remove_stopped(self, target):
            self.removed.append(target)

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "collecting",
    }), encoding="utf-8")
    docker = _Docker()
    worker.docker = docker
    waits = []
    worker.waiter = waits.append
    try:
        worker._ensure_job_containers_stopped(remove=True)
        assert docker.removed == [container_id]
        assert docker.enumerations == 2
        assert waits == [1]
    finally:
        os.close(worker.repo_root_fd)


def test_teardown_reinspects_exact_container_until_stopped_then_removes_it(tmp_path):
    container_id = "c" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    expected_source = str(worker.repo_root / worker.checkout_rel)
    labels = {
        "run-gate.repo": "vbpub", "run-gate.project": ".", "run-gate.lane": "r0-r1",
        "run-gate.commit": SHA, "run-gate.name-schema": "2",
        "run-gate.started": "2026-11-27T00:00:00Z", "run-gate.job": worker.job_id,
    }

    class _Docker:
        def __init__(self):
            self.states = [True, False]
            self.inspected = []
            self.removed = []

        def inspect(self, target):
            assert target == container_id
            self.inspected.append(target)
            return {
                "Id": container_id,
                "Mounts": [{"Type": "bind", "Source": expected_source, "Destination": "/workspace"}],
                "Config": {"Labels": labels},
                "State": {"Running": self.states.pop(0)},
            }

        def remove_stopped(self, target):
            self.removed.append(target)

    docker = _Docker()
    worker.docker = docker
    waits = []
    worker.waiter = waits.append
    try:
        worker._teardown_containers([{
            "id": container_id, "lane": "r0-r1", "mode": "ephemeral", "name": None,
        }], expected_sha=SHA)
        assert docker.inspected == [container_id, container_id]
        assert docker.removed == [container_id]
        assert waits == [1]
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_result_pass_requires_checkout_event_summary_and_process_agreement(tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'host'\n\n[environments.host]\nmode = 'host'\n",
        encoding="utf-8",
    )
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.job_dir.mkdir(parents=True)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.request = {"repo": "vbpub", "sha": SHA, "lane": "r0-r1", "project": "."}
    worker.repo_root = tmp_path / "repo"
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "collecting",
        "checkout": {"ready": True, "sha": SHA},
        "collection": {"collected_at": "2026-11-27T00:00:00Z"},
    }), encoding="utf-8")
    (worker.job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    summary = "run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log /tmp/lane.log\n"
    (worker.job_dir / "lane.log").write_text(summary, encoding="utf-8")
    event = {
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    try:
        bound = worker._bind_verdict([event], 0, [])
        assert bound["verdict"] == "PASS"
        assert bound["exit_code"] == 0
        result = json.loads((worker.job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert not (worker.job_dir / "result.json").exists()
        assert result["checkout_sha"] == SHA
        assert result["binding"] == {"status": "verified", "reasons": []}

        forged = dict(event, exit_code=1)
        refused = worker._bind_verdict([forged], 0, [])
        assert refused["verdict"] == "ERROR"
        assert refused["exit_code"] == 3
        result = json.loads((worker.job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert not (worker.job_dir / "result.json").exists()
        assert result["binding"]["status"] == "refused"
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("event_text", [
    json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
        "unexpected": "extra",
    }) + "\n",
    '{"api":"fleet-host-agent/1","api":"fleet-host-agent/1",'
    '"job_id":"controller-run-1","event":"lane-verdict","lane":"r0-r1",'
    '"verdict":"PASS","exit_code":0,"lane_exit_code":0}\n',
    json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0,
    }) + "\n",
    json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": [],
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }) + "\n",
])
def test_event_reader_refuses_malformed_missing_extra_and_duplicate_fields(tmp_path, event_text):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    event_path.write_text(event_text, encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        with pytest.raises(AdmissionError, match="Run-Gate event line 1"):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


def test_event_reader_ignores_an_incomplete_tail_while_running_but_refuses_it_at_end(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    complete = json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }) + "\n"
    event_path.write_text(complete + '{"api":"fleet-host-agent/1","event":', encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        assert len(worker._read_events(final=False)) == 1
        with pytest.raises(AdmissionError, match="event line 2 is incomplete"):
            worker._read_events(final=True)
    finally:
        os.close(worker.repo_root_fd)


def test_event_reader_advances_incrementally_and_enforces_the_named_byte_limit(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    event = {
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    first = (json.dumps(event) + "\n").encode()
    event_path.write_bytes(first)
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        assert worker._read_events(final=False) == [event]
        assert worker.event_bytes_read == len(first)
        event["verdict"] = "FAIL"
        event["exit_code"] = 1
        event["lane_exit_code"] = 1
        second = (json.dumps(event) + "\n").encode()
        with event_path.open("ab") as stream:
            stream.write(second)
        assert len(worker._read_events(final=False)) == 2
        assert worker.event_bytes_read == len(first) + len(second)

        monkeypatch.setattr(executor_worker_module, "MAX_EVENT_FILE_BYTES", len(first) + len(second) - 1)
        with pytest.raises(AdmissionError, match="MAX_EVENT_FILE_BYTES"):
            worker._read_events(final=False)
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("damage, message", [
    ("replace", "identity changed"),
    ("shrink", "file shrank"),
])
def test_event_reader_refuses_replaced_or_shrunk_file_after_initial_read(tmp_path, damage, message):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    line = json.dumps({
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }) + "\n"
    event_path.write_text(line, encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        assert len(worker._read_events(final=False)) == 1
        if damage == "replace":
            replacement = event_path.with_name("replacement.jsonl")
            replacement.write_text(line, encoding="utf-8")
            replacement.chmod(0o600)
            replacement.replace(event_path)
        else:
            event_path.write_bytes(b"")
        with pytest.raises(AdmissionError, match=message):
            worker._read_events(final=False)
    finally:
        os.close(worker.repo_root_fd)


def test_event_reader_stops_after_short_read_from_a_truncated_stream(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    event_path.write_text("{}\n", encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    open_event = executor_worker_module.open_beneath
    event_fds = []

    def recording_open(root_fd, relative, *, directory=False):
        fd = open_event(root_fd, relative, directory=directory)
        if relative == worker.event_rel:
            event_fds.append(fd)
        return fd

    monkeypatch.setattr(executor_worker_module, "open_beneath", recording_open)
    real_read = os.read

    def short_read(fd, amount):
        if fd in event_fds:
            return b""
        return real_read(fd, amount)

    monkeypatch.setattr(executor_worker_module.os, "read", short_read)
    try:
        assert worker._read_events(final=False) == []
        assert worker.event_offset == 0
    finally:
        os.close(worker.repo_root_fd)


def test_event_reader_refuses_excess_event_count_by_name(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    event = {
        "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    event_path.write_text((json.dumps(event) + "\n") * 2, encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    monkeypatch.setattr(executor_worker_module, "MAX_EVENT_COUNT", 1)
    try:
        with pytest.raises(AdmissionError, match="MAX_EVENT_COUNT"):
            worker._read_events(final=True)
    finally:
        os.close(worker.repo_root_fd)


def test_event_reader_refuses_oversized_complete_and_incomplete_lines(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / "controller-run-1.jsonl"
    event_path.write_text("x" * 20 + "\n", encoding="utf-8")
    event_path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    monkeypatch.setattr(executor_worker_module, "MAX_EVENT_LINE_BYTES", 16)
    try:
        with pytest.raises(AdmissionError, match="MAX_EVENT_LINE_BYTES"):
            worker._read_events(final=True)
        worker.event_offset = 0
        worker.event_bytes_read = 0
        worker.event_records.clear()
        worker.event_pending.clear()
        worker.event_file_identity = None
        event_path.write_text("x" * 16, encoding="utf-8")
        with pytest.raises(AdmissionError, match="MAX_EVENT_LINE_BYTES"):
            worker._read_events(final=False)
    finally:
        os.close(worker.repo_root_fd)


def test_follow_lane_events_stops_normally_when_event_limit_is_exceeded(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner_process = object()
    stopped = []
    worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "MAX_EVENT_COUNT exceeded"),
    )
    worker._request_worker_stop = lambda process: stopped.append(process)
    worker._follow_lane_events(final=False)
    assert worker.lane_error == "MAX_EVENT_COUNT exceeded"
    assert stopped == [worker.runner_process]
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_lane_event_observations_stop_before_exceeding_their_byte_budget(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(lane="r0-r1", project=".")
    worker._save_state(lane_mode="host")
    worker.runner_process = object()
    worker._container_mode = lambda _lane: ("host", None)
    worker._inspect_container_binding = lambda *_args, **_kwargs: None
    stopped = []
    worker._request_worker_stop = lambda process: stopped.append(process)
    monkeypatch.setattr(executor_worker_module, "MAX_EVENT_OBSERVATIONS_BYTES", 1)
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-started", "lane": "r0-r1",
        "container_id": None, "image_id": None, "adopted": False,
    }
    worker._read_events = lambda **_kwargs: [event]
    worker._follow_lane_events(final=False)
    assert worker.lane_error == "MAX_EVENT_OBSERVATIONS_BYTES exceeded"
    assert stopped == [worker.runner_process]
    assert "lane_event_observations" not in worker._state()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_oversized_state_record_is_permanent_instead_of_a_retry_loop(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    waits = []

    class _RetryReached(Exception):
        pass

    worker._save_state = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.RUNNER_FAILURE, "cannot persist executor state: executor JSON record exceeds 1048576 bytes"),
    )
    worker.waiter = lambda seconds: (waits.append(seconds), (_ for _ in ()).throw(_RetryReached()))[1]
    try:
        with pytest.raises(AdmissionError, match="MAX_STATE_RECORD_BYTES"):
            worker._retry_state_save(lane_event_observations=[])
        assert waits == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("damage, expected", [
    ("broken-config", "run-gate-config-invalid-after-lane"),
    ("assay-symlink", "assay-directory-symlink-after-lane"),
])
def test_lane_config_and_assay_paths_changed_by_lane_fail_closed(tmp_path, damage, expected):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path, _VersionRunner({}))
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host")
    config = checkout / "run-gate.toml"
    config.write_text(
        "[lanes.r0-r1]\nenvironment = 'host'\n\n[environments.host]\nmode = 'host'\n",
        encoding="utf-8",
    )
    if damage == "broken-config":
        config.write_text("[lanes.r0-r1\n", encoding="utf-8")
    else:
        (checkout / ".assay-link-target").mkdir()
        (checkout / ".assay").symlink_to(checkout / ".assay-link-target", target_is_directory=True)
    worker._validate_run_gate_after_run()
    assert worker.lane_error is not None and expected in worker.lane_error
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_final_event_parse_error_is_terminal_error_after_stop_proofs(tmp_path):
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path, _VersionRunner({}))
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(
        lane_mode="host", lane_process_status=0, lane_may_be_live=False,
        checkout={"ready": True, "sha": SHA},
    )
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'host'\n\n[environments.host]\nmode = 'host'\n",
        encoding="utf-8",
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n",
        encoding="utf-8",
    )
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "Run-Gate event line 2 is incomplete or too large")
    )
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._collect = lambda: worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    terminal_writes = []

    def publish(terminal, *, final_state, reason):
        assert (job_dir / "terminal-pending.json").is_file()
        assert not (job_dir / "result.json").exists()
        terminal_writes.append((dict(terminal), final_state, reason))

    worker._publish_terminal = publish
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert terminal_writes[0][0]["verdict"] == "ERROR"
        assert terminal_writes[0][1] == "failed"
        assert any("event line 2 is incomplete" in item for item in terminal_writes[0][0]["binding_reasons"])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_binding_requires_full_id_checkout_mount_and_run_gate_labels(tmp_path):
    container_id = "b" * 64
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'tester'\n\n[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n",
        encoding="utf-8",
    )
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    expected_source = str(repo_root / ".fleetd-worktrees/controller-run-1")
    answer = {
        "Id": container_id,
        "State": {"Running": False},
        "Mounts": [{"Type": "bind", "Source": expected_source, "Destination": "/workspace"}],
        "Config": {"Labels": {
            "run-gate.repo": "vbpub", "run-gate.project": "vbpub", "run-gate.lane": "r0-r1",
            "run-gate.commit": SHA, "run-gate.name-schema": "2",
            "run-gate.started": "2026-11-27T00:00:00Z", "run-gate.job": "controller-run-1",
        }},
    }

    class _Docker:
        def inspect(self, _target):
            return answer

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.request = {"repo": "vbpub", "project": "vbpub", "sha": SHA, "lane": "r0-r1"}
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "running",
        "lane_mode": "ephemeral", "runner_name": None,
    }), encoding="utf-8")
    worker.repo_root = repo_root
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.docker = _Docker()
    try:
        event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
        bound = worker._inspect_container_binding(event, expected_sha=SHA)
        assert bound["checkout_mount"] == expected_source
        assert bound["labels"]["run-gate.job"] == "controller-run-1"

        answer["Mounts"] = [{"Type": "bind", "Source": str(tmp_path / "other"), "Destination": "/workspace"}]
        with pytest.raises(AdmissionError, match="does not mount this job's checkout"):
            worker._inspect_container_binding(event, expected_sha=SHA)
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_exec_binding_checks_persistent_runner_identity_and_checkout_mount(tmp_path):
    container_id = "9" * 64
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path, _VersionRunner({}))
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'runner'\n\n"
        "[environments.runner]\nmode = 'exec'\ncontainer_name = 'persistent-runner'\n",
        encoding="utf-8",
    )
    worker._save_state(lane_mode="exec", runner_name="persistent-runner")
    expected_source = str(worker.repo_root / worker.checkout_rel)
    answer = {
        "Id": container_id,
        "Name": "/persistent-runner",
        "State": {"Running": True},
        "Mounts": [{"Type": "bind", "Source": expected_source, "Destination": "/workspace"}],
    }

    class _Docker:
        def __init__(self):
            self.calls = []

        def inspect(self, target):
            self.calls.append(target)
            return answer

    docker = _Docker()
    worker.docker = docker
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    try:
        binding = worker._inspect_container_binding(event, expected_sha=SHA)
        assert binding["mode"] == "exec" and binding["name"] == "persistent-runner"
        assert docker.calls == [container_id, "persistent-runner"]
        assert worker._container_mode("r0-r1.shard1of2") == ("exec", "persistent-runner")

        answer["Name"] = "/different-runner"
        with pytest.raises(AdmissionError, match="does not match the persistent runner name"):
            worker._inspect_container_binding(event, expected_sha=SHA)
        answer["Name"] = "/persistent-runner"
        answer["Mounts"] = [{"Type": "bind", "Source": str(tmp_path / "other"), "Destination": "/workspace"}]
        with pytest.raises(AdmissionError, match="does not mount this job's checkout"):
            worker._inspect_container_binding(event, expected_sha=SHA)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)

def _pipe_with(data):
    read_fd, write_fd = os.pipe()
    os.write(write_fd, data)
    os.close(write_fd)
    return read_fd


def _seed_archive(member_name="store/value.txt", content=b"seed", member_type=tarfile.REGTYPE):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        member = tarfile.TarInfo(member_name)
        member.type = member_type
        if member_type == tarfile.REGTYPE:
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
        else:
            archive.addfile(member)
    return output.getvalue()


@pytest.mark.parametrize("mode", [
    "prepare", "prepare-event", "write-file", "extract-seed", "remove-tree",
    "archive-artifacts", "archive-store",
])
def test_worker_main_dispatches_every_helper_mode(mode, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    output_fd = -1
    input_fd = -1
    saved_stdin = -1
    try:
        if mode == "prepare":
            args = [mode, "--relative", "made/nested"]
            expected = tmp_path / "made" / "nested"
        elif mode == "prepare-event":
            args = [mode, "--relative", ".fleetd-events/vbpub/job.jsonl"]
            expected = tmp_path / ".fleetd-events" / "vbpub" / "job.jsonl"
        elif mode == "write-file":
            body = b"helper input"
            input_fd = _pipe_with(body)
            saved_stdin = os.dup(0)
            os.dup2(input_fd, 0)
            args = [mode, "--relative", "stage.bin", "--sha256", hashlib.sha256(body).hexdigest(),
                    "--bytes", str(len(body))]
            expected = tmp_path / "stage.bin"
        elif mode == "extract-seed":
            body = _seed_archive("store/value.txt", b"seeded")
            input_fd = _pipe_with(body)
            saved_stdin = os.dup(0)
            os.dup2(input_fd, 0)
            args = [mode, "--relative", "store", "--sha256", hashlib.sha256(body).hexdigest(),
                    "--bytes", str(len(body)), "--max-bytes", "1024"]
            expected = tmp_path / "store" / "value.txt"
        elif mode == "remove-tree":
            expected = tmp_path / "remove-me"
            expected.mkdir()
            (expected / "file").write_text("remove", encoding="utf-8")
            args = [mode, "--relative", "remove-me"]
        elif mode == "archive-artifacts":
            (tmp_path / ".assay").mkdir()
            (tmp_path / ".assay" / "verdict.json").write_text("{}", encoding="utf-8")
            output_fd = os.open(tmp_path / "out.tgz", os.O_CREAT | os.O_RDWR, 0o600)
            args = [mode, "--output-fd", str(output_fd)]
            expected = tmp_path / "out.tgz"
        else:
            (tmp_path / "store").mkdir()
            (tmp_path / "store" / "value").write_text("payload", encoding="utf-8")
            output_fd = os.open(tmp_path / "out.tgz", os.O_CREAT | os.O_RDWR, 0o600)
            args = [mode, "--relative", "store", "--output-fd", str(output_fd)]
            expected = tmp_path / "out.tgz"

        assert worker_main(args) == 0
        if mode == "prepare":
            assert expected.is_dir()
            assert expected.stat().st_mode & 0o777 == 0o755
        elif mode == "prepare-event":
            assert expected.is_file()
            assert expected.stat().st_mode & 0o777 == 0o600
        elif mode == "write-file":
            assert expected.read_bytes() == b"helper input"
        elif mode == "extract-seed":
            assert expected.read_bytes() == b"seeded"
        elif mode == "remove-tree":
            assert not expected.exists()
        else:
            assert os.fstat(output_fd).st_size > 0
            assert capsys.readouterr().out
    finally:
        if saved_stdin >= 0:
            os.dup2(saved_stdin, 0)
            os.close(saved_stdin)
        if input_fd >= 0:
            os.close(input_fd)
        if output_fd >= 0:
            os.close(output_fd)


def test_worker_main_closes_unknown_commands_and_helper_path_errors(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert worker_main(["not-a-mode"]) == int(ExitCode.REFUSAL)
    assert "expected worker or one of" in capsys.readouterr().err
    assert worker_main(["remove-tree", "--relative", "../outside"]) == int(ExitCode.RUNNER_FAILURE)
    assert "fleetd-executor-worker: target file path is unsafe" in capsys.readouterr().err


def test_worker_main_refuses_a_missing_inherited_lock_before_handshake(tmp_path, monkeypatch, capsys):
    policy, _checkout = _policy(tmp_path)
    monkeypatch.setattr(executor_worker_module, "load_agent_policy", lambda _path: policy)
    read_fd, write_fd = os.pipe()
    try:
        result = worker_main([
            "worker", "--state-dir", str(tmp_path / "state"), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", "-1", "--handshake-fd", str(write_fd),
        ])
        assert result == int(ExitCode.RUNNER_FAILURE)
        os.close(write_fd)
        write_fd = -1
        assert os.read(read_fd, 64) == b""
        assert "Bad file descriptor" in capsys.readouterr().err
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        os.close(read_fd)


def test_helper_argv_uses_isolated_import_path_with_hostile_cwd_modules(tmp_path):
    hostile = tmp_path / "hostile"
    hostile.mkdir()
    (hostile / "json.py").write_text("raise RuntimeError('hostile json imported')\n", encoding="utf-8")
    package = hostile / "fleetd"
    package.mkdir()
    (package / "__init__.py").write_text("raise RuntimeError('hostile fleetd imported')\n", encoding="utf-8")
    (package / "executor_worker.py").write_text("raise RuntimeError('hostile helper imported')\n", encoding="utf-8")

    worker = _worker(tmp_path, _VersionRunner({}))
    argv = worker._helper_argv("prepare", "--relative", "isolated")
    try:
        answer = subprocess.run(argv, cwd=hostile, capture_output=True, check=False)
    finally:
        os.close(worker.repo_root_fd)

    assert answer.returncode == 0, answer.stderr.decode("utf-8", "replace")
    assert (hostile / "isolated").is_dir()
    assert "-I" in argv and "-P" in argv


def test_verified_bundle_copy_checks_length_digest_and_removes_partial(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "checkout").mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    source = b"verified bundle"
    source_fd = _pipe_with(source)
    try:
        _write_stdin_file(root_fd, "checkout/in.bundle", source_fd, hashlib.sha256(source).hexdigest(), len(source))
    finally:
        os.close(source_fd)
    assert (root / "checkout" / "in.bundle").read_bytes() == source

    source_fd = _pipe_with(b"changed")
    try:
        with pytest.raises(ValueError, match="digest or size changed"):
            _write_stdin_file(root_fd, "checkout/partial", source_fd, hashlib.sha256(source).hexdigest(), len(source))
    finally:
        os.close(source_fd)
        os.close(root_fd)
    assert not (root / "checkout" / "partial").exists()


def test_seed_unpack_verifies_archive_and_replaces_only_target_tree(tmp_path):
    root = tmp_path / "checkout"
    target = root / "store"
    target.mkdir(parents=True)
    (target / "stale").write_text("old", encoding="utf-8")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    archive = _seed_archive()
    input_fd = _pipe_with(archive)
    try:
        _extract_seed(root_fd, input_fd, "store", hashlib.sha256(archive).hexdigest(), len(archive), 100)
    finally:
        os.close(input_fd)
    assert (target / "value.txt").read_bytes() == b"seed"
    assert not (target / "stale").exists()

    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "other").symlink_to(outside, target_is_directory=True)
    escaped = _seed_archive("store/../outside/value.txt")
    input_fd = _pipe_with(escaped)
    try:
        with pytest.raises(ValueError, match="member-outside-path"):
            _extract_seed(root_fd, input_fd, "store", hashlib.sha256(escaped).hexdigest(), len(escaped), 100)
    finally:
        os.close(input_fd)
        os.close(root_fd)
    assert list(outside.iterdir()) == []


def test_seed_unpack_refuses_special_members_bad_digest_and_unsafe_target(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    symlink_archive = _seed_archive("store/link", member_type=tarfile.SYMTYPE)
    input_fd = _pipe_with(symlink_archive)
    try:
        with pytest.raises(ValueError, match="special-member"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(symlink_archive).hexdigest(),
                len(symlink_archive), 100,
            )
    finally:
        os.close(input_fd)

    input_fd = _pipe_with(b"not the archive")
    try:
        with pytest.raises(ValueError, match="checksum"):
            _extract_seed(root_fd, input_fd, "store", "0" * 64, 15, 100)
    finally:
        os.close(input_fd)

    input_fd = _pipe_with(symlink_archive)
    try:
        with pytest.raises(ValueError, match="unsafe-target"):
            _extract_seed(
                root_fd, input_fd, ".git/store", hashlib.sha256(symlink_archive).hexdigest(),
                len(symlink_archive), 100,
            )
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_seed_unpack_refuses_size_duplicate_file_target_and_symlink_target(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)

    def reject(body, fragment, *, target="store", expected_size=None, max_bytes=1024):
        input_fd = _pipe_with(body)
        try:
            with pytest.raises(ValueError, match=fragment):
                _extract_seed(
                    root_fd, input_fd, target, hashlib.sha256(body).hexdigest(),
                    len(body) if expected_size is None else expected_size, max_bytes,
                )
        finally:
            os.close(input_fd)

    try:
        body = _seed_archive("store/value", b"value")
        reject(body, "size", expected_size=len(body) + 1)
        reject(body, "too-large", max_bytes=4)

        duplicate = io.BytesIO()
        with tarfile.open(fileobj=duplicate, mode="w:gz") as archive:
            for contents in (b"first", b"second"):
                member = tarfile.TarInfo("store/value")
                member.size = len(contents)
                archive.addfile(member, io.BytesIO(contents))
        reject(duplicate.getvalue(), "duplicate-member")

        file_at_target = _seed_archive("store", b"not a directory")
        reject(file_at_target, "target-is-not-directory")

        outside = tmp_path / "outside"
        outside.mkdir()
        (root / "store").symlink_to(outside, target_is_directory=True)
        reject(body, "unsafe-existing-target")
        assert list(outside.iterdir()) == []
    finally:
        os.close(root_fd)


def test_seed_unpack_enforces_uncompressed_limit_and_preserves_named_tree_errors(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    archive = _seed_archive(content=b"payload")
    monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 2)
    input_fd = _pipe_with(archive)
    try:
        with pytest.raises(ValueError, match="MAX_ARCHIVE_UNCOMPRESSED_BYTES"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(archive).hexdigest(), len(archive), 100,
            )
    finally:
        os.close(input_fd)

    monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 512 * 1024 * 1024)
    monkeypatch.setattr(
        executor_worker_module, "_mkdir_beneath",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("MAX_TREE_DEPTH exceeded (1)")),
    )
    input_fd = _pipe_with(archive)
    try:
        with pytest.raises(ValueError, match="STORE-SEED-FAILED store MAX_TREE_DEPTH"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(archive).hexdigest(), len(archive), 100,
            )
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_beneath_directory_helpers_refuse_unsafe_paths_and_remove_without_following_links(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for relative in ("/absolute", "a/../b", "a\\b"):
            with pytest.raises(ValueError):
                executor_worker_module._mkdir_beneath(root_fd, relative)
        for relative in ("/absolute", "../outside", "a\\b"):
            with pytest.raises(ValueError):
                executor_worker_module._open_parent(root_fd, relative)

        for _ in range(2):
            nested_fd = executor_worker_module._mkdir_beneath(root_fd, "made/nested")
            os.close(nested_fd)
        parent_fd, leaf = executor_worker_module._open_parent(root_fd, "leaf")
        assert leaf == "leaf"
        os.close(parent_fd)

        (root / "tree" / "nested").mkdir(parents=True)
        (root / "tree" / "nested" / "file").write_text("payload", encoding="utf-8")
        outside = tmp_path / "outside-file"
        outside.write_text("keep", encoding="utf-8")
        (root / "link").symlink_to(outside)
        executor_worker_module._remove_tree_beneath(root_fd, "missing")
        executor_worker_module._remove_tree_beneath(root_fd, "tree")
        executor_worker_module._remove_tree_beneath(root_fd, "link")
        assert not (root / "tree").exists()
        assert not (root / "link").exists()
        assert outside.read_text(encoding="utf-8") == "keep"
    finally:
        os.close(root_fd)


def test_seed_upload_requires_matching_content_object_and_sha256_sidecar(tmp_path):
    from fleetd.executor_worker import HostJobWorker

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.state_dir.mkdir()
    worker.group = "controller"
    upload_root = worker.state_dir / "uploads" / worker.group
    upload_root.mkdir(parents=True)
    archive = b"seed archive bytes"
    archive_digest = hashlib.sha256(archive).hexdigest()

    def publish(name, content):
        digest = hashlib.sha256(content).hexdigest()
        object_dir = upload_root / name
        object_dir.mkdir()
        (object_dir / digest).write_bytes(content)
        return object_dir / digest

    publish("assay-seed-0.tgz", archive)
    sidecar = publish("assay-seed-0.tgz.sha256", f"{archive_digest}  assay-seed-0.tgz\n".encode())
    try:
        assert worker._find_seed_upload(archive_digest, len(archive)) == "assay-seed-0.tgz"
        sidecar.unlink()
        assert worker._find_seed_upload(archive_digest, len(archive)) is None
    finally:
        os.close(worker.repo_root_fd)


def test_subprocess_runner_adapters_use_bounded_commands_and_unbounded_lane(tmp_path):
    class _Process:
        def __init__(self, responses, *, broken=False):
            self.responses = list(responses)
            self.returncode = 7
            self.stdin = None
            self.communicate_calls = []

        def communicate(self, timeout=None):
            self.communicate_calls.append(timeout)
            answer = self.responses.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return answer

    calls = []
    current = []
    query_calls = []

    def popen(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return current.pop(0)

    def bounded(argv, timeout_s, **kwargs):
        query_calls.append((list(argv), timeout_s, kwargs))
        if argv[0].startswith("timeout"):
            raise subprocess.TimeoutExpired(argv, timeout_s)
        return subprocess.CompletedProcess(argv, 7, b"bounded-out", b"bounded-err")

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1002, (1002, 44)), popen=popen, bounded_runner=bounded,
    )
    cwd_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(tmp_path / "output", os.O_CREAT | os.O_RDWR, 0o600)
    source_fd = _pipe_with(b"streamed input")
    try:
        assert runner.run(
            ["cmd"], cwd_fd=cwd_fd, env={"A": "B"}, timeout=3,
        ) == CommandResult(7, b"bounded-out", b"bounded-err")
        assert query_calls[-1][1] == 3
        assert query_calls[-1][2]["pass_fds"] == (cwd_fd,)
        assert query_calls[-1][2]["output_limit"] == executor_worker_module.MAX_RUNNER_QUERY_OUTPUT_BYTES

        with pytest.raises(AdmissionError, match="runner query failed"):
            runner.run(["timeout-query"], cwd_fd=cwd_fd, env={}, timeout=1)

        assert runner.run_with_input(
            ["cmd"], cwd_fd=cwd_fd, env={}, source_fd=source_fd,
            timeout=5,
        ) == CommandResult(7, b"bounded-out", b"bounded-err")
        assert query_calls[-1][1] == 5
        assert query_calls[-1][2]["stdin"] == source_fd
        assert query_calls[-1][2]["pass_fds"] == (cwd_fd, source_fd)

        assert runner.run_to_fd(
            ["archive"], cwd_fd=cwd_fd, env={}, output_fd=output_fd,
        ) == CommandResult(7, b"bounded-out", b"bounded-err")
        assert query_calls[-1][1] is None
        assert query_calls[-1][2]["pass_fds"] == (cwd_fd, output_fd)
        assert query_calls[-1][2]["output_limit"] == executor_worker_module.MAX_RUNNER_QUERY_OUTPUT_BYTES

        started = _Process([])
        current.append(started)
        assert runner.start(["lane"], cwd_fd=cwd_fd, env={}, output_fd=output_fd) is started
        assert calls[-1][1]["start_new_session"] is True
    finally:
        if source_fd >= 0:
            os.close(source_fd)
        os.close(output_fd)
        os.close(cwd_fd)


def test_subprocess_runner_queries_use_the_shared_bounded_collector(tmp_path):
    calls = []

    def bounded(argv, timeout_s, **kwargs):
        calls.append((list(argv), timeout_s, kwargs))
        return subprocess.CompletedProcess(argv, 0, b"bounded output", b"")

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1002, (1002,)), bounded_runner=bounded,
    )
    cwd_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    input_path = tmp_path / "input"
    input_path.write_bytes(b"source payload")
    source_fd = os.open(input_path, os.O_RDONLY)
    try:
        result = runner.run(["git", "status"], cwd_fd=cwd_fd, env={"PATH": "/trusted"}, timeout=4)
        assert result == CommandResult(0, b"bounded output", b"")
        assert calls[0][0] == ["git", "status"]
        assert calls[0][1] == 4
        assert calls[0][2]["cwd"] == "/"
        assert calls[0][2]["environment"] == {"PATH": "/trusted"}
        assert calls[0][2]["stdin"] == subprocess.DEVNULL
        assert calls[0][2]["pass_fds"] == (cwd_fd,)
        assert calls[0][2]["output_limit"] == executor_worker_module.MAX_RUNNER_QUERY_OUTPUT_BYTES

        runner.run_with_input(
            ["fleetd-helper", "extract-seed"], cwd_fd=cwd_fd,
            env={"PATH": "/trusted"}, source_fd=source_fd,
        )
        assert calls[1][1] is None
        assert calls[1][2]["stdin"] == source_fd
        assert calls[1][2]["pass_fds"] == (cwd_fd, source_fd)
    finally:
        os.close(source_fd)
        os.close(cwd_fd)


def test_worker_separates_unbounded_commands_from_policy_timed_queries(tmp_path):
    calls = []

    class _Runner:
        def run(self, argv, **kwargs):
            calls.append((list(argv), kwargs))
            return CommandResult(0, b"ok", b"")

    worker = _worker(tmp_path, _Runner())
    try:
        assert worker._run(["git", "rev-parse", "HEAD"]).stdout == b"ok"
        assert calls[0][1]["timeout"] is None
        assert worker._run_query(["git", "cat-file", "-e", "HEAD^{commit}"]).stdout == b"ok"
        assert calls[1][1]["timeout"] == worker.policy.query_timeout_s
    finally:
        os.close(worker.repo_root_fd)


def test_docker_client_covers_inspection_passwd_query_and_remove_refusals():
    container_id = "d" * 64

    def client_with(result):
        return DockerClient(
            2, run=lambda _argv, **_kwargs: result, cgroup_parent="test-gates.slice",
            unit_loaded=lambda _unit: True,
        )

    with pytest.raises(AdmissionError, match="Docker query failed"):
        DockerClient(2, run=lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("offline"))).image("img")
    with pytest.raises(AdmissionError, match="not present"):
        client_with(subprocess.CompletedProcess([], 1, b"", b"missing")).image("img")
    for output in (b"not-json", b"[]", b"[1]"):
        with pytest.raises(AdmissionError, match="image inspection"):
            client_with(subprocess.CompletedProcess([], 0, output, b"")).image("img")
    with pytest.raises(AdmissionError, match="unreadable image"):
        client_with(subprocess.CompletedProcess([], 0, b"\xff", b"")).image("img")
    assert client_with(subprocess.CompletedProcess([], 0, b'[{"Id":"image"}]', b"")).image("img")["Id"] == "image"

    with pytest.raises(AdmissionError, match="no passwd entry"):
        client_with(subprocess.CompletedProcess([], 1, b"", b"")).check_passwd("img", "1001", "job")
    for passwd in (b"bad", b"x:x:uid:gid:x:x:x\n", b"x:x:1002:1001:x:x:x\n"):
        with pytest.raises(AdmissionError, match="passwd"):
            client_with(subprocess.CompletedProcess([], 0, passwd, b"")).check_passwd(
                "img", "1001", "job", expected_gid=1001,
            )
    client_with(subprocess.CompletedProcess([], 0, b"x:x:1001:1001:x:x:x\n", b"")).check_passwd(
        "img", "1001", "a job", expected_gid=1001,
    )

    with pytest.raises(AdmissionError, match="inspect.*failed"):
        client_with(subprocess.CompletedProcess([], 1, b"", b"permission denied")).inspect(container_id)
    for output in (b"broken", b"[]", b"[null]"):
        with pytest.raises(AdmissionError, match="inspect"):
            client_with(subprocess.CompletedProcess([], 0, output, b"")).inspect(container_id)
    assert client_with(subprocess.CompletedProcess([], 0, b'[{"Id":"' + container_id.encode() + b'"}]', b"")).inspect(container_id)
    with pytest.raises(AdmissionError, match="full Docker id"):
        client_with(subprocess.CompletedProcess([], 0, b"", b"")).remove_stopped("short")
    with pytest.raises(AdmissionError, match="could not remove"):
        client_with(subprocess.CompletedProcess([], 1, b"", b"still running")).remove_stopped(container_id)
    client_with(subprocess.CompletedProcess([], 0, b"", b"")).remove_stopped(container_id)

    docker = client_with(subprocess.CompletedProcess([], 0, f"{container_id}\n".encode(), b""))
    with pytest.raises(AdmissionError, match="safe job id"):
        docker.job_containers("../unsafe")
    with pytest.raises(AdmissionError, match="query failed"):
        client_with(subprocess.CompletedProcess([], 1, b"", b"denied")).job_containers("safe-job")
    for output, reason in ((b"\xff", "non-ASCII"), (b"short\n", "non-full"),
                           (f"{container_id}\n{container_id}\n".encode(), "duplicate")):
        with pytest.raises(AdmissionError, match=reason):
            client_with(subprocess.CompletedProcess([], 0, output, b"")).job_containers("safe-job")


def test_docker_job_container_query_ignores_blank_lines():
    container_id = "e" * 64
    docker = DockerClient(
        3,
        run=lambda argv, **_kwargs: subprocess.CompletedProcess(
            argv, 0, f"\n  {container_id}  \n\n".encode(), b"",
        ),
    )
    assert docker.job_containers("safe-job") == (container_id,)


def test_copy_seed_refs_ignores_unavailable_or_unreadable_tag_listing(tmp_path):
    class _Commands:
        def __init__(self, listing):
            self.listing = listing
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            return self.listing

    for listing in (
        CommandResult(1, b"", b"unavailable"),
        CommandResult(0, b"\xff", b""),
    ):
        scenario = tmp_path / str(len(listing.stdout)) / str(listing.returncode)
        scenario.mkdir(parents=True)
        worker, _runner, _job_dir, _checkout = _ready_worker(scenario)
        commands = _Commands(listing)
        worker.runner = commands
        try:
            worker._copy_seed_refs("seed")
            assert len(commands.calls) == 1
        finally:
            for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
                if fd >= 0:
                    os.close(fd)


def test_copy_seed_refs_filters_untrusted_tags_and_records_failed_fetch(tmp_path):
    class _Commands:
        def __init__(self):
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            if "for-each-ref" in argv:
                return CommandResult(
                    0,
                    b"refs/heads/main\nrefs/tags/not-a-release\nrefs/tags/fleetd-v1.0\n",
                    b"",
                )
            return CommandResult(1, b"", b"fetch failed")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    commands = _Commands()
    worker.runner = commands
    try:
        worker._copy_seed_refs("seed")
        assert len(commands.calls) == 2
        assert commands.calls[1][-1] == "+refs/tags/fleetd-v1.0:refs/tags/fleetd-v1.0"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("marker", ["MAX_TREE_ENTRIES", "MAX_DIRECTORY_ENTRIES", "MAX_TREE_DEPTH"])
def test_archive_store_propagates_permanent_tree_limits(tmp_path, monkeypatch, marker):
    root = tmp_path / "store-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(root / "store.tgz", os.O_CREAT | os.O_RDWR, 0o600)
    monkeypatch.setattr(
        executor_worker_module, "_tree_entries",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError(f"{marker} exceeded (1)")),
    )
    try:
        with pytest.raises(OSError, match=marker):
            executor_worker_module._archive_store(root_fd, output_fd, ["store"])
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_archive_store_does_not_hide_permanent_pack_limit_errors(tmp_path, monkeypatch):
    root = tmp_path / "store-root"
    root.mkdir()
    (root / "store").mkdir()
    (root / "store" / "value").write_bytes(b"data")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(root / "store.tgz", os.O_CREAT | os.O_RDWR, 0o600)
    monkeypatch.setattr(
        executor_worker_module, "_write_archive",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("MAX_TREE_ENTRIES exceeded (1)")),
    )
    try:
        with pytest.raises(OSError, match="MAX_TREE_ENTRIES"):
            executor_worker_module._archive_store(root_fd, output_fd, ["store"])
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_prerequisite_docker_run_uses_a_loaded_host_gate_tier():
    calls = []
    loaded_units = []

    def run(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, b"runner:x:1001:1002:x:x:x\n", b"")

    def unit_loaded(unit):
        loaded_units.append(unit)
        return unit == "dev-gates.slice"

    docker = DockerClient(
        3, run=run, cgroup_parent="dev-gates.slice", unit_loaded=unit_loaded,
    )
    docker.check_passwd("tester:local", "1001", "job-1", expected_gid=1002)
    assert loaded_units == ["dev-gates.slice"]
    assert calls[0][0][0:3] == [
        "/usr/bin/docker", "--host", "unix:///var/run/docker.sock",
    ]
    run_index = calls[0][0].index("run")
    assert calls[0][0][run_index + 1:run_index + 8] == [
        "--rm", "--pull=never", "--network", "none", "--cgroup-parent", "dev-gates.slice", "--name",
    ]


@pytest.mark.parametrize(
    ("cgroup_parent", "loaded", "reason"),
    [
        (None, True, "CGROUP_PARENT_DEV_GATES"),
        ("dev-gates.slice", False, "CGROUP_PARENT_DEV_GATES.*loaded"),
        ("--help", True, "CGROUP_PARENT_DEV_GATES.*valid"),
    ],
)
def test_prerequisite_docker_run_refuses_missing_invalid_or_unloaded_host_tier(
    cgroup_parent, loaded, reason,
):
    calls = []
    docker = DockerClient(
        3,
        run=lambda argv, **kwargs: calls.append((argv, kwargs)),
        cgroup_parent=cgroup_parent,
        unit_loaded=lambda _unit: loaded,
    )
    with pytest.raises(AdmissionError, match=reason):
        docker.check_passwd("tester:local", "1001", "job-1")
    assert calls == []


def test_systemd_gate_tier_query_uses_the_shared_bounded_runner(monkeypatch):
    bounded_calls = []
    docker_calls = []

    def bounded(argv, timeout_s, **kwargs):
        bounded_calls.append((list(argv), timeout_s, kwargs))
        return subprocess.CompletedProcess(argv, 0, b"loaded\n", b"")

    def docker_run(argv, **kwargs):
        docker_calls.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, b"runner:x:1001:1002:x:x:x\n", b"")

    monkeypatch.setattr(executor_worker_module, "run_bounded_command", bounded)
    docker = DockerClient(3, run=docker_run, cgroup_parent="dev-gates.slice")
    docker.check_passwd("tester:local", "1001", "job-1")
    assert bounded_calls[0][0] == [
        "/usr/bin/systemctl", "show", "--property=LoadState", "--value", "dev-gates.slice",
    ]
    assert bounded_calls[0][1] == 3
    assert bounded_calls[0][2]["cwd"] == "/"
    assert bounded_calls[0][2]["environment"] == {
        "PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C",
    }
    assert docker_calls


@pytest.mark.parametrize(
    "answer",
    [
        subprocess.CompletedProcess([], 1, b"loaded\n", b"not found"),
        subprocess.CompletedProcess([], 0, b"\xff", b""),
    ],
)
def test_systemd_gate_tier_query_refuses_nonloaded_or_unreadable_answers(monkeypatch, answer):
    docker_calls = []
    monkeypatch.setattr(
        executor_worker_module, "run_bounded_command",
        lambda argv, _timeout, **_kwargs: subprocess.CompletedProcess(
            argv, answer.returncode, answer.stdout, answer.stderr,
        ),
    )
    docker = DockerClient(
        3,
        run=lambda argv, **kwargs: docker_calls.append((argv, kwargs)),
        cgroup_parent="dev-gates.slice",
    )
    with pytest.raises(AdmissionError, match="CGROUP_PARENT_DEV_GATES.*loaded"):
        docker.check_passwd("tester:local", "1001", "job-1")
    assert docker_calls == []


def test_systemd_gate_tier_query_failure_is_a_named_refusal():
    docker = DockerClient(
        3, run=lambda *_args, **_kwargs: None, cgroup_parent="dev-gates.slice",
        unit_loaded=lambda _unit: (_ for _ in ()).throw(OSError("systemctl unavailable")),
    )
    with pytest.raises(AdmissionError, match="CGROUP_PARENT_DEV_GATES could not verify.*systemctl unavailable"):
        docker.check_passwd("tester:local", "1001", "job-1")


def test_worker_takes_prerequisite_gate_tier_from_host_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CGROUP_PARENT_DEV_GATES", "dev-gates.slice")
    worker = _worker(
        tmp_path, _VersionRunner({}), gate_cgroup_parent=None,
        gate_unit_loaded=lambda _unit: True,
    )
    worker.request = {"env": {"CGROUP_PARENT_DEV_GATES": "repository.slice"}}
    try:
        assert worker.docker.cgroup_parent == "dev-gates.slice"
    finally:
        os.close(worker.repo_root_fd)


def test_ephemeral_lane_environment_uses_host_gate_tier_and_rejects_request_override(tmp_path):
    worker = _worker(
        tmp_path, _VersionRunner({}), gate_cgroup_parent="dev-gates.slice",
        gate_unit_loaded=lambda _unit: True,
    )
    worker.request = {"env": {}}
    try:
        environment = worker._lane_runner_environment("ephemeral", {"image": "tester:local"})
        assert environment["CGROUP_PARENT_DEV_GATES"] == "dev-gates.slice"
        assert environment["RUN_GATE_TESTER_UNIFIED_IMAGE"] == "tester:local"
        worker.policy.env_values["CGROUP_PARENT_DEV_GATES"] = frozenset({"repository.slice"})
        with pytest.raises(AdmissionError, match="agent.toml.env_values.CGROUP_PARENT_DEV_GATES"):
            worker._lane_runner_environment("ephemeral", {"image": "tester:local"})
        worker.policy.env_values.pop("CGROUP_PARENT_DEV_GATES")
        worker.request = {"env": {"CGROUP_PARENT_DEV_GATES": "repository.slice"}}
        with pytest.raises(AdmissionError, match="request env CGROUP_PARENT_DEV_GATES"):
            worker._lane_runner_environment("ephemeral", {"image": "tester:local"})
    finally:
        os.close(worker.repo_root_fd)


def test_archive_filesystem_and_config_helpers_cover_safe_and_refusal_paths(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert executor_worker_module._tree_entries(root_fd, "absent", reject_special=True) == ([], "absent")
        (root / ".assay").mkdir()
        (root / ".assay" / "verdict.json").write_text("{}", encoding="utf-8")
        (root / ".assay" / "other.txt").write_text("skip", encoding="utf-8")
        (root / ".assay" / "big.log").write_bytes(b"z" * executor_worker_module._ARTIFACT_MAX_BYTES)
        (root / ".assay" / "nested").mkdir()
        (root / ".assay" / "nested" / "progress-one.jsonl").write_text("{}\n", encoding="utf-8")
        assert executor_worker_module._artifact_filename("verdict.json")
        assert executor_worker_module._artifact_filename("x-progress.jsonl")
        assert executor_worker_module._artifact_filename("coverage-data.json")
        assert executor_worker_module._artifact_filename("lane.log")
        assert executor_worker_module._artifact_filename("junit.xml")
        assert not executor_worker_module._artifact_filename("other.txt")

        entries, reason = executor_worker_module._tree_entries(root_fd, ".assay", reject_special=True)
        assert reason is None and any(path.endswith("verdict.json") for path, _directory, _size in entries)
        os.symlink("verdict.json", root / ".assay" / "link")
        assert executor_worker_module._tree_entries(root_fd, ".assay", reject_special=True) == ([], "symlink")
        tolerant, tolerant_reason = executor_worker_module._tree_entries(root_fd, ".assay", reject_special=False)
        assert tolerant_reason is None and not any(path.endswith("/link") for path, _d, _s in tolerant)

        artifact_fd = os.open(root / "artifacts.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            details = executor_worker_module._archive_artifacts(root_fd, artifact_fd)
            assert details["files"] == 2
            assert executor_worker_module._verify_archive_fd(artifact_fd, kind="artifacts") > 0
        finally:
            os.close(artifact_fd)

        (root / "store").mkdir()
        (root / "store" / "value").write_bytes(b"payload")
        (root / "store-with-link").mkdir()
        (root / "store-with-link" / "link").symlink_to(root / "store" / "value")
        monkeypatch.setattr(executor_worker_module, "_STORE_MAX_BYTES", 5)
        store_fd = os.open(root / "store.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            collected = executor_worker_module._archive_store(
                root_fd, store_fd, ["../bad", "missing", "store-with-link", "store"],
            )
            assert collected["status"] == "none"
            assert [item["reason"] for item in collected["stores"]] == ["invalid-path", None, "symlink", "7"]
            assert executor_worker_module._verify_archive_fd(store_fd, kind="store", store_path=["store"]) > 0
        finally:
            os.close(store_fd)

        monkeypatch.setattr(executor_worker_module, "_write_archive", lambda *_args: (_ for _ in ()).throw(tarfile.TarError("bad pack")))
        monkeypatch.setattr(executor_worker_module, "_STORE_MAX_BYTES", 100)
        failed_fd = os.open(root / "failed.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            failed = executor_worker_module._archive_store(root_fd, failed_fd, ["store"])
            assert failed["status"] == "failed" and failed["stores"][0]["reason"] == "pack-failed"
        finally:
            os.close(failed_fd)
    finally:
        os.close(root_fd)

    with pytest.raises(AdmissionError, match="not a regular file"):
        directory_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            executor_worker_module._verify_archive_fd(directory_fd, kind="artifacts")
        finally:
            os.close(directory_fd)


    with pytest.raises(AdmissionError, match="unreadable"):
        corrupt = os.open(tmp_path / "corrupt.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        os.write(corrupt, b"not tar")
        try:
            executor_worker_module._verify_archive_fd(corrupt, kind="store", store_path="store")
        finally:
            os.close(corrupt)

    config_root = tmp_path / "config"
    config_root.mkdir()
    config_fd = os.open(config_root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert executor_worker_module._parse_toml_fd(config_fd, "missing.toml") is None
        (config_root / "run-gate.root.toml").write_text(
            "[lanes.shared]\nenvironment='base'\n[environments.base]\nmode='host'\nvalue=1\n",
            encoding="utf-8",
        )
        (config_root / "project").mkdir()
        (config_root / "project" / "run-gate.toml").write_text(
            "[lanes.shared]\nenvironment='project'\n[environments.project]\nmode='ephemeral'\nvalue=2\n",
            encoding="utf-8",
        )
        lane, env = executor_worker_module._lane_environment(config_fd, "project", "shared")
        assert lane["environment"] == "project" and env == {"mode": "ephemeral", "value": 2}
        lane, env = executor_worker_module._lane_environment(config_fd, ".", "shared")
        assert env["mode"] == "host"
        with pytest.raises(AdmissionError, match="not declared"):
            executor_worker_module._lane_environment(config_fd, ".", "missing")
        (config_root / "run-gate.toml").write_text("[lanes.bad]\nenvironment=''\n", encoding="utf-8")
        with pytest.raises(AdmissionError, match="no environment"):
            executor_worker_module._lane_environment(config_fd, ".", "bad")
        (config_root / "run-gate.toml").write_text(
            "[lanes.bad]\nenvironment='bad'\n[environments.bad]\nmode='none'\n", encoding="utf-8",
        )
        with pytest.raises(AdmissionError, match="no valid mode"):
            executor_worker_module._lane_environment(config_fd, ".", "bad")
        assert executor_worker_module._exec_container_name(config_fd, "host", {"container_name": "runner"}) == "runner"
        (config_root / "ciu.global.toml").write_text(
            "[deploy]\nproject_name='project'\nenvironment_tag='dev'\n", encoding="utf-8",
        )
        assert executor_worker_module._exec_container_name(config_fd, "gate", {}) == "project-dev-gate"
        (config_root / "ciu.global.toml").write_text("[deploy]\nnetwork_name='net-network'\n", encoding="utf-8")
        assert executor_worker_module._exec_container_name(config_fd, "gate", {}) == "net-gate"
        (config_root / "ciu.global.toml").write_text("[deploy]\n", encoding="utf-8")
        with pytest.raises(AdmissionError, match="no persistent runner"):
            executor_worker_module._exec_container_name(config_fd, "gate", {})
        (config_root / "bad.toml").write_text("not = [valid", encoding="utf-8")
        with pytest.raises(AdmissionError, match="unreadable"):
            executor_worker_module._parse_toml_fd(config_fd, "bad.toml")
        (config_root / "symlink.toml").symlink_to(config_root / "bad.toml")
        with pytest.raises(AdmissionError, match="unsafe"):
            executor_worker_module._parse_toml_fd(config_fd, "symlink.toml")
    finally:
        os.close(config_fd)


def test_bounded_directory_listing_refuses_an_entry_overflow(tmp_path, monkeypatch):
    root = tmp_path / "many"
    root.mkdir()
    (root / "one").touch()
    (root / "two").touch()
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(executor_worker_module, "MAX_DIRECTORY_ENTRIES", 1)
    try:
        with pytest.raises(OSError, match="MAX_DIRECTORY_ENTRIES"):
            executor_worker_module._bounded_directory_entries(fd)
    finally:
        os.close(fd)


def test_tree_entries_refuse_an_entry_overflow_by_name(tmp_path, monkeypatch):
    root = tmp_path / "tree"
    root.mkdir()
    (root / "data").mkdir()
    (root / "data" / "one").touch()
    (root / "data" / "two").touch()
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(executor_worker_module, "MAX_TREE_ENTRIES", 2)
    try:
        with pytest.raises(OSError, match="MAX_TREE_ENTRIES"):
            executor_worker_module._tree_entries(fd, "data", reject_special=True)
    finally:
        os.close(fd)


def test_archive_verifier_refuses_excess_members_and_uncompressed_bytes(tmp_path, monkeypatch):
    archive_path = tmp_path / "many.tgz"
    with tarfile.open(archive_path, "w:gz") as archive:
        for name, body in (("store/one", b"a"), ("store/two", b"bb")):
            member = tarfile.TarInfo(name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    fd = os.open(archive_path, os.O_RDONLY)
    try:
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_MEMBERS", 1)
        with pytest.raises(AdmissionError, match="MAX_ARCHIVE_MEMBERS"):
            executor_worker_module._verify_archive_fd(fd, kind="store", store_path="store")
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_MEMBERS", 8)
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 2)
        with pytest.raises(AdmissionError, match="MAX_ARCHIVE_UNCOMPRESSED_BYTES"):
            executor_worker_module._verify_archive_fd(fd, kind="store", store_path="store")
    finally:
        os.close(fd)


def test_seed_unpacker_refuses_archive_member_overflow_before_creating_target(tmp_path, monkeypatch):
    archive_path = tmp_path / "seed.tgz"
    with tarfile.open(archive_path, "w:gz") as archive:
        for name, body in (("store/one", b"a"), ("store/two", b"b")):
            member = tarfile.TarInfo(name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    root = tmp_path / "root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    archive_fd = os.open(archive_path, os.O_RDONLY)
    monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_MEMBERS", 1)
    try:
        content = archive_path.read_bytes()
        with pytest.raises(ValueError, match="MAX_ARCHIVE_MEMBERS"):
            _extract_seed(
                root_fd, archive_fd, "store", hashlib.sha256(content).hexdigest(), len(content), 100,
            )
        assert not (root / "store").exists()
    finally:
        os.close(archive_fd)
        os.close(root_fd)


def test_archive_helpers_bound_combined_tree_entries_and_store_path_count(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    for name in (".assay", ".run-gate", "one", "two"):
        (root / name).mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(root / "output.tgz", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        monkeypatch.setattr(executor_worker_module, "MAX_TREE_ENTRIES", 1)
        with pytest.raises(OSError, match="MAX_TREE_ENTRIES"):
            executor_worker_module._archive_artifacts(root_fd, output_fd)
        with pytest.raises(OSError, match="MAX_TREE_ENTRIES"):
            executor_worker_module._archive_store(root_fd, output_fd, ["one", "two"])
        monkeypatch.setattr(executor_worker_module, "MAX_STORE_PATHS", 1)
        with pytest.raises(OSError, match="MAX_STORE_PATHS"):
            executor_worker_module._archive_store(root_fd, output_fd, ["one", "two"])
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_tree_removal_bounds_total_entries_and_depth(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    tree = root / "tree"
    tree.mkdir()
    (tree / "nested").mkdir()
    (tree / "nested" / "inside").touch()
    (tree / "one").touch()
    (tree / "two").touch()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(executor_worker_module, "MAX_TREE_ENTRIES", 2)
    try:
        with pytest.raises(OSError, match="MAX_TREE_ENTRIES"):
            executor_worker_module._remove_tree_beneath(root_fd, "tree")
        monkeypatch.setattr(executor_worker_module, "MAX_TREE_ENTRIES", 100)
        monkeypatch.setattr(executor_worker_module, "MAX_TREE_DEPTH", 0)
        with pytest.raises(OSError, match="MAX_TREE_DEPTH"):
            executor_worker_module._tree_entries(root_fd, "tree", reject_special=True)
    finally:
        os.close(root_fd)


def test_tree_removal_refuses_to_descend_at_the_depth_ceiling(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "child").mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(OSError, match="MAX_TREE_DEPTH"):
            executor_worker_module._remove_tree_at(
                root_fd, "child", depth=executor_worker_module.MAX_TREE_DEPTH,
            )
    finally:
        os.close(root_fd)


def test_archive_writer_and_verifier_enforce_named_file_and_uncompressed_caps(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "value").write_bytes(b"payload")
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(root / "output.tgz", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_MEMBERS", 1)
        with pytest.raises(OSError, match="MAX_ARCHIVE_MEMBERS"):
            executor_worker_module._write_archive(root_fd, output_fd, [
                ("value", False, 7), ("other", False, 1),
            ])
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_MEMBERS", 8)
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 6)
        with pytest.raises(OSError, match="MAX_ARCHIVE_UNCOMPRESSED_BYTES"):
            executor_worker_module._write_archive(root_fd, output_fd, [("value", False, 7)])
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 100)
        monkeypatch.setattr(executor_worker_module, "MAX_ARCHIVE_FILE_BYTES", 1)
        with pytest.raises(OSError, match="MAX_ARCHIVE_FILE_BYTES"):
            executor_worker_module._write_archive(root_fd, output_fd, [("value", False, 7)])
        os.lseek(output_fd, 0, os.SEEK_SET)
        with pytest.raises(AdmissionError, match="MAX_ARCHIVE_FILE_BYTES"):
            executor_worker_module._verify_archive_fd(output_fd, kind="store", store_path="value")
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_worker_psi_memory_admission_and_host_parsers_use_injected_facts(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    state_dir = tmp_path / "state"
    jobs = state_dir / "jobs"
    job_dir = jobs / "controller-run-1"
    job_dir.mkdir(parents=True)
    state = {
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "running",
        "cancel_requested": False,
    }
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    waits = []
    psi_answers = iter((
        "some avg10=30.0 avg60=0 total=0\n",
        "full avg10=0 total=0\n",
        "some avg10=0 avg60=30 total=0\n",
        "full avg10=0 total=0\n",
    ))
    worker = HostJobWorker(
        state_dir, policy, "controller-run-1", 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,)),
        pressure_reader=lambda _path: next(psi_answers),
        meminfo_reader=lambda: "MemTotal: 16384000 kB\nMemAvailable: 8192000 kB\n",
        waiter=waits.append,
    )
    worker.request = {"resources": {"declared_peak_bytes": 2 * 1024 * 1024}}
    worker._wait_for_psi()
    assert waits == [30]
    ticket = worker._memory_admission()
    assert ticket >= 0
    os.close(ticket)

    worker.request = {"resources": {"declared_peak_bytes": 0}}
    assert worker._memory_admission() is None
    worker.request = {"resources": {"declared_peak_bytes": -1}}
    with pytest.raises(AdmissionError, match="declared_peak_bytes"):
        worker._memory_admission()

    worker.request = {"resources": {"declared_peak_bytes": 2 * 1024 * 1024}}
    worker.meminfo_reader = lambda: "MemTotal: 16384000 kB\nMemAvailable: 0 kB\n"
    worker.waiter = lambda _seconds: None
    with pytest.raises(AdmissionError, match="wait expired"):
        worker._memory_admission()

    worker.request = {"resources": {"declared_peak_bytes": 2 * 1024 * 1024}}
    worker.meminfo_reader = lambda: "missing facts"
    with pytest.raises(AdmissionError, match="memory facts are unreadable"):
        worker._memory_admission()

    worker.pressure_reader = lambda _path: "unreadable pressure"
    with pytest.raises(AdmissionError, match="PSI facts are unreadable"):
        worker._wait_for_psi()

    assert executor_worker_module._pressure_value("some avg10=2.5 total=4", "some") == 2.5
    for pressure in ("", "some avg60=1", "some avg10=nan", "some avg10=-1"):
        with pytest.raises(ValueError):
            executor_worker_module._pressure_value(pressure, "some")
    assert executor_worker_module._parse_meminfo("MemTotal: 8192000 kB\nMemAvailable: 1024000 kB\n") == (8000, 1000)
    for info in ("", "MemTotal: 0 kB\nMemAvailable: 1 kB\n", "MemTotal: 1 kB\n"):
        with pytest.raises(ValueError):
            executor_worker_module._parse_meminfo(info)

    import builtins

    real_open = builtins.open
    reads = iter(("0::/system.slice/fleetd-job-test.scope\n", "123\n456\n"))

    def fake_open(path, *args, **kwargs):
        if str(path) == "/proc/self/cgroup":
            return io.StringIO(next(reads))
        if str(path).endswith("/cgroup.procs"):
            return io.StringIO(next(reads))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)
    assert executor_worker_module._scope_processes("fleetd-job-test.scope") == (123, 456)
    reads = iter(("1:cpu:/somewhere\n",))
    with pytest.raises(OSError, match="does not match"):
        executor_worker_module._scope_processes("fleetd-job-test.scope")
    reads = iter(("0::/system.slice/fleetd-job-test.scope\n", "0\n"))
    with pytest.raises(OSError, match="invalid pid"):
        executor_worker_module._scope_processes("fleetd-job-test.scope")


def test_worker_checks_out_a_thin_bundle_against_a_host_seed_and_cleans_staging(tmp_path):
    policy, _checkout = _policy(tmp_path)
    repo_root = policy.repo_roots["vbpub"]
    repo_root.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "bundle-source"
    source.mkdir()
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(source)], check=True)
    (source / "value.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "add", "value.txt"], check=True)
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "seed",
    ], check=True)
    seed_sha = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    shutil.copytree(source, repo_root / seed_sha)
    (source / "value.txt").write_text("target\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "add", "value.txt"], check=True)
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "target",
    ], check=True)
    target_sha = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    tag_name = "run-gate-v25.1.1"
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "tag", "-a", tag_name, "-m", "release", target_sha,
    ], check=True)
    bundle = tmp_path / "thin.bundle"
    subprocess.run([
        "git", "-C", str(source), "bundle", "create", str(bundle), "HEAD", f"refs/tags/{tag_name}",
        f"^{seed_sha}",
    ], check=True)

    state_dir = tmp_path / "state"
    jobs = state_dir / "jobs"
    job_dir = jobs / "controller-run-1"
    job_dir.mkdir(parents=True)
    worker_holder = {}

    class _GitAndHelperRunner:
        def _helper(self, argv, cwd_fd, input_fd=None):
            saved_cwd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            saved_stdin = os.dup(0)
            pipe_read = pipe_write = -1
            stdout, stderr = io.StringIO(), io.StringIO()
            try:
                os.fchdir(cwd_fd)
                if input_fd is not None:
                    pipe_read, pipe_write = os.pipe()
                    body = bytearray()
                    while True:
                        chunk = os.read(input_fd, 4096)
                        if not chunk:
                            break
                        body.extend(chunk)
                    os.write(pipe_write, body)
                    os.close(pipe_write)
                    pipe_write = -1
                    os.dup2(pipe_read, 0)
                helper_argv = argv[6:]
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    status = worker_main(helper_argv)
            finally:
                os.dup2(saved_stdin, 0)
                os.fchdir(saved_cwd)
                os.close(saved_stdin)
                os.close(saved_cwd)
                if pipe_read >= 0:
                    os.close(pipe_read)
                if pipe_write >= 0:
                    os.close(pipe_write)
            return CommandResult(status, stdout.getvalue().encode(), stderr.getvalue().encode())

        def run(self, argv, *, cwd_fd, env, timeout=None):
            if len(argv) > 6 and argv[1:4] == ["-I", "-P", "-c"]:
                return self._helper(argv, cwd_fd)
            if argv and argv[0] == "git":
                cwd = os.readlink(f"/proc/self/fd/{cwd_fd}")
                answer = subprocess.run(argv, cwd=cwd, capture_output=True, check=False)
                return CommandResult(answer.returncode, answer.stdout, answer.stderr)
            return CommandResult(127, b"", b"unsupported command")

        def run_with_input(self, argv, *, cwd_fd, env, source_fd, timeout=None):
            return self._helper(argv, cwd_fd, source_fd)

    runner = _GitAndHelperRunner()
    worker = HostJobWorker(
        state_dir, policy, "controller-run-1", 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        runner_factory=lambda _identity: runner,
    )
    worker_holder["worker"] = worker
    worker.runner_identity = RunnerIdentity("runner", 1001, 1001, (1001,), str(tmp_path))
    worker.runner = runner
    worker.group = "controller"
    worker.request = _submit()
    worker.request["sha"] = target_sha
    worker.request_digest = "digest"
    _atomic = {
        "schema": "fleet-host-job-state/1", "job_id": worker.job_id, "state": "running",
    }
    (job_dir / "state.json").write_text(json.dumps(_atomic), encoding="utf-8")
    upload_root = state_dir / "uploads" / "controller" / "in.bundle"
    upload_root.mkdir(parents=True)
    bundle_data = bundle.read_bytes()
    digest = hashlib.sha256(bundle_data).hexdigest()
    (upload_root / digest).write_bytes(bundle_data)
    invalid_bundle = b"not a git bundle"
    while hashlib.sha256(invalid_bundle).hexdigest() >= digest:
        invalid_bundle += b"!"
    invalid_digest = hashlib.sha256(invalid_bundle).hexdigest()
    (upload_root / invalid_digest).write_bytes(invalid_bundle)
    assert invalid_digest < digest

    try:
        worker._create_checkout()
        actual = subprocess.run([
            "git", "-C", str(repo_root / worker.checkout_rel), "rev-parse", "HEAD",
        ], check=True, capture_output=True, text=True).stdout.strip()
        assert actual == target_sha
        assert (repo_root / worker.checkout_rel / "value.txt").read_text(encoding="utf-8") == "target\n"
        assert subprocess.run([
            "git", "-C", str(repo_root / worker.checkout_rel), "cat-file", "-t", f"refs/tags/{tag_name}",
        ], check=True, capture_output=True, text=True).stdout.strip() == "tag"
        assert subprocess.run([
            "git", "-C", str(repo_root / worker.checkout_rel), "rev-parse", f"refs/tags/{tag_name}^{{}}",
        ], check=True, capture_output=True, text=True).stdout.strip() == target_sha
        assert all("bundle-" not in child.name for child in (repo_root / ".fleetd-worktrees").iterdir())
    finally:
        os.close(worker.repo_root_fd)


def test_executor_filesystem_locks_state_limits_and_cgroup_reader(tmp_path, monkeypatch):
    from fleetd.executor import _EXECUTOR_JSON_MAX

    record = tmp_path / "state.json"
    _atomic_json(record, {"value": "ok"})
    assert json.loads(record.read_text(encoding="utf-8")) == {"value": "ok"}
    with pytest.raises(AdmissionError, match="cannot persist executor state"):
        _atomic_json(record, {"value": object()})
    with pytest.raises(AdmissionError, match="exceeds"):
        _atomic_json(record, {"value": "x" * (_EXECUTOR_JSON_MAX + 1)})

    lock_dir = tmp_path / "job"
    lock_dir.mkdir()
    with _job_state_lock(lock_dir):
        assert (lock_dir / "state.lock").is_file()
    (lock_dir / "state.lock").chmod(0o644)
    with pytest.raises(AdmissionError, match="private regular file"):
        with _job_state_lock(lock_dir):
            pass
    (lock_dir / "state.lock").unlink()
    (lock_dir / "state.lock").symlink_to(record)
    with pytest.raises(AdmissionError, match="cannot lock executor state"):
        with _job_state_lock(lock_dir):
            pass

    import builtins

    real_open = builtins.open
    monkeypatch.setattr(
        builtins, "open",
        lambda path, *args, **kwargs: io.StringIO("2:cpu:/other\n0::/system.slice/job.scope\n")
        if path == "/proc/42/cgroup" else real_open(path, *args, **kwargs),
    )
    assert _read_pid_cgroup(42) == "/system.slice/job.scope"
    monkeypatch.setattr(
        builtins, "open",
        lambda path, *args, **kwargs: io.StringIO("2:cpu:/other\n")
        if path == "/proc/42/cgroup" else real_open(path, *args, **kwargs),
    )
    with pytest.raises(OSError, match="no unified cgroup"):
        _read_pid_cgroup(42)


def test_executor_atomic_lock_signal_and_scope_failure_paths(tmp_path, monkeypatch):
    record = tmp_path / "state.json"
    replace = executor_module.os.replace

    def fail_replace(_source, _destination):
        raise OSError("rename failed")

    monkeypatch.setattr(executor_module.os, "replace", fail_replace)
    with pytest.raises(AdmissionError, match="cannot persist executor state"):
        _atomic_json(record, {"value": "ok"})
    assert not record.exists()
    assert list(tmp_path.iterdir()) == []

    monkeypatch.setattr(executor_module.os, "replace", replace)
    monkeypatch.setattr(
        executor_module, "_fsync_directory",
        lambda _path: (_ for _ in ()).throw(OSError("directory sync failed")),
    )
    with pytest.raises(AdmissionError, match="directory sync failed"):
        _atomic_json(record, {"value": "durable file, failed directory sync"})
    assert record.is_file()

    lock_dir = tmp_path / "lock"
    lock_dir.mkdir()
    real_flock = fcntl.flock
    monkeypatch.setattr(
        executor_module.fcntl, "flock",
        lambda *_args: (_ for _ in ()).throw(OSError("lock unavailable")),
    )
    with pytest.raises(AdmissionError, match="cannot lock executor state"):
        with _job_state_lock(lock_dir):
            pytest.fail("lock body must not run")
    monkeypatch.setattr(executor_module.fcntl, "flock", real_flock)

    signal_calls = []
    monkeypatch.setattr(executor_module.os, "killpg", lambda pid, sig: signal_calls.append((pid, sig)))
    executor_module.SystemProcessSignals().terminate_group(44)
    assert signal_calls == [(44, executor_module.signal.SIGTERM)]

    def launcher_case(*, popen, reaper=lambda _wait: None, run=lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 0, "ActiveState=active\n", ""), pid_cgroup=lambda _pid: "/x/unit.scope", monotonic=time.monotonic):
        read_fd, write_fd = os.pipe()
        launcher = SystemdScopeLauncher(
            1, popen=popen, reaper_start=reaper, run=run, pid_cgroup=pid_cgroup, monotonic=monotonic,
        )
        try:
            return launcher.launch("unit.scope", ["worker"], 8, read_fd, write_fd)
        finally:
            os.close(read_fd)

    with pytest.raises(AdmissionError, match="cannot start job scope"):
        launcher_case(popen=lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("systemd-run missing")))

    def write_handshake(_argv, **kwargs):
        os.write(kwargs["pass_fds"][1], b"515\n")
        return type("Process", (), {"pid": 515, "wait": lambda _self: 0})()

    with pytest.raises(AdmissionError, match="cannot reap job scope"):
        launcher_case(
            popen=write_handshake,
            reaper=lambda _wait: (_ for _ in ()).throw(RuntimeError("thread unavailable")),
        )
    with pytest.raises(AdmissionError, match="cannot read worker 515 cgroup"):
        launcher_case(popen=write_handshake, pid_cgroup=lambda _pid: (_ for _ in ()).throw(OSError("proc unavailable")))
    with pytest.raises(AdmissionError, match="timed out confirming active job scope"):
        launcher_case(popen=write_handshake, monotonic=iter((0.0, 0.0, 2.0)).__next__)

    read_fd, write_fd = os.pipe()
    monkeypatch.setattr(executor_module.select, "select", lambda *_args: ([], [], []))
    with pytest.raises(AdmissionError, match="worker handshake timed out"):
        SystemdScopeLauncher(1)._read_worker_handshake(read_fd, time.monotonic() + 1, "unit.scope")
    os.close(read_fd)
    os.close(write_fd)


def test_executor_user_resolution_uses_host_nss_facts_without_defaults(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    accounts = {"runner": SimpleNamespace(pw_uid=1002, pw_gid=44, pw_dir="/home/runner")}
    groups = []
    monkeypatch.setitem(sys.modules, "pwd", SimpleNamespace(getpwnam=lambda name: accounts[name]))
    monkeypatch.setitem(sys.modules, "grp", SimpleNamespace(getgrgid=lambda gid: groups.append(gid)))
    monkeypatch.setattr(os, "getgrouplist", lambda _name, _gid: [55, 44, 55])
    identity = executor_module._resolve_system_user("runner")
    assert identity == RunnerIdentity("runner", 1002, 44, (44, 55), "/home/runner")
    assert groups == [44, 55]

    accounts["runner"] = SimpleNamespace(pw_uid=1002, pw_gid=44, pw_dir="/home/runner")
    monkeypatch.setattr(os, "getgrouplist", lambda _name, _gid: [55])
    assert executor_module._resolve_system_user("runner").groups == (44, 55)
    accounts["root"] = SimpleNamespace(pw_uid=0, pw_gid=0, pw_dir="/root")
    with pytest.raises(ValueError, match="uid 0"):
        executor_module._resolve_system_user("root")
    accounts["stale"] = SimpleNamespace(pw_uid=1003, pw_gid=44, pw_dir="/home/stale")
    monkeypatch.setattr(os, "getgrouplist", lambda _name, _gid: [77])
    monkeypatch.setitem(sys.modules, "grp", SimpleNamespace(getgrgid=lambda _gid: (_ for _ in ()).throw(KeyError("missing gid"))))
    with pytest.raises(KeyError, match="missing gid"):
        executor_module._resolve_system_user("stale")


def test_executor_refuses_bad_job_directories_and_state_records(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    (job_dir / "state.json").write_bytes(b"\xff")
    with pytest.raises(AdmissionError, match="invalid"):
        executor.read_state(request["job_id"])
    (job_dir / "state.json").write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(AdmissionError, match="exceeds 1 MiB"):
        executor.read_state(request["job_id"])
    (job_dir / "state.json").unlink()
    (job_dir / "state.json").mkdir()
    with pytest.raises(AdmissionError, match="not a regular file"):
        executor.read_state(request["job_id"])
    (job_dir / "state.json").rmdir()
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"], "state": "done",
    }), encoding="utf-8")
    with pytest.raises(AdmissionError, match="finished job"):
        executor.request_stop(request["job_id"], "stop")
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"], "state": "stopping",
        "lane_process_status": 0,
    }), encoding="utf-8")
    with pytest.raises(AdmissionError, match="lane.*has exited"):
        executor.request_stop(request["job_id"], "stop")

    bad_jobs_dir = tmp_path / "bad-jobs"
    bad_jobs_dir.mkdir(mode=0o755)
    bad = HostJobExecutor(
        bad_jobs_dir.parent, executor.policy,
        scope_launcher=_Scope(), user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,)),
    )
    bad.jobs_dir = bad_jobs_dir
    with pytest.raises(AdmissionError, match="accessible"):
        bad._job_dir("job", create=False)

    private_jobs = tmp_path / "private-jobs"
    private_jobs.mkdir(mode=0o700)
    bad.jobs_dir = private_jobs
    (private_jobs / "job").symlink_to(job_dir, target_is_directory=True)
    with pytest.raises(AdmissionError, match="is a symlink"):
        bad._job_dir("job", create=False)


def test_systemd_scope_launcher_retries_queries_and_validates_handshake_errors():
    read_fd, write_fd = os.pipe()
    now = [0.0]
    queries = []

    def popen(_argv, **kwargs):
        os.write(kwargs["pass_fds"][1], b"515\n")
        return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()

    def query(argv, **_kwargs):
        queries.append(list(argv))
        if len(queries) == 1:
            raise OSError("transient systemctl error")
        return subprocess.CompletedProcess(argv, 0, "ActiveState=active\n", "")

    launcher = SystemdScopeLauncher(
        2, popen=popen, run=query, pid_cgroup=lambda _pid: "/user.slice/fleetd-job-x.scope",
        waiter=lambda amount: now.__setitem__(0, now[0] + amount), monotonic=lambda: now[0],
        reaper_start=lambda _wait: None,
    )
    try:
        assert launcher.launch("fleetd-job-x.scope", ["worker"], 8, read_fd, write_fd) == ScopeState(
            "fleetd-job-x.scope", True, 515,
        )
        assert len(queries) == 2
    finally:
        os.close(read_fd)

    for payload, message in ((b"x\n", "handshake is invalid"), (b"0\n", "pid is invalid"),
                             (b"1" * 65, "too large"), (None, "before its handshake")):
        child_read, child_write = os.pipe()
        if payload is not None:
            os.write(child_write, payload)
            os.close(child_write)
        else:
            os.close(child_write)
        try:
            with pytest.raises(AdmissionError, match=message):
                SystemdScopeLauncher(1)._read_worker_handshake(child_read, time.monotonic() + 1, "unit.scope")
        finally:
            os.close(child_read)

    child_read, child_write = os.pipe()
    os.close(child_write)
    try:
        with pytest.raises(AdmissionError, match="timed out"):
            SystemdScopeLauncher(1, monotonic=lambda: 0)._read_worker_handshake(
                child_read, -1, "unit.scope",
            )
    finally:
        os.close(child_read)


def test_executor_start_refuses_missing_request_and_retains_charge_on_confirmation_write_error(tmp_path, monkeypatch):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    request["sha"] = SHA
    handle = _Handle()
    job_dir = executor.jobs_dir / request["job_id"]
    job_dir.mkdir(mode=0o700)
    with pytest.raises(AdmissionError, match="no durable request"):
        executor.start(request, handle)
    assert handle.live

    request = dict(request)
    request["job_id"] = "controller-run-2"
    job_dir = _durable_job(state_dir, request)
    real_atomic = executor_module._atomic_json
    failed = {"value": False}

    def fail_confirmation(path, document):
        if document.get("start_confirmed") is True and not failed["value"]:
            failed["value"] = True
            raise AdmissionError(70, "simulated durable confirmation write failure")
        return real_atomic(path, document)

    monkeypatch.setattr(executor_module, "_atomic_json", fail_confirmation)
    with pytest.raises(AdmissionError, match="confirmation write failure"):
        executor.start(request, handle)
    durable = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert durable["start_confirmed"] is False
    assert "start_error" in durable
    assert handle.live and not handle.handed_off


def test_executor_start_records_baseexception_before_unconfirmed_worker_can_run(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()

    class _InterruptedScope:
        def launch(self, *_args):
            raise KeyboardInterrupt("launch interrupted")

    executor.scope_launcher = _InterruptedScope()
    with pytest.raises(KeyboardInterrupt, match="launch interrupted"):
        executor.start(request, handle)

    durable = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert durable["start_confirmed"] is False
    assert durable["start_error"] == "launch interrupted"
    assert handle.live and not handle.handed_off


def test_executor_start_requires_a_live_admission_handle_and_valid_request_record(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    request["sha"] = SHA
    _durable_job(state_dir, request)
    handle = _Handle()
    handle.live = False
    with pytest.raises(AdmissionError, match="live admission handle"):
        executor.start(request, handle)

    job_dir = state_dir / "jobs" / request["job_id"]
    (job_dir / "request.json").unlink()
    (job_dir / "request.json").symlink_to(job_dir / "state.json")
    handle.live = True
    with pytest.raises(AdmissionError, match="cannot open executor request"):
        executor.start(request, handle)

    (job_dir / "request.json").unlink()
    (job_dir / "request.json").mkdir()
    with pytest.raises(AdmissionError, match="not a regular file"):
        executor.start(request, handle)


def test_executor_start_refuses_disabled_policy_before_state_or_scope_changes(tmp_path):
    policy, _checkout = _protocol_policy(tmp_path)
    state_dir = tmp_path / "executor-state"
    jobs_dir = state_dir / "jobs"
    jobs_dir.mkdir(parents=True)
    jobs_dir.chmod(0o700)
    scope = _Scope()
    executor = HostJobExecutor(
        state_dir, policy, scope_launcher=scope,
        user_resolver=lambda _name: pytest.fail("disabled executor must not resolve a runner"),
    )
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()

    with pytest.raises(AdmissionError, match="executor-disabled-by-agent-policy"):
        executor.start(request, handle)

    assert handle.live and not handle.handed_off
    assert not (job_dir / "state.json").exists()
    assert scope.calls == []


def test_executor_start_refuses_enabled_policy_without_runner_user_before_state_write(tmp_path):
    from dataclasses import replace

    executor, policy, state_dir = _executor(tmp_path)
    executor.policy = replace(policy, runner_user=None)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()

    with pytest.raises(AdmissionError, match="runner_user is required"):
        executor.start(request, handle)

    assert handle.live and not handle.handed_off
    assert not (job_dir / "state.json").exists()
    assert executor.scope_launcher.calls == []


def _ready_worker(tmp_path, runner=None, *, request=None, docker=None, waiter=lambda _seconds: None):
    policy, _checkout = _policy(tmp_path)
    request = dict(_submit() if request is None else request)
    state_dir = tmp_path / "worker-state"
    job_dir = state_dir / "jobs" / request["job_id"]
    job_dir.mkdir(parents=True)
    (job_dir / "start.lock").touch(mode=0o600)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "start_confirmed": True, "cancel_requested": False,
        "scope": f"fleetd-job-{request['job_id']}.scope",
        "guard": {"present": False, "reason": "thrashguard-absent"},
    }), encoding="utf-8")
    runner = _VersionRunner({}) if runner is None else runner
    worker = HostJobWorker(
        state_dir, policy, request["job_id"], 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        runner_factory=lambda _identity: runner, docker=docker, waiter=waiter,
        run_gate_finder=lambda _name: "/usr/bin/run-gate",
        gate_cgroup_parent="test-gates.slice", gate_unit_loaded=lambda _unit: True,
        allowed_lane_modes=frozenset({"host", "exec", "ephemeral"}),
    )
    worker.request = request
    worker.group = "controller"
    worker.runner_identity = RunnerIdentity("runner", 1001, 1001, (1001,), str(tmp_path))
    worker.runner = runner
    worker.repo_root = policy.repo_roots[request["repo"]]
    worker.repo_root.mkdir(parents=True, exist_ok=True)
    worker.repo_root_fd = os.open(worker.repo_root, os.O_RDONLY | os.O_DIRECTORY)
    worker.checkout_rel = f".fleetd-worktrees/{request['job_id']}"
    checkout = worker.repo_root / worker.checkout_rel
    checkout.mkdir(parents=True)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    project = request.get("project", ".")
    worker.project_fd = os.dup(worker.checkout_fd) if project == "." else -1
    return worker, runner, job_dir, checkout


@pytest.mark.parametrize("failure", [OSError("spawn failed"), ValueError("invalid spawn arguments")])
def test_definite_lane_spawn_failure_clears_live_marker_and_finishes_error(tmp_path, failure):
    actions = []

    class _StartFailureRunner(_VersionRunner):
        def start(self, _argv, **_kwargs):
            actions.append("start")
            raise failure

    class _NoContainers:
        def job_containers(self, _job_id):
            actions.append("docker-query")
            return ()

        def inspect(self, _container_id):
            raise AssertionError("no container ids were returned")

        def remove_stopped(self, _container_ids):
            actions.append("docker-remove")

    runner = _StartFailureRunner({})
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, runner, docker=_NoContainers())
    worker.request.update(project=".", lane="r0-r1", extra_argv=[])
    worker.group = "controller"
    worker.request_digest = "a" * 64
    worker.scope_process_reader = lambda _unit: actions.append("scope-check") or (os.getpid(),)
    worker._lane_runner_environment = lambda _mode, _facts: {}
    worker._helper = lambda mode, *_args, **_kwargs: actions.append(f"helper-{mode}") or CommandResult(0, b"", b"")
    worker._collect = lambda: actions.append("collect") or {}
    worker._complete_admission = lambda terminal: actions.append(f"release-{terminal['verdict']}")
    try:
        with pytest.raises(AdmissionError, match="lane-spawn-failed") as error:
            worker._run_lane("/usr/bin/run-gate", "host", {"runner_name": "host"}, None)

        state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["lane_may_be_live"] is False
        assert state["lane_spawn_error"] == str(failure)
        result = worker._handle_run_error(error.value.exit_code, error.value.reason)
        final_state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
        result_record = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))

        assert result == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert final_state["state"] == "failed"
        assert final_state["verdict"] == result_record["verdict"] == "ERROR"
        assert "lane-spawn-failed" in result_record["binding"]["reasons"][0]
        assert actions.index("start") < actions.index("collect")
        assert actions.index("collect") < actions.index("helper-remove-tree")
        assert actions.index("helper-remove-tree") < actions.index("release-ERROR")
        assert actions.count("scope-check") == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_uncertain_lane_spawn_without_worker_handle_persists_stopping_and_keeps_charge(tmp_path):
    class _WaitBoundary(Exception):
        pass

    def _wait_without_writer(_seconds):
        raise _WaitBoundary()

    class _InterruptedStartRunner(_VersionRunner):
        def start(self, _argv, **_kwargs):
            raise RuntimeError("spawn outcome interrupted")

    runner = _InterruptedStartRunner({})
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, runner, waiter=_wait_without_writer)
    worker.request.update(project=".", lane="r0-r1", extra_argv=[])
    worker._lane_runner_environment = lambda _mode, _facts: {}
    worker._helper = lambda _mode, *_args, **_kwargs: CommandResult(0, b"", b"")
    try:
        with pytest.raises(RuntimeError, match="spawn outcome interrupted"):
            worker._run_lane("/usr/bin/run-gate", "host", {"runner_name": "host"}, None)

        result = worker._resume_lane_after_worker_error("spawn outcome interrupted")
        state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
        assert result == int(ExitCode.QUEUED_WITHDRAWN)
        assert state["state"] == "stopping"
        assert state["lane_may_be_live"] is True
        assert state["reason"] == "lane-start-outcome-uncertain-no-worker-handle"
        assert not (job_dir / "result.json").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_finalizes_durably_recorded_lane_status_without_waiting(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    recorded_status = int(ExitCode.IDENTITY_OR_TRANSPORT)
    worker._save_state(lane_process_status=recorded_status, lane_may_be_live=False)
    finalized = []
    worker._finalize_lane = lambda status: finalized.append(status) or status
    worker.waiter = lambda _seconds: pytest.fail("durable lane status must not wait for another writer")
    worker._complete_admission = lambda *_args: pytest.fail("stub finalization must not release the charge")

    assert worker._resume_lane_after_worker_error("worker recovered after lane exit") == recorded_status

    state = worker._state()
    assert state["lane_process_status"] == recorded_status
    assert finalized == [recorded_status]
    assert worker.terminal_completed is False
    assert not (job_dir / "result.json").exists()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


@pytest.mark.parametrize(
    ("stderr", "reason", "permanent"),
    [
        (b"MAX_TREE_ENTRIES exceeded", "MAX_TREE_ENTRIES exceeded", True),
        (b"permission denied", "runner-user helper 'prepare' failed", False),
    ],
)
def test_worker_helper_classifies_permanent_limits_and_transient_errors(
    tmp_path, stderr, reason, permanent,
):
    runner = _VersionRunner({})
    worker, runner, _job_dir, _checkout = _ready_worker(tmp_path, runner)
    helper_argv = worker._helper_argv("prepare", "--relative", ".fleetd-worktrees")
    runner.responses[helper_argv[0]] = CommandResult(1, b"", stderr)
    try:
        with pytest.raises(AdmissionError, match=reason):
            worker._helper("prepare", "--relative", ".fleetd-worktrees")
        assert (worker.permanent_defect is not None) is permanent
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("lane, expected", [
    ({"base": None}, None),
    ({"base": ""}, "invalid"),
])
def test_required_checkout_base_handles_absent_and_invalid_lane_bases(tmp_path, monkeypatch, lane, expected):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    monkeypatch.setattr(executor_worker_module, "_lane_environment", lambda *_args: (lane, {}))
    try:
        if expected == "invalid":
            with pytest.raises(AdmissionError, match="comparison base"):
                worker._required_checkout_base(None)
        else:
            assert worker._required_checkout_base(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_required_checkout_base_refuses_implicit_main_and_invalid_request_base(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1", base="--invalid")
    try:
        with pytest.raises(AdmissionError, match="request base is invalid"):
            worker._validated_request_base()

        worker.request.pop("base")
        assert worker._required_checkout_base(SHA) == SHA
        worker.request.pop("project")
        assert worker._required_checkout_base(None) is None

        worker.request.update(project=".", lane="r0-r1")
        monkeypatch.setattr(
            executor_worker_module, "_lane_environment", lambda *_args: ({"base": "main"}, {}),
        )
        with pytest.raises(AdmissionError, match="requires an explicit request base"):
            worker._required_checkout_base(None)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_declared_base_refuses_non_text_request_base(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["base"] = 3
    try:
        with pytest.raises(AdmissionError, match="request base is invalid"):
            worker._check_declared_base({"base": SHA})
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_required_checkout_base_defers_invalid_lane_config_until_prerequisites(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    monkeypatch.setattr(
        executor_worker_module, "_lane_environment",
        lambda *_args: (_ for _ in ()).throw(AdmissionError(ExitCode.PREREQUISITE_MISSING, "broken config")),
    )
    try:
        assert worker._required_checkout_base(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_main_preserves_interruption_before_worker_construction(tmp_path, monkeypatch):
    interruption = KeyboardInterrupt("policy load interrupted")
    monkeypatch.setattr(
        executor_worker_module, "load_agent_policy",
        lambda _path: (_ for _ in ()).throw(interruption),
    )
    with pytest.raises(KeyboardInterrupt) as caught:
        worker_main([
            "worker", "--state-dir", str(tmp_path / "state"),
            "--policy", str(tmp_path / "agent.toml"), "--job-id", "controller-run-1",
            "--lock-fd", "81", "--handshake-fd", "82",
        ])
    assert caught.value is interruption


def test_rewrite_pending_terminal_as_error_rebinds_result_and_terminal_record(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    (job_dir / "result-pending.json").write_text(json.dumps({
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0,
        "binding": {"status": "verified", "reasons": ["earlier refusal"]},
        "collection": {"collected_at": "2026-11-28T00:00:00Z"},
    }), encoding="utf-8")
    try:
        terminal = worker._rewrite_pending_terminal_as_error("MAX_TREE_ENTRIES exceeded")
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        pending = json.loads((job_dir / "terminal-pending.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "ERROR"
        assert result["binding"]["status"] == "refused"
        assert result["binding"]["reasons"] == ["earlier refusal", "MAX_TREE_ENTRIES exceeded"]
        assert terminal["verdict"] == pending["verdict"] == "ERROR"
        assert terminal["collected_at"] == "2026-11-28T00:00:00Z"
        assert terminal["result_sha256"] == hashlib.sha256(
            (job_dir / "result-pending.json").read_bytes(),
        ).hexdigest()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_rewrite_pending_terminal_as_error_refuses_missing_lane(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    (job_dir / "result-pending.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    try:
        with pytest.raises(AdmissionError, match="no lane for permanent cleanup failure"):
            worker._rewrite_pending_terminal_as_error("MAX_TREE_DEPTH exceeded")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("contents, message", [
    ("{", "pending result cannot record"),
    ("[]", "pending result cannot record permanent cleanup failure"),
])
def test_rewrite_pending_terminal_as_error_refuses_unreadable_or_nonobject_result(tmp_path, contents, message):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    (job_dir / "result-pending.json").write_text(contents, encoding="utf-8")
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._rewrite_pending_terminal_as_error("MAX_TREE_ENTRIES exceeded")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_rewrite_pending_terminal_as_error_does_not_duplicate_existing_reason(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    reason = "MAX_TREE_ENTRIES exceeded"
    (job_dir / "result-pending.json").write_text(json.dumps({
        "lane": "r0-r1", "binding": {"reasons": [reason]},
    }), encoding="utf-8")
    try:
        worker._rewrite_pending_terminal_as_error(reason)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["binding"]["reasons"] == [reason]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_publishes_permanent_checkout_removal_limit_as_error(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1", project=".")
    worker.permanent_defect = "MAX_TREE_ENTRIES exceeded"
    terminal = {
        "verdict": "PASS", "exit_code": 0, "lane": "r0-r1", "api": "fleet-host-agent/1",
        "collected_at": "2026-11-28T00:00:00Z", "result_sha256": "a" * 64, "result_size": 10,
    }
    worker._persist_pending_terminal(terminal)
    (job_dir / "result-pending.json").write_text(
        json.dumps({"containers": [], "binding": {"reasons": []}}), encoding="utf-8",
    )
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._remove_checkout = lambda: (_ for _ in ()).throw(
        AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "tree limit during checkout removal"),
    )
    error_terminal = dict(terminal, verdict="ERROR", exit_code=int(ExitCode.IDENTITY_OR_TRANSPORT))
    worker._rewrite_pending_terminal_as_error = lambda reason: error_terminal
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert published == [(
            error_terminal,
            {"final_state": "failed", "reason": "MAX_TREE_ENTRIES exceeded"},
        )]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_keeps_charge_for_retryable_checkout_removal_failure(tmp_path):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1", project=".")
    worker._persist_pending_terminal({
        "verdict": "ERROR", "exit_code": int(ExitCode.REFUSAL), "lane": "r0-r1",
        "api": "fleet-host-agent/1", "collected_at": "2026-11-28T00:00:00Z",
        "result_sha256": "b" * 64, "result_size": 11,
    })
    (job_dir / "result-pending.json").write_text(
        json.dumps({"containers": [], "binding": {"reasons": ["prior refusal"]}}),
        encoding="utf-8",
    )
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._remove_checkout = lambda: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "checkout removal query failed"),
    )
    worker._publish_terminal = lambda *_args, **_kwargs: pytest.fail("charge released without checkout proof")
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("checkout removal retry"))
    try:
        with pytest.raises(StopRetry, match="checkout removal retry"):
            worker._finalize_lane(0)
        assert not (job_dir / "result.json").exists()
        assert worker._state()["retry_required"] is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_unlinks_non_directory_checkout_and_publishes_terminal_result(tmp_path, monkeypatch):
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1", project=".")
    worker._persist_pending_terminal({
        "verdict": "ERROR", "exit_code": int(ExitCode.REFUSAL), "lane": "r0-r1",
        "api": "fleet-host-agent/1", "collected_at": "2026-11-28T00:00:00Z",
        "result_sha256": "b" * 64, "result_size": 11,
    })
    (job_dir / "result-pending.json").write_text(
        json.dumps({"containers": [], "binding": {"reasons": ["prior refusal"]}}),
        encoding="utf-8",
    )
    checkout.rmdir()
    checkout.write_text("replacement", encoding="utf-8")
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker.waiter = lambda _seconds: pytest.fail("finalization retried after checkout removal failure")
    completed = []
    worker._complete_admission = lambda terminal: completed.append(terminal["verdict"])

    def helper_boundary(verb, *_args, cwd_fd):
        assert verb == "remove-tree"
        _remove_checkout_beneath(cwd_fd, worker.checkout_rel)
        return CommandResult(0)

    monkeypatch.setattr(worker, "_helper", helper_boundary)
    try:
        assert worker._finalize_lane(0) == int(ExitCode.REFUSAL)
        assert (job_dir / "result.json").is_file()
        assert completed == ["ERROR"]
        assert not checkout.exists()
        state = worker._state()
        assert state["state"] == "failed"
        assert state["retry_required"] is False
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_host_checkout_candidate_listing_failure_has_checkout_reason(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    monkeypatch.setattr(
        executor_worker_module, "_bounded_directory_entries",
        lambda _fd: (_ for _ in ()).throw(OSError("directory unavailable")),
    )
    try:
        with pytest.raises(AdmissionError, match="directory unavailable"):
            worker._host_checkout_candidates()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_upload_object_and_seed_lookup_accept_missing_store_as_empty(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        assert worker._uploaded_objects("in.bundle") == []
        assert worker._find_seed_upload("not-a-digest", 10) is None
        assert worker._find_seed_upload("f" * 64, 10) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_uploaded_object_and_seed_listing_errors_keep_the_named_failure(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_root = worker.state_dir / "uploads" / worker.group
    (upload_root / "in.bundle").mkdir(parents=True)
    (upload_root / "assay-seed-1.tgz").mkdir()
    monkeypatch.setattr(
        executor_worker_module, "_bounded_directory_entries",
        lambda _fd: (_ for _ in ()).throw(OSError("directory ceiling unavailable")),
    )
    try:
        with pytest.raises(AdmissionError, match="directory ceiling unavailable"):
            worker._uploaded_objects("in.bundle")
        with pytest.raises(AdmissionError, match="directory ceiling unavailable"):
            worker._find_seed_upload("f" * 64, 10)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_uploaded_object_inspection_preserves_admission_refusal(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    refusal = AdmissionError(ExitCode.REFUSAL, "upload root refused")
    monkeypatch.setattr(
        executor_worker_module, "open_beneath",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(refusal),
    )
    try:
        with pytest.raises(AdmissionError, match="upload root refused") as caught:
            worker._uploaded_objects("in.bundle")
        assert caught.value is refusal
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_follow_lane_events_leaves_retryable_observations_unadvanced(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1")
    event = {
        "event": "lane-started", "lane": "r0-r1", "container_id": "a" * 64,
    }
    worker._read_events = lambda **_kwargs: [event]
    worker._inspect_container_binding = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "Docker inspection can retry"),
    )
    try:
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 0
        assert worker.event_observations == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_follow_lane_events_records_inspection_errors_and_unreadable_event_retry(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1")
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": "b" * 64}
    saved = []
    worker._read_events = lambda **_kwargs: [event]
    worker._inspect_container_binding = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "container identity mismatch"),
    )
    worker._retry_state_save = lambda **updates: saved.append(updates)
    try:
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 1
        assert worker.lane_error == "container identity mismatch"
        assert saved[0]["lane_event_observations"][0]["error"] == "container identity mismatch"

        worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
            AdmissionError(ExitCode.QUEUED_WITHDRAWN, "event file temporarily missing"),
        )
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 1
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("has_process", [True, False])
def test_worker_follow_lane_events_stops_at_observation_budget(tmp_path, has_process):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": None}
    worker._read_events = lambda **_kwargs: [event]
    worker._inspect_container_binding = lambda *_args, **_kwargs: {"id": None, "status": "no-container"}
    worker.event_observation_bytes = executor_worker_module.MAX_EVENT_OBSERVATIONS_BYTES
    process = type("Process", (), {"pid": 814, "poll": lambda _self: None})()
    worker.runner_process = process if has_process else None
    stopped = []
    worker._request_worker_stop = lambda owned: stopped.append(owned.pid)
    try:
        worker._follow_lane_events(final=False)
        assert worker.lane_error == "MAX_EVENT_OBSERVATIONS_BYTES exceeded"
        assert worker.event_cursor == 1
        assert stopped == ([814] if has_process else [])
        assert worker.event_observations == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("has_process", [True, False])
def test_worker_follow_lane_events_stops_when_permanent_observation_save_fails(tmp_path, has_process):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": None}
    worker._read_events = lambda **_kwargs: [event]
    worker._inspect_container_binding = lambda *_args, **_kwargs: {"id": None, "status": "no-container"}
    worker.permanent_defect = "MAX_STATE_RECORD_BYTES exceeded"
    worker._retry_state_save = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, worker.permanent_defect),
    )
    process = type("Process", (), {"pid": 815, "poll": lambda _self: None})()
    worker.runner_process = process if has_process else None
    stopped = []
    worker._request_worker_stop = lambda owned: stopped.append(owned.pid)
    try:
        worker._follow_lane_events(final=False)
        assert worker.lane_error == worker.permanent_defect
        assert worker.event_cursor == 1
        assert stopped == ([815] if has_process else [])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_follow_lane_events_propagates_retryable_observation_save_error(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": None}
    worker._read_events = lambda **_kwargs: [event]
    worker._inspect_container_binding = lambda *_args, **_kwargs: {"id": None, "status": "no-container"}
    worker._retry_state_save = lambda **_kwargs: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "state file temporarily unavailable"),
    )
    try:
        with pytest.raises(AdmissionError, match="state file temporarily unavailable"):
            worker._follow_lane_events(final=False)
        assert worker.event_cursor == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("cancel_requested", [True, False])
def test_retry_state_save_checks_cancel_after_oserror_without_signaling_in_test(tmp_path, cancel_requested):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(cancel_requested=cancel_requested)
    real_save = worker._save_state
    attempts = []
    stop_requests = []

    def fail_once(**updates):
        attempts.append(dict(updates))
        if len(attempts) == 1:
            raise OSError("state write unavailable")
        return real_save(**updates)

    worker._save_state = fail_once
    worker.runner_process = type("Process", (), {"pid": 811, "poll": lambda _self: None})()
    worker._request_worker_stop = lambda process: stop_requests.append(process.pid)
    worker.waiter = lambda _seconds: None
    try:
        assert worker._retry_state_save(checkpoint=True)["checkpoint"] is True
        assert stop_requests == ([811] if cancel_requested else [])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure", [
    AdmissionError(ExitCode.QUEUED_WITHDRAWN, "temporary state refusal"),
    OSError("temporary state write failure"),
])
def test_retry_state_save_retries_without_a_lane_process(tmp_path, failure):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    real_save = worker._save_state
    attempts = []

    def fail_once(**updates):
        attempts.append(1)
        if len(attempts) == 1:
            raise failure
        return real_save(**updates)

    worker._save_state = fail_once
    worker.runner_process = None
    worker.waiter = lambda _seconds: None
    try:
        assert worker._retry_state_save(retry_after_write=True)["retry_after_write"] is True
        assert len(attempts) == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_retry_state_save_retries_when_cancel_state_read_is_transiently_unavailable(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    real_save = worker._save_state
    real_state = worker._state
    saves = []
    reads = []

    def fail_save_once(**updates):
        saves.append(1)
        if len(saves) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "state write unavailable")
        return real_save(**updates)

    def fail_state_once():
        reads.append(1)
        if len(reads) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "cancel state unavailable")
        return real_state()

    worker._save_state = fail_save_once
    worker._state = fail_state_once
    worker.runner_process = type("Process", (), {"pid": 813, "poll": lambda _self: None})()
    worker.waiter = lambda _seconds: None
    worker._request_worker_stop = lambda _process: pytest.fail("no durable cancel intent was present")
    try:
        assert worker._retry_state_save(retry_after_write=True)["retry_after_write"] is True
        assert len(saves) == 2 and len(reads) == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_post_start_retry_and_finalizer_retry_preserve_retry_state(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    saved = []
    worker._state = lambda: {"reason": None}
    worker._save_state = lambda **updates: saved.append(updates) or updates
    worker._save_post_start_retry("write failed")
    assert saved[0]["reason"] == "post-start retry required: write failed"

    worker._state = lambda: (_ for _ in ()).throw(RuntimeError("state unavailable"))
    worker._save_state = lambda **_updates: (_ for _ in ()).throw(OSError("state file unavailable"))
    worker._save_post_start_retry("write failed while state is unreadable")
    worker._save_post_start_retry = lambda reason: saved.append(reason)

    attempts = []

    def finalize(_status):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transient finalize failure")
        return 17

    worker._finalize_lane = finalize
    worker.waiter = lambda _seconds: None
    try:
        assert worker._finalize_lane_with_retry(1) == 17
        assert len(attempts) == 2
        assert saved[-1] == "finalization deferred: transient finalize failure"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_resume_lane_retries_state_poll_event_and_stop_query_errors(tmp_path):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    state_reads = []
    retry_reasons = []

    def read_state():
        state_reads.append(1)
        if len(state_reads) == 1:
            raise RuntimeError("state read unavailable")
        return {"lane_process_status": None, "cancel_requested": False}

    class Process:
        pid = 812

        def __init__(self):
            self.polls = 0

        def poll(self):
            self.polls += 1
            if self.polls == 1:
                raise RuntimeError("poll unavailable")
            return None

    process = Process()
    worker._state = read_state
    worker._save_post_start_retry = lambda reason: retry_reasons.append(reason)
    worker.runner_process = process
    worker._follow_lane_events = lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("event unavailable"))
    worker._request_worker_stop = lambda _process: (_ for _ in ()).throw(RuntimeError("stop unavailable"))
    waits = []

    def wait(_seconds):
        waits.append(1)
        if len(waits) == 3:
            raise StopRetry("resume retry boundary")

    worker.waiter = wait
    try:
        with pytest.raises(StopRetry, match="resume retry boundary"):
            worker._resume_lane_after_worker_error("original worker error")
        assert process.polls == 2
        assert any("cannot read lane state" in reason for reason in retry_reasons)
        assert any("lane status query deferred" in reason for reason in retry_reasons)
        assert any("lane event query deferred" in reason for reason in retry_reasons)
        assert any("lane stop request deferred" in reason for reason in retry_reasons)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_resume_lane_records_owned_process_exit_before_finalizing(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    state = {"lane_process_status": None, "cancel_requested": False}
    worker._state = lambda: state
    worker._save_post_start_retry = lambda _reason: None
    worker._follow_lane_events = lambda **_kwargs: None
    worker._record_lane_exit = lambda status: state.update(lane_process_status=status)
    worker._finalize_lane_with_retry = lambda status: status + 10
    worker.runner_process = type("Process", (), {"poll": lambda _self: 3})()
    try:
        assert worker._resume_lane_after_worker_error("wait exception") == 13
        assert worker.runner_process is None
        assert state["lane_process_status"] == 3
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_settle_worker_interruption_retries_baseexception_until_terminal_owner_exists(tmp_path):
    class CleanupInterrupt(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._state = lambda: {"lane_may_be_live": True, "lane_process_status": 5}
    worker._save_post_start_retry = lambda _reason: None
    attempts = []

    def finalize(_status):
        attempts.append(1)
        if len(attempts) == 1:
            raise CleanupInterrupt("terminal write interrupted")
        return 0

    worker._finalize_lane_with_retry = finalize
    waits = []
    worker.waiter = lambda _seconds: waits.append(1)
    try:
        worker._settle_worker_interruption(KeyboardInterrupt("worker interrupted"))
        assert len(attempts) == 2
        assert waits == [1]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_settle_interruption_before_run_retries_gate_and_unstarted_write(tmp_path):
    class CleanupInterrupt(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    confirmations = []

    def confirm():
        confirmations.append(1)
        if len(confirmations) == 1:
            raise CleanupInterrupt("gate check interrupted")
        return False

    worker._await_scope_confirmation = confirm
    waits = []

    def wait(_seconds):
        waits.append(1)
        raise CleanupInterrupt("wait interrupted")

    worker.waiter = wait
    original = KeyboardInterrupt("launch interrupted")
    try:
        with pytest.raises(KeyboardInterrupt) as caught:
            worker._settle_interruption_before_run(original)
        assert caught.value is original
        assert worker.interruption_settled is True
        assert waits == [1]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_settle_interruption_before_run_retries_failed_unstarted_record(tmp_path):
    class CleanupInterrupt(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._await_scope_confirmation = lambda: True
    finishes = []

    def finish(*_args):
        finishes.append(1)
        if len(finishes) == 1:
            raise CleanupInterrupt("terminal save interrupted")

    worker._finish_unstarted = finish
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(CleanupInterrupt("wait interrupted"))
    try:
        worker._settle_interruption_before_run(KeyboardInterrupt("scope confirmed"))
        assert finishes == [1, 1]
        assert worker.interruption_settled is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_settle_worker_interruption_retries_unstarted_terminal_and_cleanup_interruptions(tmp_path):
    class CleanupInterrupt(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._state = lambda: {"lane_may_be_live": False, "lane_pid": None, "lane_process_status": None}
    save_attempts = []

    def save_retry(_reason):
        save_attempts.append(1)
        if len(save_attempts) == 1:
            raise CleanupInterrupt("retry record interrupted")

    finish_attempts = []

    def finish(*_args):
        finish_attempts.append(1)
        if len(finish_attempts) == 1:
            raise CleanupInterrupt("unstarted terminal interrupted")

    worker._save_post_start_retry = save_retry
    worker._finish_unstarted = finish
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(CleanupInterrupt("wait interrupted"))
    try:
        worker._settle_worker_interruption(KeyboardInterrupt("worker ended before lane"))
        assert finish_attempts == [1, 1]
        assert save_attempts == [1]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("stderr, expected", [
    (b"MAX_TREE_ENTRIES exceeded", ExitCode.IDENTITY_OR_TRANSPORT),
    (b"permission denied", ExitCode.STORE_COLLECTION_FAILED),
])
def test_archive_collection_maps_helper_permanent_and_retryable_failures(tmp_path, stderr, expected):
    class _Runner:
        def run_to_fd(self, _argv, *, output_fd, **_kwargs):
            return CommandResult(1, b"", stderr)

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner = _Runner()
    try:
        with pytest.raises(AdmissionError) as caught:
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd,
                kind="artifacts",
            )
        assert caught.value.exit_code == expected
        if expected == ExitCode.IDENTITY_OR_TRANSPORT:
            assert worker.permanent_defect == "MAX_TREE_ENTRIES exceeded"
        assert not (job_dir / ".artifacts.tgz.part").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_archive_collection_maps_permanent_verification_limit(tmp_path, monkeypatch):
    class _Runner:
        def run_to_fd(self, _argv, *, output_fd, **_kwargs):
            return CommandResult(0, b'{"status":"collected"}', b"")

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner = _Runner()
    monkeypatch.setattr(
        executor_worker_module, "_verify_archive_fd",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "MAX_ARCHIVE_MEMBERS exceeded"),
        ),
    )
    try:
        with pytest.raises(AdmissionError, match="MAX_ARCHIVE_MEMBERS exceeded"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd,
                kind="artifacts",
            )
        assert worker.permanent_defect == "MAX_ARCHIVE_MEMBERS exceeded"
        assert not (job_dir / ".artifacts.tgz.part").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_archive_collection_preserves_nonpermanent_verification_error(tmp_path, monkeypatch):
    class _Runner:
        def run_to_fd(self, _argv, *, output_fd, **_kwargs):
            return CommandResult(0, b'{"status":"collected"}', b"")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner = _Runner()
    error = AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "archive unreadable")
    monkeypatch.setattr(
        executor_worker_module, "_verify_archive_fd",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(error),
    )
    try:
        with pytest.raises(AdmissionError, match="archive unreadable") as caught:
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd,
                kind="artifacts",
            )
        assert caught.value is error
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_archive_collection_accepts_noncollected_store_response_without_archive(tmp_path):
    class _Runner:
        def run_to_fd(self, _argv, *, output_fd, **_kwargs):
            return CommandResult(0, b'{"status":"none"}', b"")

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner = _Runner()
    try:
        assert worker._write_archive_from_runner(
            "archive-store", "assay-store.tgz", (), root_fd=worker.project_fd,
            kind="store", store_path="state",
        ) == ("", 0, {"status": "none"})
        assert (job_dir / ".assay-store.tgz.part").stat().st_size == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure, expected", [
    (AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "MAX_TREE_ENTRIES exceeded"), "permanent"),
    (AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "archive missing"), None),
])
def test_saved_collection_maps_archive_errors_by_permanence(tmp_path, failure, expected):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._state = lambda: {"collection": {"store_rel": None}}
    worker._archive_saved = lambda *_args, **_kwargs: (_ for _ in ()).throw(failure)
    try:
        if expected == "permanent":
            with pytest.raises(AdmissionError, match="MAX_TREE_ENTRIES exceeded"):
                worker._saved_collection(None)
            assert worker.permanent_defect == "MAX_TREE_ENTRIES exceeded"
        else:
            assert worker._saved_collection(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_saved_collection_refuses_store_without_path_after_matching_artifacts(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._state = lambda: {
        "collection": {
            "store_rel": None, "artifacts_sha256": "a" * 64, "artifacts_size": 10,
            "store": {"status": "collected"},
        },
    }
    worker._archive_saved = lambda *_args, **_kwargs: ("a" * 64, 10)
    try:
        assert worker._saved_collection(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("outcome", ["permanent", "transient", "bad-checksum", "valid"])
def test_saved_collection_validates_collected_store_digest_and_checksum(tmp_path, monkeypatch, outcome):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    collection = {
        "store_rel": "state", "artifacts_sha256": "a" * 64, "artifacts_size": 10,
        "store": {"status": "collected", "sha256": "b" * 64, "size": 11},
    }
    worker._state = lambda: {"collection": collection}

    def archive(name, **_kwargs):
        if name == "artifacts.tgz":
            return "a" * 64, 10
        if outcome == "permanent":
            raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "MAX_TREE_ENTRIES exceeded")
        if outcome == "transient":
            raise AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "store archive unavailable")
        return "b" * 64, 11

    worker._archive_saved = archive
    checksum = b"wrong\n" if outcome == "bad-checksum" else b"b" * 64 + b"  assay-store.tgz\n"
    monkeypatch.setattr(executor_worker_module, "_read_regular", lambda *_args, **_kwargs: checksum)
    try:
        if outcome == "permanent":
            with pytest.raises(AdmissionError, match="MAX_TREE_ENTRIES exceeded"):
                worker._saved_collection("state")
            assert worker.permanent_defect == "MAX_TREE_ENTRIES exceeded"
        elif outcome in {"transient", "bad-checksum"}:
            assert worker._saved_collection("state") is None
        else:
            assert worker._saved_collection("state") is collection
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("collect, message", [
    (["safe/path"] * (executor_worker_module.MAX_STORE_PATHS + 1), "MAX_STORE_PATHS"),
    (["../outside"], "unsafe or duplicate"),
    (17, "not a path or a list"),
])
def test_collect_refuses_overlarge_and_invalid_store_root_lists(tmp_path, collect, message):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["stores"] = {"collect": collect}
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._collect()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_request_environment_cancel_and_command_wrappers(tmp_path):
    class _Commands:
        def __init__(self):
            self.results = []
            self.calls = []

        def run(self, argv, *, cwd_fd, env, timeout=None):
            self.calls.append((list(argv), cwd_fd, dict(env), timeout))
            result = self.results.pop(0)
            return result

    commands = _Commands()
    request = _submit()
    request["env"] = {"CUSTOM": "value", "RUN_GATE_PROFILE": "chosen"}
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, commands, request=request)
    digest = AgentAdmission.request_model(worker.request).digest()
    (job_dir / "request.json").write_text(json.dumps({
        "schema": "fleet-host-job-request/1", "group": "controller", "digest": digest,
        "request": worker.request,
    }), encoding="utf-8")
    worker._read_request()
    assert worker.request_digest == digest and worker.group == "controller"
    env = worker._environment()
    assert env["CUSTOM"] == "value" and env["RUN_GATE_PROFILE"] == "chosen"
    assert env["HOME"] == str(tmp_path) and env["RUN_GATE_JOB"] == worker.job_id

    commands.results.append(CommandResult(0, b"ok", b""))
    assert worker._run(["argv"] ) == CommandResult(0, b"ok", b"")
    commands.results.append(CommandResult(5, b"", b"specific failure"))
    with pytest.raises(AdmissionError, match="expected failure: specific failure") as caught:
        worker._run_checked(["argv"], exit_code=79, detail="expected failure")
    assert caught.value.exit_code == 79
    commands.results.append(CommandResult(1, b"", b"helper refused"))
    with pytest.raises(AdmissionError, match="helper 'prepare' failed: helper refused"):
        worker._helper("prepare", "--relative", "safe")

    worker._cancel_checkpoint()
    worker._save_state(cancel_requested=True, cancel_reason="operator")
    with pytest.raises(AdmissionError, match="operator"):
        worker._cancel_checkpoint()
    assert worker._await_scope_confirmation() is True
    (job_dir / "start.lock").unlink(missing_ok=True)
    (job_dir / "start.lock").touch(mode=0o600)
    (job_dir / "state.json").write_text("bad json", encoding="utf-8")
    assert worker._await_scope_confirmation() is False
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


@pytest.mark.parametrize("failure, message", [
    ("bad-json", "durable request is unreadable"),
    ("bad-schema", "durable request schema is invalid"),
    ("bad-identity", "durable request identity is invalid"),
    ("bad-payload", "durable request payload is invalid"),
    ("bad-digest", "durable request digest does not match"),
])
def test_worker_refuses_corrupt_durable_request_records(tmp_path, failure, message):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    if failure == "bad-json":
        payload = "not-json"
    else:
        request = dict(worker.request)
        group = "controller"
        schema = "fleet-host-job-request/1"
        digest = AgentAdmission.request_model(request).digest()
        if failure == "bad-schema":
            schema = "fleet-host-job-request/2"
        elif failure == "bad-identity":
            request["job_id"] = "another-job"
        elif failure == "bad-payload":
            request = {"job_id": worker.job_id}
            digest = "placeholder"
        elif failure == "bad-digest":
            digest = "0" * 64
        payload = json.dumps({"schema": schema, "group": group, "digest": digest, "request": request})
    (job_dir / "request.json").write_text(payload, encoding="utf-8")
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._read_request()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_command_wrappers_refuse_missing_runner_and_use_closed_exit_details(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    try:
        worker.runner = None
        with pytest.raises(AdmissionError, match="interface is unavailable"):
            worker._run(["git", "status"])

        class _Commands:
            def run(self, _argv, **_kwargs):
                return CommandResult(7, b"", b"")

        worker.runner = _Commands()
        with pytest.raises(AdmissionError, match=r"failed \(exit 7\)") as caught:
            worker._run_checked(["git", "status"], detail="command failed")
        assert caught.value.exit_code == int(ExitCode.RUNNER_FAILURE)
        worker._save_state(state="stopping", cancel_requested=True, cancel_reason="")
        with pytest.raises(AdmissionError, match="cancelled before lane start"):
            worker._cancel_checkpoint()
        worker._save_state(state="running", retry_required=True)
        assert worker._state()["state"] == "stopping"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_memory_ticket_wait_cancel_and_psi_timeout_paths(tmp_path):
    policy, _checkout = _policy(tmp_path)
    state_dir = tmp_path / "state"
    job_dir = state_dir / "jobs" / "controller-run-1"
    job_dir.mkdir(parents=True)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": "controller-run-1", "state": "running",
        "cancel_requested": False,
    }), encoding="utf-8")
    waits = []
    worker = HostJobWorker(
        state_dir, policy, "controller-run-1", 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,)),
        meminfo_reader=lambda: "MemTotal: 16384000 kB\nMemAvailable: 8192000 kB\n",
        pressure_reader=lambda _path: "some avg10=26 total=0\nfull avg10=0 total=0\n",
        waiter=waits.append,
    )
    worker.request = {"resources": {"declared_peak_bytes": 2 * 1024 * 1024}}
    memory_lock = os.open(state_dir / "memory-admit.lock", os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(memory_lock, fcntl.LOCK_EX)

    def release_after_wait(seconds):
        waits.append(seconds)
        fcntl.flock(memory_lock, fcntl.LOCK_UN)

    worker.waiter = release_after_wait
    ticket = worker._memory_admission()
    assert ticket >= 0 and waits == [10]
    os.close(ticket)
    os.close(memory_lock)

    waits.clear()
    worker.waiter = waits.append
    worker._save_state(cancel_requested=False)
    worker._memory_admission()
    assert waits == []

    waits.clear()
    worker.pressure_reader = lambda _path: "some avg10=26 total=0\nfull avg10=0 total=0\n"
    with pytest.raises(AdmissionError, match="PSI above"):
        worker._wait_for_psi()
    assert len(waits) == 30

    waits.clear()
    def cancel_wait(seconds):
        waits.append(seconds)
        worker._save_state(cancel_requested=True, cancel_reason="cancelled in PSI wait")
    worker.waiter = cancel_wait
    with pytest.raises(AdmissionError, match="cancelled in PSI wait"):
        worker._wait_for_psi()

    worker.request = {"resources": {"declared_peak_bytes": 1}}
    assert worker._memory_admission() is None

    memory_path = state_dir / "memory-admit.lock"
    memory_path.unlink()
    memory_path.symlink_to(job_dir / "state.json")
    worker.request = {"resources": {"declared_peak_bytes": 2 * 1024 * 1024}}
    with pytest.raises(AdmissionError, match="memory admission ticket"):
        worker._memory_admission()


def test_seed_store_preflight_reports_refusals_and_unpacks_only_untracked_data(tmp_path):
    archive = _seed_archive("store/value.txt", b"seed value")
    digest = hashlib.sha256(archive).hexdigest()
    sidecar = f"{digest}  assay-seed-0.tgz\n".encode("ascii")

    class _SeedRunner:
        def __init__(self, *, tracked=b"", helper_status=0):
            self.tracked = tracked
            self.helper_status = helper_status

        def run(self, argv, **_kwargs):
            if argv[:4] == ["git", "-C", str(worker.repo_root / worker.checkout_rel), "ls-files"]:
                return CommandResult(0, self.tracked, b"")
            return CommandResult(127, b"", b"unexpected command")

        def run_with_input(self, argv, *, cwd_fd, source_fd, **_kwargs):
            if self.helper_status:
                return CommandResult(self.helper_status, b"", b"helper seed failure")
            saved_cwd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
            saved_stdin = os.dup(0)
            read_fd = write_fd = -1
            stdout, stderr = io.StringIO(), io.StringIO()
            try:
                os.fchdir(cwd_fd)
                read_fd, write_fd = os.pipe()
                content = bytearray()
                while True:
                    chunk = os.read(source_fd, 4096)
                    if not chunk:
                        break
                    content.extend(chunk)
                os.write(write_fd, content)
                os.close(write_fd)
                write_fd = -1
                os.dup2(read_fd, 0)
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    status = worker_main(argv[6:])
            finally:
                os.dup2(saved_stdin, 0)
                os.fchdir(saved_cwd)
                os.close(saved_stdin)
                os.close(saved_cwd)
                if read_fd >= 0:
                    os.close(read_fd)
                if write_fd >= 0:
                    os.close(write_fd)
            return CommandResult(status, stdout.getvalue().encode(), stderr.getvalue().encode())

    scenarios = tmp_path / "seed-scenarios"
    scenarios.mkdir()
    none_directory = scenarios / "none"
    none_directory.mkdir()
    worker, _runner, _job_dir, _checkout = _ready_worker(none_directory)
    worker.request["stores"] = {"seed": None}
    worker._seed_stores()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    def prepared(name, runner=None):
        directory = scenarios / name
        directory.mkdir()
        runner_value = _SeedRunner() if runner is None else runner
        made, _unused, _job, checkout = _ready_worker(directory, runner_value)
        return made, checkout

    worker, _checkout = prepared("invalid")
    worker.request["stores"] = {"seed": {"path": "../unsafe"}}
    with pytest.raises(AdmissionError, match="invalid-descriptor"):
        worker._seed_stores()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    worker, _checkout = prepared("missing")
    worker.request["stores"] = {"seed": {"path": "store", "sha256": digest, "bytes": len(archive)}}
    with pytest.raises(AdmissionError, match="checksum"):
        worker._seed_stores()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    def upload(worker_value):
        upload_root = worker_value.state_dir / "uploads" / "controller"
        archive_dir = upload_root / "assay-seed-0.tgz"
        checksum_dir = upload_root / "assay-seed-0.tgz.sha256"
        archive_dir.mkdir(parents=True)
        checksum_dir.mkdir()
        (archive_dir / digest).write_bytes(archive)
        checksum_hash = hashlib.sha256(sidecar).hexdigest()
        (checksum_dir / checksum_hash).write_bytes(sidecar)

    worker, _checkout = prepared("tracked", _SeedRunner(tracked=b"store/file\n"))
    upload(worker)
    worker.request["stores"] = {"seed": {"path": "store", "sha256": digest, "bytes": len(archive)}}
    with pytest.raises(AdmissionError, match="tracked-files"):
        worker._seed_stores()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    worker, _checkout = prepared("helper-fails", _SeedRunner(helper_status=1))
    upload(worker)
    worker.request["stores"] = {"seed": {"path": "store", "sha256": digest, "bytes": len(archive)}}
    with pytest.raises(AdmissionError, match="helper seed failure"):
        worker._seed_stores()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    worker, checkout = prepared("success")
    upload(worker)
    worker.request["stores"] = {"seed": {"path": "store", "sha256": digest, "bytes": len(archive)}}
    worker._seed_stores()
    assert (checkout / "store" / "value.txt").read_bytes() == b"seed value"
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


@pytest.mark.parametrize("mode", ["host", "ephemeral", "exec"])
def test_run_lane_builds_argv_environment_and_records_child_status(tmp_path, mode):
    lifecycle = []
    captured = {}
    request = _submit()
    request.update(extra_argv=["--verbose"], base="refs/remote-gate/base")

    class _LaneProcess:
        pid = 861

        def __init__(self):
            self.statuses = [None, 0]

        def poll(self):
            status = self.statuses.pop(0)
            lifecycle.append(("poll", status))
            return status

        def wait(self):
            return 0

    class _LaneRunner:
        def run(self, argv, *, cwd_fd, env, timeout=None):
            if len(argv) > 6 and argv[1:4] == ["-I", "-P", "-c"]:
                saved = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
                out, err = io.StringIO(), io.StringIO()
                try:
                    os.fchdir(cwd_fd)
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        status = worker_main(argv[6:])
                finally:
                    os.fchdir(saved)
                    os.close(saved)
                return CommandResult(status, out.getvalue().encode(), err.getvalue().encode())
            return CommandResult(0, b"", b"")

        def start(self, argv, *, cwd_fd, env, output_fd):
            captured.update(argv=list(argv), env=dict(env), cwd_fd=cwd_fd)
            event_path = Path(argv[argv.index("--event-file") + 1])
            event_path.write_text(json.dumps({
                "api": "fleet-host-agent/1", "job_id": request["job_id"],
                "event": "lane-verdict", "lane": request["lane"],
                "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
            }) + "\n", encoding="utf-8")
            os.write(output_fd, b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n")
            lifecycle.append("start")
            return _LaneProcess()

    worker, _runner, job_dir, checkout = _ready_worker(
        tmp_path, _LaneRunner(), request=request, waiter=lifecycle.append,
    )
    os.close(worker.project_fd)
    worker.project_fd = -1
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),), str(tmp_path))
    worker._save_state(lane_mode=mode, runner_name="persistent-runner" if mode == "exec" else None)
    status = worker._run_lane("/usr/bin/run-gate", mode, {"image": "tester:local", "runner_name": "persistent-runner"}, None)
    assert status == 0
    assert captured["argv"] == [
        "/usr/bin/run-gate", request["lane"], "--verbose", "--base", "refs/remote-gate/base",
        "--retain-lane-container", "--event-file", str(worker.event_path), "--job-id", request["job_id"],
    ]
    assert captured["env"]["RUN_GATE_JOB"] == request["job_id"]
    assert "RUN_GATE_EXPECTED_RUNNER" not in captured["env"]
    if mode == "ephemeral":
        assert captured["env"]["RUN_GATE_TESTER_UNIFIED_IMAGE"] == "tester:local"
        assert captured["env"]["CGROUP_PARENT_DEV_GATES"] == "test-gates.slice"
    else:
        assert "RUN_GATE_TESTER_UNIFIED_IMAGE" not in captured["env"]
        assert "CGROUP_PARENT_DEV_GATES" not in captured["env"]
    state = worker._state()
    assert state["lane_process_status"] == 0 and state["lane_may_be_live"] is False
    assert state["lane_status_owner"] == "worker"
    assert any(item == ("poll", None) for item in lifecycle)
    assert (checkout / "run-gate.toml").is_dir() is False
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


def test_lane_event_follower_persists_container_observation_before_child_exit(tmp_path):
    container_id = "f" * 64
    request = _submit()
    request.update(sha=SHA, project=".", lane="r0-r1", extra_argv=[], base=None)
    lifecycle = []

    class _Process:
        pid = 862

        def __init__(self):
            self.polls = 0

        def poll(self):
            self.polls += 1
            return 0 if self.polls == 3 else None

    class _Runner:
        def start(self, _argv, *, cwd_fd, env, output_fd):
            return _Process()

    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path, _Runner(), request=request)
    os.close(worker.project_fd)
    worker.project_fd = -1
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),), str(tmp_path))
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment = 'tester'\n\n"
        "[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n",
        encoding="utf-8",
    )
    expected_source = str(worker.repo_root / worker.checkout_rel)

    class _Docker:
        def inspect(self, target):
            lifecycle.append(("inspect", target))
            return {
                "Id": container_id,
                "State": {"Running": True},
                "Mounts": [{"Type": "bind", "Source": expected_source, "Destination": "/workspace"}],
                "Config": {"Labels": {
                    "run-gate.repo": request["repo"], "run-gate.project": ".",
                    "run-gate.lane": "r0-r1", "run-gate.commit": SHA,
                    "run-gate.name-schema": "2", "run-gate.started": "2026-11-27T00:00:00Z",
                    "run-gate.job": request["job_id"],
                }},
            }

    worker.docker = _Docker()

    def helper(mode, *args, cwd_fd=None):
        assert mode == "prepare-event"
        executor_worker_module._prepare_event(cwd_fd, args[1])
        return CommandResult(0)

    worker._helper = helper
    save = worker._retry_state_save

    def record(**updates):
        if "lane_event_observations" in updates:
            lifecycle.append("observation-saved")
        if "lane_process_status" in updates:
            lifecycle.append("exit-status-saved")
        return save(**updates)

    worker._retry_state_save = record
    waits = []

    def waiter(duration):
        waits.append(duration)
        if len(waits) == 1:
            worker.event_path.write_text(json.dumps({
                "api": "fleet-host-agent/1", "job_id": request["job_id"],
                "event": "lane-started", "lane": "r0-r1", "container_id": container_id,
                "image_id": None, "adopted": False,
            }) + "\n", encoding="utf-8")

    worker.waiter = waiter
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    try:
        assert worker._run_lane("/usr/bin/run-gate", "ephemeral", {
            "image": "tester:local", "runner_name": None,
        }, None) == 0
        state = worker._state()
        assert state["lane_event_observations"][0]["binding"]["id"] == container_id
        assert lifecycle.index("observation-saved") < lifecycle.index("exit-status-saved")
        assert lifecycle[0] == ("inspect", container_id)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize(
    "mode,guard,client,signal_error,expected",
    [
        ("host", False, None, None, "sent"),
        ("host", True, None, None, "refused"),
        ("host", None, None, None, "refused"),
        ("exec", False, None, None, "refused"),
        ("host", False, None, ProcessLookupError(), "process-already-exited"),
        ("host", False, None, OSError("no permission"), "failed"),
    ],
)
def test_worker_owned_cancel_signals_only_after_guard_handshake(
    tmp_path, mode, guard, client, signal_error, expected,
):
    request = _submit()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, request=request)
    worker._save_state(lane_mode=mode, guard={"present": guard}, cancel_requested=True)
    calls = []

    class _Signals:
        def terminate_group(self, pid):
            calls.append(("term", pid))
            if signal_error is not None:
                raise signal_error

    if client is not None:
        worker.thrashguard_client = client
    worker.process_signals = _Signals()
    worker.runner_process = type("Process", (), {"pid": 88})()
    worker._request_worker_stop(worker.runner_process)
    state = worker._state()
    if expected == "sent":
        assert state["stop_signal"] == "sent" and calls == [("term", 88)]
    elif expected == "process-already-exited":
        assert state["stop_signal"] == expected
    elif expected == "failed":
        assert state["stop_signal"] == "failed" and "TERM failed" in state["reason"]
    else:
        assert state["cancel_refused"] is True
        assert calls == []
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


def test_worker_cancel_deregisters_guard_before_term_and_handles_deregister_errors(tmp_path):
    request = _submit()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, request=request)
    worker._save_state(lane_mode="host", guard={"present": True}, cancel_requested=True)
    calls = []

    class _Guard:
        def deregister(self, job_id):
            calls.append(("deregister", job_id))

    class _Signals:
        def terminate_group(self, pid):
            calls.append(("term", pid))

    worker.thrashguard_client = _Guard()
    worker.process_signals = _Signals()
    worker.runner_process = type("Process", (), {"pid": 89})()
    worker._request_worker_stop(worker.runner_process)
    assert calls == [("deregister", worker.job_id), ("term", 89)]
    assert worker._state()["guard_deregistered"] is True
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)

    scenario = tmp_path / "deregister-error"
    scenario.mkdir()
    worker, _runner, _job_dir, _checkout = _ready_worker(scenario, request=request)
    worker._save_state(lane_mode="host", guard={"present": True}, cancel_requested=True)

    class _BadGuard:
        def deregister(self, _job_id):
            raise OSError("guard unavailable")

    class _NoSignals:
        def terminate_group(self, _pid):
            pytest.fail("TERM must wait for successful guard deregistration")

    worker.thrashguard_client = _BadGuard()
    worker.process_signals = _NoSignals()
    worker.runner_process = type("Process", (), {"pid": 90})()
    worker._request_worker_stop(worker.runner_process)
    assert worker._state()["cancel_refused"] is True
    assert "deregister-failed" in worker._state()["reason"]
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


def test_worker_keeps_charge_if_lane_start_outcome_is_uncertain(tmp_path):
    class StopRetry(BaseException):
        pass

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    request = worker.request
    request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    worker._prerequisites = lambda: ("/usr/bin/run-gate", "25.0.1", {
        "lane": {}, "environment": {"mode": "host"}, "runner_name": None,
    })
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    finalized = []
    waits = []

    def bounded_wait(seconds):
        waits.append(seconds)
        raise StopRetry("uncertain start must not wait for an unwritable process status")

    def start_attempt(_binary, _mode, _facts, _memory_lock_fd):
        worker._save_state(state="lane-starting", lane_may_be_live=True, lane_start_attempted=True)
        raise RuntimeError("start outcome interrupted")

    worker._run_lane = start_attempt
    worker._finish_unstarted = lambda *_args: finalized.append("unstarted")
    worker._finalize_lane = lambda status: finalized.append(status) or status
    worker._complete_admission = lambda *_args: pytest.fail("uncertain lane start must retain the admission charge")

    def contain_wrong_retry(interrupted):
        raise interrupted

    # Prevent a regression from turning this test into an endless retry loop:
    # the correct path never waits, while an incorrect wait is re-raised.
    worker.waiter = bounded_wait
    worker._settle_worker_interruption = contain_wrong_retry
    result = worker.run()
    state = worker._state()
    assert result == int(executor_module.ExitCode.QUEUED_WITHDRAWN)
    assert waits == []
    assert state["state"] == "stopping" and state["lane_may_be_live"] is True
    assert state["reason"] == "lane-start-outcome-uncertain-no-worker-handle"
    assert state.get("lane_process_status") is None
    assert finalized == []
    assert worker.terminal_completed is False
    assert not (job_dir / "result.json").exists()


def test_worker_error_path_settles_before_reraising_baseexception(tmp_path):
    class StopCleanup(BaseException):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    finish_calls = []
    settled = []

    def interrupt_terminal_write(exit_code, reason):
        finish_calls.append((exit_code, reason))
        raise StopCleanup("terminal completion interrupted")

    worker._finish_unstarted = interrupt_terminal_write
    worker._settle_worker_interruption = lambda interrupted: settled.append(interrupted)
    worker._complete_admission = lambda *_args: pytest.fail("interrupted completion cannot release the charge")

    with pytest.raises(StopCleanup, match="terminal completion interrupted") as error:
        worker._handle_run_error(int(ExitCode.RUNNER_FAILURE), "pre-lane failure")

    assert len(finish_calls) == 1
    assert settled == [error.value]
    assert worker.terminal_completed is False


def test_worker_retries_transient_finalization_failure_after_lane_exit(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    worker._prerequisites = lambda: ("/usr/bin/run-gate", "25.0.1", {
        "lane": {}, "environment": {"mode": "host"}, "runner_name": None,
    })
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    worker._run_lane = lambda *_args: (worker._save_state(
        state="collecting", lane_process_status=0, lane_may_be_live=False,
    ) and 0)
    attempts = []

    def finalize_once_then_succeed(status):
        attempts.append(status)
        if len(attempts) == 1:
            raise OSError("temporary result-store failure")
        return status

    worker._finalize_lane = finalize_once_then_succeed
    waits = []
    worker.waiter = lambda seconds: waits.append(seconds)

    assert worker.run() == 0
    assert attempts == [0, 0]
    assert waits == [1]


def test_worker_baseexception_after_lane_exit_finalizes_before_reraising(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    worker._prerequisites = lambda: ("/usr/bin/run-gate", "25.0.1", {
        "lane": {}, "environment": {"mode": "host"}, "runner_name": None,
    })
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None

    def interrupt_after_exit(*_args):
        worker._save_state(state="collecting", lane_process_status=0, lane_may_be_live=False)
        raise KeyboardInterrupt("worker interrupted after lane exit")

    worker._run_lane = interrupt_after_exit
    finalized = []
    worker._finalize_lane = lambda status: finalized.append(status) or status

    with pytest.raises(KeyboardInterrupt, match="worker interrupted after lane exit"):
        worker.run()

    assert finalized == [0]


def test_worker_retries_finalization_if_baseexception_interrupts_the_terminal_write(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    worker._prerequisites = lambda: ("/usr/bin/run-gate", "25.0.1", {
        "lane": {}, "environment": {"mode": "host"}, "runner_name": None,
    })
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    worker._run_lane = lambda *_args: (worker._save_state(
        state="collecting", lane_process_status=0, lane_may_be_live=False,
    ) and 0)
    attempts = []

    def interrupt_once(status):
        attempts.append(status)
        if len(attempts) == 1:
            raise KeyboardInterrupt("terminal persistence interrupted")
        return status

    worker._finalize_lane = interrupt_once
    with pytest.raises(KeyboardInterrupt, match="terminal persistence interrupted"):
        worker.run()

    assert attempts == [0, 0]


def test_worker_baseexception_while_lane_live_stops_and_proves_exit_before_reraising(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._read_request = lambda: None
    worker._await_scope_confirmation = lambda: True
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    worker._prerequisites = lambda: ("/usr/bin/run-gate", "25.0.1", {
        "lane": {}, "environment": {"mode": "host"}, "runner_name": None,
    })
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    calls = []

    class _Process:
        pid = 515

        def poll(self):
            calls.append("poll")
            return None if calls.count("poll") < 3 else 0

    class _Signals:
        def terminate_group(self, pid):
            calls.append(("term", pid))

    process = _Process()
    worker.process_signals = _Signals()
    worker._follow_lane_events = lambda **_kwargs: None

    def interrupt_live_lane(*_args):
        worker.runner_process = process
        worker._save_state(
            state="lane-starting", lane_mode="host", lane_pid=process.pid,
            lane_may_be_live=True, lane_status_owner="worker",
        )
        raise KeyboardInterrupt("worker interrupted while lane is live")

    worker._run_lane = interrupt_live_lane
    worker.waiter = lambda _seconds: calls.append("wait")

    def finalize(status):
        calls.append(("finalize", status))
        return status

    worker._finalize_lane = finalize
    with pytest.raises(KeyboardInterrupt, match="worker interrupted while lane is live"):
        worker.run()

    assert calls == ["poll", "poll", ("term", 515), "wait", "poll", ("finalize", 0)]


def test_worker_interruption_while_waiting_for_scope_confirmation_finishes_only_after_confirm(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    confirmations = []
    finalized = []

    def confirm_after_interruption():
        confirmations.append(True)
        if len(confirmations) == 1:
            raise KeyboardInterrupt("scope wait interrupted")
        return True

    worker._await_scope_confirmation = confirm_after_interruption
    worker._finish_unstarted = lambda code, reason: finalized.append((code, reason)) or int(code)

    with pytest.raises(KeyboardInterrupt, match="scope wait interrupted"):
        worker.run()

    assert len(confirmations) == 2
    assert finalized and "interrupted before lane start" in finalized[0][1]


def test_worker_run_routes_pre_lane_refusal_to_terminal_completion(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: None
    worker.request["kind"] = "dev"
    worker._create_checkout = lambda: None
    worker._check_run_gate = lambda: None
    finalized = []
    worker._finish_unstarted = lambda code, reason: finalized.append((code, reason)) or int(code)
    assert worker.run() == int(executor_module.ExitCode.REFUSAL)
    assert finalized == [(executor_module.ExitCode.REFUSAL, "kind=dev is outside the C3b-1 lane executor")]


def test_worker_finish_unstarted_publishes_only_after_terminal_write_and_retries(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request_digest = "d" * 64
    worker.lock_fd = 77
    worker.checkout_rel = ""
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._collect = lambda: None
    waits = []
    worker.waiter = waits.append
    calls = []

    def complete(details):
        assert not (job_dir / "result.json").exists()
        assert (job_dir / "result-pending.json").is_file()
        calls.append(dict(details))
        if len(calls) == 1:
            raise AdmissionError(75, "injected durable terminal write failure")

    worker._complete_admission = complete
    assert worker._finish_unstarted(79, "Run-Gate prerequisite missing") == 79
    assert len(calls) == 2
    assert waits == [1]
    assert json.loads((job_dir / "result.json").read_text(encoding="utf-8"))["verdict"] == "ERROR"
    state = worker._state()
    assert state["state"] == "failed" and state["exit_code"] == 79
    assert state["result_sha256"] == hashlib.sha256((job_dir / "result.json").read_bytes()).hexdigest()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


@pytest.mark.parametrize(
    ("scenario", "reason"),
    [
        ("base-delete-failed", "cannot-delete-job-ref: refs/remote-gate/base"),
        ("delete-failed", "cannot-delete-seed-ref: refs/heads/main"),
        ("ref-survived", "seed-ref-resolves-after-deletion: origin/main"),
        ("query-failed", "cannot-prove-seed-ref-absent: main"),
    ],
)
def test_synchronize_job_refs_requires_proven_main_absence_without_request_base(tmp_path, scenario, reason):
    class _RefRunner:
        def __init__(self):
            self.calls = []
            self.starts = 0

        def run(self, argv, *, cwd_fd, env, timeout=None):
            self.calls.append(list(argv))
            if "update-ref" in argv and "-d" in argv:
                ref = argv[-1]
                if scenario == "base-delete-failed" and ref == "refs/remote-gate/base":
                    return CommandResult(1, b"", b"cannot delete ref")
                if scenario == "delete-failed" and ref == "refs/heads/main":
                    return CommandResult(1, b"", b"cannot delete ref")
                return CommandResult(0, b"", b"")
            if "rev-parse" in argv:
                reference = argv[-1].split("^{", 1)[0]
                if scenario == "query-failed":
                    return CommandResult(2, b"", b"repository unreadable")
                if scenario == "ref-survived" and reference == "origin/main":
                    return CommandResult(0, ("a" * 40 + "\n").encode(), b"")
                return CommandResult(1, b"", b"")
            raise AssertionError(f"unexpected runner command: {argv!r}")

        def start(self, *_args, **_kwargs):
            self.starts += 1
            raise AssertionError("lane start must not be reached")

    class _NoContainers:
        def job_containers(self, _job_id):
            return ()

        def inspect(self, _container_id):
            raise AssertionError("no container ids were returned")

        def remove_stopped(self, _container_id):
            return None

    runner = _RefRunner()
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, runner, docker=_NoContainers())
    worker.request.update(project=".", lane="r0-r1")
    worker.request.pop("base", None)
    worker.group = "controller"
    worker.request_digest = "a" * 64
    worker.scope_process_reader = lambda _unit: (os.getpid(),)
    worker._helper = lambda _mode, *_args, **_kwargs: CommandResult(0, b"", b"")
    worker._collect = lambda: {}
    worker._complete_admission = lambda _terminal: None
    try:
        with pytest.raises(AdmissionError, match=reason) as error:
            worker._synchronize_job_refs()
        status = worker._handle_run_error(error.value.exit_code, error.value.reason)
        terminal_state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
        result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
        assert status == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert terminal_state["state"] == "failed"
        assert terminal_state["verdict"] == result["verdict"] == "ERROR"
        assert reason in result["binding"]["reasons"]
        assert runner.starts == 0
        if scenario == "ref-survived":
            assert any("rev-parse" in command and "origin/main^{object}" in command for command in runner.calls)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_synchronize_job_refs_removes_stale_refs_and_requires_a_present_base(tmp_path):
    class _GitRunner:
        def run(self, argv, *, cwd_fd, env, timeout=None):
            cwd = os.readlink(f"/proc/self/fd/{cwd_fd}")
            answer = subprocess.run(argv, cwd=cwd, capture_output=True, check=False)
            return CommandResult(answer.returncode, answer.stdout, answer.stderr)

    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path, _GitRunner())
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(checkout)], check=True)
    (checkout / "file").write_text("commit\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(checkout), "add", "file"], check=True)
    subprocess.run([
        "git", "-C", str(checkout), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "seed",
    ], check=True)
    sha = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    blob = subprocess.run(
        ["git", "-C", str(checkout), "hash-object", "-w", str(checkout / "file")],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(["git", "-C", str(checkout), "update-ref", "refs/remotes/origin/main", blob], check=True)
    subprocess.run(["git", "-C", str(checkout), "update-ref", "refs/heads/main", sha], check=True)
    subprocess.run(["git", "-C", str(checkout), "update-ref", "refs/remote-gate/base", sha], check=True)
    subprocess.run(["git", "-C", str(checkout), "update-ref", "refs/remotes/origin/main", sha], check=True)
    worker.request.pop("base", None)
    worker._synchronize_job_refs()
    for ref in ("refs/remotes/origin/main", "refs/heads/main", "refs/remote-gate/base"):
        answer = subprocess.run(["git", "-C", str(checkout), "show-ref", "--verify", ref], check=False)
        assert answer.returncode != 0

    subprocess.run(["git", "-C", str(checkout), "update-ref", "refs/remotes/origin/main", sha], check=True)
    worker.request["base"] = sha
    worker._synchronize_job_refs()
    answer = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "--verify", "refs/remote-gate/base^{commit}"],
        check=True, capture_output=True, text=True,
    )
    assert answer.stdout.strip() == sha
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        answer = subprocess.run(["git", "-C", str(checkout), "show-ref", "--verify", ref], check=False)
        assert answer.returncode != 0

    worker.request["base"] = "missing-base"
    with pytest.raises(AdmissionError, match="cannot install requested base"):
        worker._synchronize_job_refs()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        os.close(fd)


@pytest.mark.parametrize("request_data, message", [
    ({"repo": "unknown", "sha": SHA}, "unknown repo"),
    ({"repo": "vbpub", "sha": "short"}, "not a full commit id"),
])
def test_worker_checkout_rechecks_repo_and_full_commit_before_path_operations(tmp_path, request_data, message):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.request = request_data
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._create_checkout()
        assert worker.repo_root_fd >= 0
    finally:
        os.close(worker.repo_root_fd)


def test_host_checkout_candidates_skip_symlinks_and_reset_failures_are_closed(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / SHA).mkdir()
    (repo / ("b" * 40)).symlink_to(repo / SHA, target_is_directory=True)

    class _Runner:
        def __init__(self):
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            if argv[0] == "git":
                return CommandResult(1, b"", b"git refused")
            return CommandResult(0)

    runner = _Runner()
    worker = _worker(tmp_path, runner)
    os.close(worker.repo_root_fd)
    worker.repo_root = repo
    worker.repo_root_fd = os.open(repo, os.O_RDONLY | os.O_DIRECTORY)
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.job_dir.mkdir(parents=True)
    try:
        assert worker._host_checkout_candidates() == [SHA]
        assert worker._reset_checkout("missing-seed") is False
        assert worker._reset_checkout(None) is False
        assert any(call[:2] == ["git", "init"] for call in runner.calls)
        assert sum(call[0] != "git" for call in runner.calls) == 3
    finally:
        os.close(worker.repo_root_fd)


def test_executor_remaining_directory_identity_and_state_open_refusals(tmp_path, monkeypatch):
    executor, policy, state_dir = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    assert executor.read_state(request["job_id"]) is None

    with pytest.raises(AdmissionError, match="has no state"):
        executor.request_stop(request["job_id"], "stop")

    jobs_dir = executor.jobs_dir
    executor.jobs_dir = tmp_path / "missing-jobs"
    with pytest.raises(AdmissionError, match="not a real directory"):
        executor._job_dir(request["job_id"], create=False)
    executor.jobs_dir = tmp_path / "jobs-link"
    executor.jobs_dir.symlink_to(jobs_dir, target_is_directory=True)
    with pytest.raises(AdmissionError, match="not a real directory"):
        executor._job_dir(request["job_id"], create=False)
    executor.jobs_dir = jobs_dir

    missing_job = "new-job"
    original_mkdir = Path.mkdir

    def fail_job_mkdir(path, *args, **kwargs):
        if path == jobs_dir / missing_job:
            raise OSError("directory unavailable")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_job_mkdir)
    with pytest.raises(AdmissionError, match="cannot create executor job directory"):
        executor._job_dir(missing_job, create=True)
    monkeypatch.setattr(Path, "mkdir", original_mkdir)
    (jobs_dir / "private-check").mkdir(mode=0o700)
    (jobs_dir / "private-check").chmod(0o755)
    with pytest.raises(AdmissionError, match="is not private"):
        executor._job_dir("private-check", create=False)

    state_path = job_dir / "state.json"
    real_open = os.open

    def deny_state_open(path, *args, **kwargs):
        if Path(path) == state_path:
            raise PermissionError("state read denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(executor_module.os, "open", deny_state_open)
    with pytest.raises(AdmissionError, match="cannot open executor state"):
        executor.read_state(request["job_id"])


def test_executor_absent_job_directory_answers_seventy_five_with_start_unknown(tmp_path, monkeypatch):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    job_id = request["job_id"]
    reason = (
        f"executor has no state for job {job_id!r}: the executor job directory does not exist, "
        "so whether the job started is unknown"
    )

    with pytest.raises(AdmissionError, match="does not exist") as refused:
        executor._job_dir(job_id, create=False)
    assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert refused.value.reason == reason

    with pytest.raises(AdmissionError, match="does not exist") as read:
        executor.read_state(job_id)
    assert read.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert read.value.reason == reason

    with pytest.raises(AdmissionError, match="does not exist") as stopped:
        executor.request_stop(job_id, "stop")
    assert stopped.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert stopped.value.reason == reason

    jobs_dir = executor.jobs_dir
    regular = jobs_dir / "file-job"
    regular.write_text("{}", encoding="utf-8")
    # Private permission bits, so only the file type can refuse this entry.
    regular.chmod(0o600)
    with pytest.raises(AdmissionError, match="is not private") as not_a_directory:
        executor._job_dir("file-job", create=False)
    assert not_a_directory.value.exit_code == ExitCode.REFUSAL

    real_stat = Path.stat
    unreadable = jobs_dir / "unreadable-job"

    def deny_job_stat(path, *args, **kwargs):
        if path == unreadable:
            raise PermissionError("job directory stat denied")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_job_stat)
    with pytest.raises(AdmissionError, match="cannot inspect executor job directory") as unreadable_dir:
        executor._job_dir("unreadable-job", create=False)
    assert unreadable_dir.value.exit_code == ExitCode.REFUSAL
    assert state_dir.is_dir()


def test_executor_absent_state_record_answers_seventy_five_with_its_own_reason(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    job_dir = _durable_job(state_dir, request)
    assert executor.read_state(request["job_id"]) is None

    with pytest.raises(AdmissionError, match="has no state") as missing:
        executor.request_stop(request["job_id"], "stop")
    assert missing.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert "does not exist" not in missing.value.reason

    with pytest.raises(AdmissionError, match="does not exist") as absent:
        executor.read_state(request["job_id"].replace("controller-run-1", "another-run"))
    assert absent.value.reason != missing.value.reason

    (job_dir / "state.json").write_text(
        '{"schema":"wrong","job_id":"controller-run-1"}', encoding="utf-8",
    )
    with pytest.raises(AdmissionError, match="invalid identity") as tampered:
        executor.read_state(request["job_id"])
    assert tampered.value.exit_code == ExitCode.QUEUED_WITHDRAWN
    assert tampered.value.reason not in {missing.value.reason, absent.value.reason}


def test_executor_uses_default_user_resolution_and_handles_guard_probe_failure(tmp_path, monkeypatch):
    policy, _checkout = _policy(tmp_path)
    resolved = RunnerIdentity(policy.runner_user, 1001, 1002, (1002,))
    monkeypatch.setattr(executor_module, "_resolve_system_user", lambda username: resolved)
    executor = HostJobExecutor(
        tmp_path / "state", policy,
        scope_launcher=_Scope(),
        guard_presence=lambda: (_ for _ in ()).throw(OSError("guard facts unavailable")),
    )
    assert executor._resolve_runner() == resolved

    state_dir = tmp_path / "state"
    jobs_dir = state_dir / "jobs"
    jobs_dir.mkdir(parents=True)
    jobs_dir.chmod(0o700)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()
    state = executor.start(request, handle)
    assert state["guard"] == {"present": None, "reason": "not-collected"}
    assert handle.handed_off


def test_systemd_scope_launcher_handles_closed_pipe_and_query_deadline(monkeypatch):
    read_fd, write_fd = os.pipe()
    real_close = os.close
    failed_close = {write_fd: False}

    def close_once(fd):
        if fd == write_fd and not failed_close[fd]:
            failed_close[fd] = True
            raise OSError("injected close race")
        real_close(fd)

    def popen(_argv, **kwargs):
        os.write(kwargs["pass_fds"][1], b"515\n")
        return type("WorkerProcess", (), {"pid": 515, "wait": lambda _self: 0})()

    monkeypatch.setattr(executor_module.os, "close", close_once)
    launcher = SystemdScopeLauncher(
        1, popen=popen, reaper_start=lambda _wait: None,
        run=lambda argv, **_kwargs: (_ for _ in ()).throw(subprocess.TimeoutExpired(argv, 1)),
        pid_cgroup=lambda _pid: "/unit.scope",
        monotonic=iter((0.0, 0.0, 0.0, 2.0)).__next__,
    )
    try:
        with pytest.raises(AdmissionError, match="cannot confirm job scope"):
            launcher.launch("unit.scope", ["worker"], 8, read_fd, write_fd)
    finally:
        real_close(read_fd)
        real_close(write_fd)


def test_executor_atomic_state_cleanup_ignores_missing_temporary(tmp_path, monkeypatch):
    def remove_then_fail(source, _destination):
        Path(source).unlink()
        raise OSError("rename source raced away")

    monkeypatch.setattr(executor_module.os, "replace", remove_then_fail)
    with pytest.raises(AdmissionError, match="cannot persist executor state"):
        _atomic_json(tmp_path / "state.json", {"state": "running"})
    assert list(tmp_path.iterdir()) == []


def test_executor_lock_open_failure_and_post_confirmation_handoff_failure(tmp_path, monkeypatch):
    lock_dir = tmp_path / "lock-open"
    lock_dir.mkdir()
    real_open = os.open

    def fail_lock_open(path, *args, **kwargs):
        if Path(path).name == "state.lock":
            raise PermissionError("lock file denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(executor_module.os, "open", fail_lock_open)
    with pytest.raises(AdmissionError, match="cannot lock executor state"):
        with _job_state_lock(lock_dir):
            pytest.fail("body must not run without a lock descriptor")
    monkeypatch.setattr(executor_module.os, "open", real_open)

    handoff_root = tmp_path / "handoff"
    handoff_root.mkdir()
    executor, _policy_value, state_dir = _executor(handoff_root)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)

    class _FailingHandoff(_Handle):
        def handoff(self):
            raise RuntimeError("handoff was not acknowledged")

    created_pipes = []
    real_pipe = os.pipe
    real_close = os.close

    def capture_pipe():
        pair = real_pipe()
        created_pipes.extend(pair)
        return pair

    monkeypatch.setattr(executor_module.os, "pipe", capture_pipe)
    failures = set()

    def close_once(fd):
        if fd in created_pipes and fd not in failures:
            failures.add(fd)
            raise OSError("descriptor already closed")
        real_close(fd)

    monkeypatch.setattr(executor_module.os, "close", close_once)
    with pytest.raises(RuntimeError, match="handoff was not acknowledged"):
        executor.start(request, _FailingHandoff())
    durable = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert durable["start_confirmed"] is True
    assert "start_error" not in durable
    assert failures == set(created_pipes)
    monkeypatch.setattr(executor_module.os, "close", real_close)
    for fd in created_pipes:
        real_close(fd)


def test_request_validation_rejects_root_repository_and_bad_components(tmp_path):
    policy, _checkout = _policy(tmp_path)
    request = _submit()
    for project in ("/absolute", "one//two", "one/../two", "one\\two"):
        candidate = dict(request, project=project)
        with pytest.raises(AdmissionError, match="project"):
            validate_job_request(candidate, policy)
    original_roots = policy.repo_roots
    object.__setattr__(policy, "repo_roots", {request["repo"]: Path("/")})
    try:
        with pytest.raises(AdmissionError, match="repo root"):
            validate_job_request(request, policy)
    finally:
        object.__setattr__(policy, "repo_roots", original_roots)


def test_executor_confirmation_state_disappearing_keeps_the_charge(tmp_path):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()
    executor.read_state = lambda _job_id: None
    with pytest.raises(AdmissionError, match="state disappeared"):
        executor.start(request, handle)
    saved = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert saved["start_confirmed"] is False
    assert handle.live and not handle.handed_off


@pytest.mark.parametrize("failure", ["cleanup-lock", "pipe-create"])
def test_executor_start_refusal_preserves_durable_request_when_cleanup_cannot_lock(tmp_path, monkeypatch, failure):
    executor, _policy_value, state_dir = _executor(tmp_path)
    request = _submit()
    request["sha"] = SHA
    job_dir = _durable_job(state_dir, request)
    handle = _Handle()
    original_lock = executor_module._job_state_lock
    lock_calls = []

    @contextlib.contextmanager
    def fail_cleanup_lock(path):
        lock_calls.append(path)
        if len(lock_calls) > 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "cleanup lock unavailable")
        with original_lock(path):
            yield

    monkeypatch.setattr(executor_module, "_job_state_lock", fail_cleanup_lock)
    if failure == "cleanup-lock":
        executor.scope_launcher = type("FailedScope", (), {
            "launch": lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("scope failed")),
        })()
    else:
        monkeypatch.setattr(
            executor_module.os, "pipe",
            lambda: (_ for _ in ()).throw(OSError("pipe unavailable")),
        )
    with pytest.raises((AdmissionError, OSError, RuntimeError)):
        executor.start(request, handle)
    assert len(lock_calls) == 2
    assert json.loads((job_dir / "state.json").read_text(encoding="utf-8"))["start_confirmed"] is False
    assert handle.live and not handle.handed_off


def test_executor_scope_launch_error_ignores_handshake_close_race(tmp_path, monkeypatch):
    read_fd, write_fd = os.pipe()
    real_close = os.close

    def close_write_with_error(fd):
        if fd == write_fd:
            raise OSError("already closed")
        real_close(fd)

    monkeypatch.setattr(executor_module.os, "close", close_write_with_error)
    try:
        with pytest.raises(AdmissionError, match="cannot start job scope"):
            SystemdScopeLauncher(
                1, popen=lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("not installed")),
            ).launch("unit.scope", ["worker"], 8, read_fd, write_fd)
    finally:
        monkeypatch.setattr(executor_module.os, "close", real_close)
        real_close(read_fd)
        real_close(write_fd)


def test_worker_safe_file_archive_and_tar_refusal_matrix(tmp_path, monkeypatch):
    root = tmp_path / "safe-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        ordinary = root / "ordinary"
        ordinary.write_bytes(b"abc")
        assert executor_worker_module._read_regular(ordinary) == b"abc"
        with pytest.raises(AdmissionError, match="exceeds"):
            executor_worker_module._read_regular(ordinary, limit=2)
        with pytest.raises(AdmissionError, match="cannot open"):
            executor_worker_module._read_regular(root / "missing")
        with pytest.raises(AdmissionError, match="not a regular file"):
            executor_worker_module._read_regular(root)
        (root / "link").symlink_to(ordinary)
        with pytest.raises(AdmissionError, match="cannot open"):
            executor_worker_module._read_regular(root / "link")

        with pytest.raises(AdmissionError, match="absolute non-escaping"):
            executor_worker_module._open_absolute_directory(Path("relative"))
        with pytest.raises(AdmissionError, match="absolute non-escaping"):
            executor_worker_module._open_absolute_directory(Path("/tmp/../etc"))
        outside = tmp_path / "outside"
        outside.mkdir()
        (root / "directory-link").symlink_to(outside, target_is_directory=True)
        with pytest.raises(AdmissionError, match="contains a symlink"):
            executor_worker_module._open_absolute_directory(root / "directory-link")

        nested = root / "nested"
        nested.mkdir()
        os.mkfifo(nested / "fifo")
        entries, reason = executor_worker_module._tree_entries(root_fd, "nested", reject_special=True)
        assert reason == "special-file" and entries == []

        output_fd = os.open(root / "changed.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            with pytest.raises(OSError, match="source changed"):
                executor_worker_module._write_archive(root_fd, output_fd, [("ordinary", False, 4)])
        finally:
            os.close(output_fd)

        (root / "store-dir").mkdir()
        (root / "store-dir" / "value").write_bytes(b"data")
        (root / "not-a-dir").write_text("file", encoding="utf-8")
        monkeypatch.setattr(executor_worker_module, "_STORE_MAX_BYTES", 8)
        store_fd = os.open(root / "store-ok.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            outcome = executor_worker_module._archive_store(
                root_fd, store_fd, ["not-a-dir/child", "store-dir"],
            )
            assert outcome["status"] == "collected"
            assert outcome["stores"][0]["reason"] == "not-a-directory"
            assert outcome["stores"][1]["status"] == "collected"
            assert executor_worker_module._verify_archive_fd(
                store_fd, kind="store", store_path="store-dir",
            ) > 0
        finally:
            os.close(store_fd)
    finally:
        os.close(root_fd)

    def make_archive(path, members):
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_TRUNC, 0o600)
        with os.fdopen(os.dup(fd), "wb") as stream:
            with tarfile.open(fileobj=stream, mode="w:gz") as archive:
                for name, kind, content in members:
                    item = tarfile.TarInfo(name)
                    if kind == "dir":
                        item.type = tarfile.DIRTYPE
                        item.size = 0
                        archive.addfile(item)
                    elif kind == "symlink":
                        item.type = tarfile.SYMTYPE
                        item.linkname = "target"
                        archive.addfile(item)
                    else:
                        payload = content
                        item.size = len(payload)
                        archive.addfile(item, io.BytesIO(payload))
        os.lseek(fd, 0, os.SEEK_SET)
        return fd

    cases = [
        (("../escape", "file", b"x"), "unsafe member"),
        (("unexpected/file", "file", b"x"), "unexpected path"),
        ((".assay/oversized.log", "file", b"x" * executor_worker_module._ARTIFACT_MAX_BYTES), "oversized file"),
        ((".assay/link", "symlink", b""), "unsafe member"),
    ]
    for index, (member, message) in enumerate(cases):
        fd = make_archive(tmp_path / f"artifact-{index}.tgz", [member])
        try:
            with pytest.raises(AdmissionError, match=message):
                executor_worker_module._verify_archive_fd(fd, kind="artifacts")
        finally:
            os.close(fd)

    for index, members in enumerate((
        [("elsewhere/file", "file", b"x")],
        [("store/file", "file", b"12345")],
        [("store/file", "file", b"x"), ("store/file", "file", b"y")],
    )):
        fd = make_archive(tmp_path / f"store-{index}.tgz", members)
        try:
            if index == 1:
                monkeypatch.setattr(executor_worker_module, "_STORE_MAX_BYTES", 4)
                message = "uncompressed limit"
            else:
                message = "unexpected path" if index == 0 else "unsafe member"
            with pytest.raises(AdmissionError, match=message):
                executor_worker_module._verify_archive_fd(fd, kind="store", store_path="store")
        finally:
            os.close(fd)


def test_worker_config_version_and_event_preparation_refusals(tmp_path):
    root = tmp_path / "config-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        (root / "invalid-utf8.toml").write_bytes(b"\xff")
        with pytest.raises(AdmissionError, match="unreadable"):
            executor_worker_module._parse_toml_fd(root_fd, "invalid-utf8.toml")
        (root / "large.toml").write_bytes(b"x" * (1024 * 1024 + 1))
        with pytest.raises(AdmissionError, match="exceeds 1 MiB"):
            executor_worker_module._parse_toml_fd(root_fd, "large.toml")
        (root / "run-gate.root.toml").write_text(
            "[lanes.root]\nenvironment='host-env'\n[lanes.noenv]\nenvironment=''\n"
            "[environments.host-env]\nmode='host'\n",
            encoding="utf-8",
        )
        lane, environment = executor_worker_module._lane_environment(root_fd, ".", "root")
        assert lane["environment"] == "host-env" and environment["mode"] == "host"
        with pytest.raises(AdmissionError, match="no environment"):
            executor_worker_module._lane_environment(root_fd, ".", "noenv")
        (root / "ciu.global.toml").write_text("[deploy]\nnetwork_name='plain'\n", encoding="utf-8")
        with pytest.raises(AdmissionError, match="no persistent runner"):
            executor_worker_module._exec_container_name(root_fd, "gate", {})
    finally:
        os.close(root_fd)

    assert executor_worker_module._version_from_output(b"") is None
    assert executor_worker_module._version_from_output(b"\xff") is None
    assert executor_worker_module._version_from_output(b"run-gate version unavailable\n") is None
    assert _version_key("1.2.0a1")[1] < _version_key("1.2.0b1")[1]
    assert _version_key("1.2.0.post1")[1] == 4
    assert _version_key("1.2.0.dev1")[1] == 0

    event_parent = tmp_path / "events"
    event_parent.mkdir()
    event_root_fd = os.open(event_parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        executor_worker_module._prepare_event(event_root_fd, "repo/job.jsonl")
        event = event_parent / "repo" / "job.jsonl"
        assert event.stat().st_mode & 0o777 == 0o600
        assert event.read_bytes() == b""
    finally:
        os.close(event_root_fd)


@pytest.mark.parametrize("mode", ["host", "exec"])
def test_worker_host_and_exec_prerequisites_bind_the_persistent_runner(tmp_path, mode):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='runner'\n"
        "[environments.runner]\nmode='" + mode + "'\ncontainer_name='persistent-runner'\n",
        encoding="utf-8",
    )

    class _Runner:
        def run(self, argv, **_kwargs):
            if argv[1:] == ["--retain-lane-container"]:
                return _RETAIN_PROBE
            if argv[1:] == ["--version"]:
                return CommandResult(0, b"run-gate 25.11.0\n")
            return CommandResult(0)

    class _Docker:
        def inspect(self, name):
            assert name == "persistent-runner"
            return {"Id": "a" * 64, "State": {"Running": True}}

    worker = _worker(tmp_path, _Runner())
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1"}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.docker = _Docker()
    try:
        _binary, found_mode, facts = worker._prerequisites()
        assert found_mode == mode
        if mode == "exec":
            assert facts["runner_name"] == "persistent-runner"
            assert facts["container_name"] == "persistent-runner"
        else:
            assert facts["runner_name"] is None
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("result, message", [
    ("raise", "admission show failed"),
    (CommandResult(1, b"no"), r"failed \(rc 1\)"),
    (CommandResult(0, b"unrelated output"), "printed no enabled"),
    ("missing-cap", "publishes no gates cap"),
])
def test_worker_admission_show_failures_refuse_prerequisites(tmp_path, result, message):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "run-gate.toml").write_text(
        "[admission]\nenabled=true\n[lanes.r0-r1]\nenvironment='host'\n"
        "[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )

    class _Runner:
        def run(self, argv, **_kwargs):
            if argv[1:] == ["--retain-lane-container"]:
                return _RETAIN_PROBE
            if argv[1:] == ["--version"]:
                return CommandResult(0, b"run-gate 25.11.0\n")
            if result == "raise":
                raise OSError("admission provider offline")
            if result == "missing-cap":
                return CommandResult(0, b"admission: enabled=true\n")
            return result

    worker = _worker(tmp_path, _Runner())
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1"}
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._prerequisites()
    finally:
        os.close(worker.checkout_fd)
        os.close(worker.repo_root_fd)


def test_worker_lane_user_variants_and_declared_base_refusals(tmp_path):
    class _Docker:
        def __init__(self):
            self.checked = []

        def check_passwd(self, image, user, job_id, *, expected_gid=None):
            self.checked.append((image, user, job_id, expected_gid))

    worker = _worker(tmp_path, _VersionRunner({}))
    docker = _Docker()
    worker.docker = docker
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    try:
        worker._check_lane_user("image", {"Config": {"User": "runner"}}, {})
        worker._check_lane_user("image", {}, {"user": "1001:1002"})
        worker._check_lane_user("image", {}, {"user": "0:0"})
        assert docker.checked == [
            ("image", "runner", worker.job_id, None),
            ("image", "1001", worker.job_id, 1002),
        ]
        with pytest.raises(AdmissionError, match="gid is invalid"):
            worker._check_lane_user("image", {}, {"user": "1001:bad"})
        worker.runner_identity = RunnerIdentity("root", 0, 0, (0,))
        with pytest.raises(AdmissionError, match="invoker resolves to uid 0"):
            worker._check_lane_user("image", {}, {"user": "invoker"})

        for lane in ({"base": "-bad"}, {"base": ""}):
            with pytest.raises(AdmissionError, match="invalid comparison base"):
                worker._check_declared_base(lane)
        worker._run = lambda *_args, **_kwargs: CommandResult(1)
        with pytest.raises(AdmissionError, match="missing from the host checkout"):
            worker._check_declared_base({"base": "missing"})
        worker._check_declared_base({})
    finally:
        os.close(worker.repo_root_fd)


def test_worker_select_run_gate_retries_bad_discovery_and_rejects_unusable_tools(tmp_path):
    from fleetd.executor_worker import _RG_FALLBACK

    class _Runner:
        def __init__(self, responses):
            self.responses = list(responses)
            self.calls = []

        def run(self, argv, **_kwargs):
            if argv[1:] == ["--retain-lane-container"]:
                return _RETAIN_PROBE
            self.calls.append(list(argv))
            response = self.responses.pop(0)
            if isinstance(response, BaseException):
                raise response
            return response

    runner = _Runner([
        OSError("discovered executable disappeared"),
        CommandResult(0, b"run-gate 25.11.0\n"),
    ])
    worker = _worker(tmp_path, runner, finder=lambda _name: "/discovered/run-gate")
    try:
        assert worker._select_run_gate() == (_RG_FALLBACK, "25.11.0")
        assert [call[0] for call in runner.calls] == [
            "/discovered/run-gate", "/home/vscode/.venvs/gate-tools2502/bin/run-gate",
        ]
    finally:
        os.close(worker.repo_root_fd)

    second = tmp_path / "second"
    second.mkdir()
    runner = _Runner([
        CommandResult(0, b"unrecognized tool output\n"),
        subprocess.TimeoutExpired(["run-gate", "--version"], 1),
    ])
    worker = _worker(second, runner, finder=lambda _name: "/discovered/run-gate")
    try:
        with pytest.raises(AdmissionError, match="no usable run-gate"):
            worker._select_run_gate()
    finally:
        os.close(worker.repo_root_fd)


def test_worker_fetch_uploaded_bundle_skips_bad_candidate_and_imports_refs_and_tags(tmp_path):
    worker = _worker(tmp_path, None)
    state_uploads = worker.state_dir / "uploads" / "controller" / "in.bundle"
    state_uploads.mkdir(parents=True)
    objects = {b"first candidate": None, b"second candidate": None}
    digests = []
    for content in objects:
        digest = hashlib.sha256(content).hexdigest()
        digests.append(digest)
        (state_uploads / digest).write_bytes(content)
    digests.sort()
    request_sha = SHA
    worker.request = {"repo": "vbpub", "sha": request_sha}
    worker.group = "controller"
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker._reset_checkout = lambda seed: True
    removed = []
    worker._helper = lambda mode, *args, **_kwargs: removed.append((mode, args)) or CommandResult(0)

    class _Runner:
        def __init__(self):
            self.calls = []
            self.verified = []

        def run_with_input(self, _argv, **_kwargs):
            return CommandResult(0)

        def run(self, argv, **_kwargs):
            call = list(argv)
            self.calls.append(call)
            if "verify" in call:
                digest = call[-1].split("bundle-", 1)[1]
                self.verified.append(digest)
                return CommandResult(0 if digest == digests[1] else 1)
            if call[1:3] == ["ls-remote", call[-2]]:
                return CommandResult(
                    0,
                    b"abc\trefs/tags/existing-v25.1.0\nabc\trefs/tags/new-v7.2.0\n"
                    b"abc\trefs/tags/notes\nabc\trefs/tags/existing-v25.1.0^{}\n",
                )
            if "show-ref" in call:
                return CommandResult(0 if call[-1].endswith("existing-v25.1.0") else 1)
            if "cat-file" in call:
                return CommandResult(0 if call[-1] == f"{request_sha}^{{commit}}" else 1)
            return CommandResult(0)

    runner = _Runner()
    worker.runner = runner
    worker._fetch_uploaded_bundle(seeds=("seed",))
    assert runner.verified == [digests[0], digests[0], digests[1]]
    assert any(call[-1] == f"+refs/remote-gate/base:refs/remote-gate/base" for call in runner.calls)
    assert any(call[-1] == "+refs/tags/new-v7.2.0:refs/tags/new-v7.2.0" for call in runner.calls)
    assert not any("refs/remotes/origin/main" in call for call in runner.calls)
    assert not any("refs/tags/notes" in call for call in runner.calls)
    assert len(removed) == 2 and all(mode == "remove-tree" for mode, _args in removed)
    os.close(worker.repo_root_fd)


def test_worker_uploaded_bundle_missing_objects_and_invalid_sha_refuse(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.state_dir.mkdir()
    worker.request = {"sha": SHA}
    worker.group = "controller"
    with pytest.raises(AdmissionError, match="no verified in.bundle"):
        worker._fetch_uploaded_bundle()

    uploads = worker.state_dir / "uploads" / "controller" / "in.bundle"
    uploads.mkdir(parents=True)
    payload = b"bundle"
    (uploads / hashlib.sha256(payload).hexdigest()).write_bytes(payload)
    worker.request["sha"] = "bad"
    with pytest.raises(AdmissionError, match="sha is invalid"):
        worker._fetch_uploaded_bundle()
    os.close(worker.repo_root_fd)


def test_worker_checkout_refuses_failed_seed_missing_base_and_commit_mismatch(tmp_path):
    worker, runner, _job_dir, _checkout = _ready_worker(tmp_path, _VersionRunner({}))
    worker.request = {"repo": "vbpub", "sha": SHA}
    worker._host_checkout_candidates = lambda: [SHA]
    worker._reset_checkout = lambda _seed: False
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    bundle_attempts = []

    def missing_bundle(seeds, **kwargs):
        bundle_attempts.append((tuple(seeds), kwargs))
        raise AdmissionError(ExitCode.CHECKOUT_FAILURE, "bundle fallback attempted")

    worker._fetch_uploaded_bundle = missing_bundle
    try:
        with pytest.raises(AdmissionError, match="bundle fallback attempted"):
            worker._create_checkout()
        assert bundle_attempts == [((SHA,), {"required_base": None})]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)

    missing_base = tmp_path / "missing-base"
    missing_base.mkdir()

    class _GitRunner:
        def __init__(self, *, base_missing=False, resolved=SHA):
            self.base_missing = base_missing
            self.resolved = resolved

        def run(self, argv, **_kwargs):
            if argv[0] == "git" and argv[3] == "cat-file" and self.base_missing:
                return CommandResult(1, b"", b"missing")
            if argv[0] == "git" and argv[3] == "checkout":
                return CommandResult(0)
            if argv[0] == "git" and argv[3] == "rev-parse":
                return CommandResult(0, (self.resolved + "\n").encode("ascii"))
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(
        missing_base, _GitRunner(base_missing=True),
    )
    worker.request = {"repo": "vbpub", "sha": SHA, "base": "refs/heads/missing"}
    worker._host_checkout_candidates = lambda: []
    worker._fetch_uploaded_bundle = lambda _seeds, **_kwargs: None
    worker._synchronize_job_refs = lambda: None
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    try:
        with pytest.raises(AdmissionError, match="base .* missing on the host"):
            worker._create_checkout()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)

    mismatch = tmp_path / "mismatch"
    mismatch.mkdir()
    worker, _runner, _job_dir, _checkout = _ready_worker(
        mismatch, _GitRunner(resolved="b" * 40),
    )
    worker.request = {"repo": "vbpub", "sha": SHA}
    worker._host_checkout_candidates = lambda: []
    worker._fetch_uploaded_bundle = lambda _seeds, **_kwargs: None
    worker._synchronize_job_refs = lambda: None
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    try:
        with pytest.raises(AdmissionError, match="does not match request sha"):
            worker._create_checkout()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("event, message", [
    ({"api": "wrong", "job_id": "controller-run-1", "event": "lane-verdict",
      "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}, "invalid identity"),
    ({"api": "fleet-host-agent/1", "job_id": "other", "event": "lane-verdict",
      "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}, "invalid identity"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "unknown",
      "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}, "invalid identity"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
      "lane": "r0-r1", "container_id": 1, "image_id": None, "adopted": False}, "invalid lane-started fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
      "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": 1}, "invalid lane-started fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
      "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": False, "reason": 1},
     "invalid lane-started fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
      "lane": "r0-r1", "container_id": None, "image_id": 1, "adopted": False}, "invalid lane-started fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
      "lane": "r0-r1", "verdict": "UNKNOWN", "exit_code": 0, "lane_exit_code": 0}, "invalid lane-verdict fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
      "lane": "r0-r1", "verdict": "PASS", "exit_code": True, "lane_exit_code": 0}, "invalid lane-verdict fields"),
    ({"api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-verdict",
      "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": False}, "invalid lane-verdict fields"),
    (["not", "an", "object"], "invalid identity"),
])
def test_event_reader_refuses_closed_identity_and_field_mismatches(tmp_path, event, message):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1"}
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("contents, message", [
    (b"\xff\n", "unreadable"),
    (b"not-json\n", "unreadable"),
    (b"x" * 65537 + b"\n", "MAX_EVENT_LINE_BYTES exceeded"),
])
def test_event_reader_refuses_unreadable_or_oversized_lines(tmp_path, contents, message):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_bytes(contents)
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


_BASE_LANE_STARTED = {
    "api": "fleet-host-agent/1", "job_id": "controller-run-1", "event": "lane-started",
    "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": False,
}


@pytest.mark.parametrize("extra, retain", [
    ({}, None),
    ({"reason": "lane reported"}, None),
    ({"retain": True}, True),
    ({"retain": False}, False),
    ({"reason": "lane reported", "retain": True}, True),
    ({"reason": "lane reported", "retain": False}, False),
])
def test_event_reader_accepts_four_lane_started_shapes_with_retain(tmp_path, extra, retain):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_text(json.dumps(dict(_BASE_LANE_STARTED, **extra)) + "\n", encoding="utf-8")
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        events = worker._read_events()
    finally:
        os.close(worker.repo_root_fd)
    assert len(events) == 1
    if retain is None:
        assert "retain" not in events[0]
    else:
        assert events[0]["retain"] is retain


@pytest.mark.parametrize("retain", [None, 0, 1, "true", "false", [], {}])
def test_event_reader_refuses_invalid_lane_started_retain(tmp_path, retain):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_text(json.dumps(dict(_BASE_LANE_STARTED, retain=retain)) + "\n", encoding="utf-8")
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        with pytest.raises(AdmissionError, match="invalid lane-started fields"):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("extra", [
    {"retain": True, "unreviewed": True},
    {"retain": False, "reason": "lane reported", "unreviewed": True},
    {"retain_extra": True},
])
def test_event_reader_refuses_unknown_lane_started_key(tmp_path, extra):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_text(json.dumps(dict(_BASE_LANE_STARTED, **extra)) + "\n", encoding="utf-8")
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        with pytest.raises(AdmissionError, match="unexpected lane-started shape"):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize(("retain", "invalid"), [
    (True, {"reason": 7}),
    (False, {"reason": 7}),
    (True, {"adopted": 1}),
    (False, {"adopted": 1}),
    (True, {"image_id": 7}),
    (False, {"image_id": 7}),
    (True, {"container_id": 7}),
    (False, {"container_id": 7}),
])
def test_event_reader_refuses_retain_beside_invalid_field(tmp_path, retain, invalid):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    repo = tmp_path / "repo"
    repo.mkdir()
    event_dir = tmp_path / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    path = event_dir / "controller-run-1.jsonl"
    path.write_text(json.dumps(dict(_BASE_LANE_STARTED, retain=retain, **invalid)) + "\n", encoding="utf-8")
    path.chmod(0o600)
    worker.repo_root = repo
    worker.event_rel = ".fleetd-events/vbpub/controller-run-1.jsonl"
    try:
        with pytest.raises(AdmissionError, match="invalid lane-started fields"):
            worker._read_events()
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("summary, message", [
    ("", "summary is missing"),
    ("run-gate: lane 'other' verdict PASS; exit_code 0\n", "summary is missing"),
    ("run-gate: lane 'r0-r1' verdict MAYBE; exit_code 0\n", "unknown verdict"),
    ("run-gate: lane 'r0-r1' verdict PASS; exit_code 0; exit_code 1\n", "repeats exit_code"),
    ("run-gate: lane 'r0-r1' verdict PASS; exit_code nope\n", "invalid exit_code"),
    ("run-gate: lane 'r0-r1' verdict PASS; exit_code ", "incomplete"),
    ("run-gate: lane 'r0-r1' verdict " + "x" * 65537 + "\n", "too large"),
])
def test_last_lane_summary_requires_one_exact_complete_anchored_record(tmp_path, summary, message):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    (job_dir / "lane.log").write_text(summary, encoding="utf-8")
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_archive_streaming_failure_success_and_store_noop(tmp_path, monkeypatch):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)

    class _Runner:
        def __init__(self, status=0, stdout=b'{"files":1}', content=b"archive"):
            self.status = status
            self.stdout = stdout
            self.content = content

        def run_to_fd(self, _argv, *, output_fd, **_kwargs):
            if self.content:
                os.write(output_fd, self.content)
            return CommandResult(self.status, self.stdout, b"fake archive stderr")

    try:
        worker.runner = object()
        with pytest.raises(AdmissionError, match="cannot stream"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.checkout_fd, kind="artifacts",
            )

        worker.runner = _Runner(status=1)
        with pytest.raises(AdmissionError, match="fake archive stderr"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.checkout_fd, kind="artifacts",
            )
        assert not (job_dir / ".artifacts.tgz.part").exists()

        worker.runner = _Runner(stdout=b"not-json")
        with pytest.raises(AdmissionError, match="invalid artifacts collection details"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.checkout_fd, kind="artifacts",
            )
        worker.runner = _Runner(stdout=b"[]")
        with pytest.raises(AdmissionError, match="invalid artifacts collection details"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.checkout_fd, kind="artifacts",
            )

        worker.runner = _Runner(stdout=b'{"status":"none"}')
        assert worker._write_archive_from_runner(
            "archive-store", "assay-store.tgz", (), root_fd=worker.checkout_fd,
            kind="store", store_path="store",
        ) == ("", 0, {"status": "none"})

        monkeypatch.setattr(executor_worker_module, "_verify_archive_fd", lambda fd, **_kwargs: os.fstat(fd).st_size)
        worker.runner = _Runner()
        digest, size, details = worker._write_archive_from_runner(
            "archive-artifacts", "artifacts.tgz", (), root_fd=worker.checkout_fd, kind="artifacts",
        )
        assert digest == hashlib.sha256(b"archive").hexdigest()
        assert size == len(b"archive") and details == {"files": 1}
        assert (job_dir / ".artifacts.tgz.part").is_file()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_saved_collection_requires_archive_and_checksum_agreement(tmp_path, monkeypatch):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    store_rel = ["store", "project/.assay"]
    store_digest = "a" * 64
    artifact_digest = "b" * 64
    collection = {
        "store_rel": store_rel,
        "artifacts_sha256": artifact_digest,
        "artifacts_size": 12,
        "store": {"status": "collected", "sha256": store_digest, "size": 9},
    }
    worker._save_state(collection=collection)
    (job_dir / "assay-store.tgz.sha256").write_text(
        f"{store_digest}  assay-store.tgz\n", encoding="ascii",
    )
    worker._archive_saved = lambda name, **_kwargs: (
        (artifact_digest, 12) if name == "artifacts.tgz" else (store_digest, 9)
    )
    try:
        assert worker._saved_collection(store_rel) == collection
        assert worker._saved_collection("store") is None
        worker._save_state(collection={**collection, "artifacts_size": 11})
        assert worker._saved_collection(store_rel) is None
        worker._save_state(collection=collection)
        (job_dir / "assay-store.tgz.sha256").write_text("wrong\n", encoding="ascii")
        assert worker._saved_collection(store_rel) is None
        (job_dir / "assay-store.tgz.sha256").write_text(
            f"{store_digest}  assay-store.tgz\n", encoding="ascii",
        )
        worker._archive_saved = lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "archive changed"),
        )
        assert worker._saved_collection(store_rel) is None
        worker._save_state(collection={
            **collection, "store_rel": None, "store": {"status": "collected"},
        })
        assert worker._saved_collection(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_pending_terminal_closed_shape_and_publication_order(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    terminal = worker._simple_result("ERROR", 79, "test refusal")
    worker._persist_pending_terminal(terminal)
    assert worker._read_pending_terminal() == terminal
    (job_dir / "terminal-pending.json").write_text("{}", encoding="utf-8")
    with pytest.raises(AdmissionError, match="invalid closed shape"):
        worker._read_pending_terminal()
    worker._persist_pending_terminal(terminal)
    waits = []
    worker.waiter = waits.append
    completions = []

    def complete(details):
        assert not (job_dir / "result.json").exists()
        assert (job_dir / "result-pending.json").is_file()
        completions.append(dict(details))
        if len(completions) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "record fsync failed")

    worker._complete_admission = complete
    worker._publish_terminal(terminal, final_state="failed", reason="test refusal")
    assert len(completions) == 2 and waits == [1]
    assert (job_dir / "result.json").is_file()
    assert not (job_dir / "result-pending.json").exists()
    assert not (job_dir / "terminal-pending.json").exists()
    state = worker._state()
    assert state["state"] == "failed" and state["verdict"] == "ERROR"
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_worker_collect_validates_paths_promotes_one_store_and_reuses_collection(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    try:
        for stores in (
            {"collect": 1}, {"collect": []}, {"collect": ["../escape"]},
            {"collect": ["store", "store"]}, {"collect": [".git/config"]},
        ):
            worker.request["stores"] = stores
            with pytest.raises(AdmissionError, match="stores.collect"):
                worker._collect()

        worker.request["stores"] = {"collect": ["store"]}
        worker._saved_collection = lambda _store_rel: None
        calls = []

        def write_archive(_helper, destination, _arguments, *, kind, **_kwargs):
            calls.append((destination, kind))
            content = b"artifacts archive" if kind == "artifacts" else b"store archive"
            part = job_dir / f".{destination}.part"
            part.write_bytes(content)
            if kind == "artifacts":
                return hashlib.sha256(content).hexdigest(), len(content), {"files": 2}
            return hashlib.sha256(content).hexdigest(), len(content), {
                "status": "collected", "stores": [{"path": "store", "status": "collected"}],
                "logs": ["STORE-COLLECTED store", 7],
            }

        worker._write_archive_from_runner = write_archive
        collection = worker._collect()
        assert collection["store_rel"] == ["store"]
        assert collection["store"]["status"] == "collected"
        assert (job_dir / "artifacts.tgz").is_file()
        assert (job_dir / "assay-store.tgz").is_file()
        store_digest = hashlib.sha256((job_dir / "assay-store.tgz").read_bytes()).hexdigest()
        assert (job_dir / "assay-store.tgz.sha256").read_text(encoding="ascii") == (
            f"{store_digest}  assay-store.tgz\n"
        )
        assert calls == [("artifacts.tgz", "artifacts"), ("assay-store.tgz", "store")]
        log = (job_dir / "job.log").read_text(encoding="utf-8")
        assert "STORE-COLLECTED store" in log

        worker._saved_collection = lambda _store_rel: collection
        assert worker._collect() == collection
        assert calls == [("artifacts.tgz", "artifacts"), ("assay-store.tgz", "store")]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_collect_refuses_unverified_checkout_and_bad_project(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    checkout_fd = worker.checkout_fd
    project_fd = worker.project_fd
    worker.checkout_fd = -1
    try:
        with pytest.raises(AdmissionError, match="without a verified checkout"):
            worker._collect()
        worker.checkout_fd = checkout_fd
        worker.project_fd = -1
        worker.request["project"] = 1
        with pytest.raises(AdmissionError, match="request project is invalid"):
            worker._collect()
    finally:
        worker.project_fd = project_fd
        worker.checkout_fd = checkout_fd
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("damage, expected", [
    ("no-event", "exactly one lane-verdict"),
    ("duplicate-event", "exactly one lane-verdict"),
    ("wrong-lane", "different lane"),
    ("process-status", "Run-Gate process status"),
    ("summary-verdict", "anchored summary"),
    ("summary-lane-status", "lane_exit_code"),
    ("missing-checkout-line", "host checkout line"),
    ("missing-summary", "summary is missing"),
    ("missing-container", "disappeared before binding"),
    ("inspection-error", "inspect denied"),
    ("lane-error", "damaged event transport"),
])
def test_verdict_binding_refuses_each_unproved_host_fact(tmp_path, damage, expected):
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", sha=SHA, lane="r0-r1")
    worker._save_state(
        lane_mode="host", runner_name=None,
        checkout={"ready": True, "sha": SHA},
        collection={"collected_at": "2026-11-27T00:00:00Z"},
    )
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n",
        encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    events = [event]
    containers = []
    process_status = 0
    if damage == "no-event":
        events = []
    elif damage == "duplicate-event":
        events = [event, event]
    elif damage == "wrong-lane":
        events = [dict(event, lane="other")]
    elif damage == "process-status":
        events = [dict(event, exit_code=1)]
    elif damage == "summary-verdict":
        (job_dir / "lane.log").write_text(
            "run-gate: lane 'r0-r1' verdict FAIL; exit_code 1; log lane.log\n",
            encoding="utf-8",
        )
    elif damage == "summary-lane-status":
        events = [dict(event, lane_exit_code=7)]
    elif damage == "missing-checkout-line":
        (job_dir / "job.log").write_text("no checkout fact\n", encoding="utf-8")
    elif damage == "missing-summary":
        (job_dir / "lane.log").write_text("ordinary output\n", encoding="utf-8")
    elif damage == "missing-container":
        containers = [{"id": "a" * 64, "status": "missing-object"}]
    elif damage == "inspection-error":
        containers = [{"id": "a" * 64, "status": "inspection-error", "reason": "inspect denied"}]
    elif damage == "lane-error":
        worker.lane_error = "damaged event transport"

    try:
        terminal = worker._bind_verdict(events, process_status, containers)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert terminal["verdict"] == "ERROR"
        assert result["binding"]["status"] == "refused"
        assert any(expected in reason for reason in result["binding"]["reasons"])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_event_binding_refuses_missing_or_error_observations(tmp_path):
    container_id = "c" * 64
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", sha=SHA, lane="r0-r1")
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='test'\n[environments.test]\nmode='ephemeral'\nimage='test:local'\n",
        encoding="utf-8",
    )
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    try:
        missing = worker._bind_container_events([event], expected_sha=SHA)
        assert missing[0]["status"] == "inspection-error"
        assert "not durably observed" in missing[0]["reason"]
        worker._save_state(lane_event_observations=[{
            "index": 0, "event": event, "error": "container disappeared before observation",
        }])
        errored = worker._bind_container_events([event], expected_sha=SHA)
        assert errored[0]["status"] == "inspection-error"
        assert errored[0]["reason"] == "container disappeared before observation"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure, message", [
    ("provider", "provider is unavailable"),
    ("query", "query is offline"),
    ("invalid-query", "invalid result"),
    ("short-id", "non-full id"),
    ("inspect", "inspect failed"),
    ("mismatched-id", "did not confirm exact id"),
    ("wrong-label", "does not carry run-gate.job"),
    ("bad-state", "state.*unreadable"),
    ("remove", "remove.*failed"),
])
def test_worker_container_stop_proofs_refuse_every_unconfirmed_boundary(tmp_path, failure, message):
    container_id = "f" * 64

    class _Docker:
        def job_containers(self, _job_id):
            if failure == "query":
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "query is offline")
            if failure == "invalid-query":
                return "not-a-sequence"
            if failure == "short-id":
                return ("short",)
            return (container_id,)

        def inspect(self, _target):
            if failure == "inspect":
                raise OSError("inspect failed")
            answer = {
                "Id": "0" * 64 if failure == "mismatched-id" else container_id,
                "Config": {"Labels": {"run-gate.job": "wrong-job" if failure == "wrong-label" else "controller-run-1"}},
                "State": "unreadable" if failure == "bad-state" else {"Running": False},
            }
            return answer

        def remove_stopped(self, _container_id):
            if failure == "remove":
                raise OSError("remove failed")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.docker = object() if failure == "provider" else _Docker()
    worker.waiter = lambda _seconds: None
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._ensure_job_containers_stopped(remove=True)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_container_stop_proof_retries_running_and_accepts_explicitly_missing_id(tmp_path):
    container_id = "f" * 64

    class _Docker:
        def __init__(self, missing=False):
            self.missing = missing
            self.query_count = 0
            self.inspect_count = 0
            self.removed = []

        def job_containers(self, _job_id):
            self.query_count += 1
            return (container_id,) if self.query_count < 3 else ()

        def inspect(self, _target):
            self.inspect_count += 1
            if self.missing:
                return None
            return {
                "Id": container_id,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": self.inspect_count == 1},
            }

        def remove_stopped(self, target):
            self.removed.append(target)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    docker = _Docker()
    worker.docker = docker
    waits = []
    worker.waiter = waits.append
    try:
        worker._ensure_job_containers_stopped(remove=True)
        assert waits == [1, 1]
        assert docker.query_count == 3 and docker.inspect_count == 2
        assert docker.removed == [container_id]
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)

    missing_root = tmp_path / "missing"
    missing_root.mkdir()
    worker, _runner, _job_dir, _checkout = _ready_worker(missing_root)
    worker.docker = _Docker(missing=True)
    worker.waiter = lambda _seconds: None
    try:
        worker._ensure_job_containers_stopped(remove=True)
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_scope_proof_requires_this_worker_alone(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        worker._save_state(scope=None)
        with pytest.raises(AdmissionError, match="scope identity is unavailable"):
            worker._ensure_scope_is_only_worker()
        worker._save_state(scope=f"fleetd-job-{worker.job_id}.scope")
        worker.scope_process_reader = lambda _unit: (os.getpid(),)
        worker._ensure_scope_is_only_worker()
        worker.scope_process_reader = lambda _unit: (os.getpid(), os.getpid() + 1)
        with pytest.raises(AdmissionError, match="expected only worker"):
            worker._ensure_scope_is_only_worker()
        worker.scope_process_reader = lambda _unit: (_ for _ in ()).throw(OSError("cgroup unavailable"))
        with pytest.raises(AdmissionError, match="cannot inspect executor scope"):
            worker._ensure_scope_is_only_worker()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_retry_state_save_recovers_and_observes_cancel_during_retry(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(cancel_requested=True, cancel_reason="cancel while saving")
    real_save = worker._save_state
    attempts = []

    def fail_once(**updates):
        attempts.append(dict(updates))
        if len(attempts) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "transient state fsync")
        return real_save(**updates)

    signals = []
    worker._save_state = fail_once
    worker.runner_process = type("Process", (), {"pid": 777, "poll": lambda _self: None})()
    worker.process_signals = type("Signals", (), {
        "terminate_group": lambda _self, pid: signals.append(pid),
    })()
    waits = []
    worker.waiter = waits.append
    try:
        state = worker._retry_state_save(retry_marker="persisted")
        assert state["retry_marker"] == "persisted"
        assert waits == [1]
        assert signals == [777]
        assert worker._state()["stop_signal"] == "sent"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_stops_live_lane_when_cancel_arrives_before_pid_state_is_durable(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", lane="r0-r1", extra_argv=[], base=None)
    worker._save_state(cancel_requested=False, guard={"present": False})
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._follow_lane_events = lambda **_kwargs: None
    retry_save = worker._retry_state_save

    def omit_pid_until_exit(**updates):
        updates.pop("lane_pid", None)
        return retry_save(**updates)

    worker._retry_state_save = omit_pid_until_exit
    lifecycle = []

    class _Process:
        pid = 779
        status = None

        def poll(self):
            return self.status

    process = _Process()

    class _Runner:
        def start(self, _argv, **_kwargs):
            lifecycle.append("start")
            return process

    worker.runner = _Runner()

    class _Signals:
        def terminate_group(self, pid):
            assert pid == process.pid
            lifecycle.append("term")
            process.status = 143

    worker.process_signals = _Signals()

    def cancel_during_settle(_seconds):
        lifecycle.append("wait")
        worker._save_state(cancel_requested=True, cancel_reason="operator")

    worker.waiter = cancel_during_settle
    memory_lock = os.open(tmp_path / "memory.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, memory_lock) == 143
        state = worker._state()
        assert state.get("lane_pid") is None
        assert state["lane_process_status"] == 143
        assert state["stop_signal"] == "sent"
        assert lifecycle == ["start", "wait", "term"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("case, expected_signal, expected_state", [
    ("exec", False, "exec-cancel-cannot-prove-runner-process-stopped"),
    ("guard-missing", False, "thrashguard-deregister-unavailable"),
    ("guard-error", False, "thrashguard-deregister-failed"),
    ("guard-unknown", False, "thrashguard-presence-unknown"),
    ("term-lookup", True, "process-already-exited"),
    ("term-error", True, "failed"),
    ("term-success", True, "sent"),
    ("already-signaled", False, "sent"),
    ("no-poll", True, "sent"),
    ("poll-error", True, "sent"),
    ("poll-exited", False, "lane-exited"),
])
def test_worker_stop_intent_covers_guard_and_term_outcomes(tmp_path, case, expected_signal, expected_state):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    guard_calls = []
    signal_calls = []

    class _Guard:
        def deregister(self, job_id):
            guard_calls.append(job_id)
            if case == "guard-error":
                raise RuntimeError("deregister offline")

    class _Signals:
        def terminate_group(self, pid):
            signal_calls.append(pid)
            if case == "term-lookup":
                raise ProcessLookupError("already stopped")
            if case == "term-error":
                raise OSError("TERM denied")

    class _Process:
        pid = 778

        def poll(self):
            if case == "poll-error":
                raise RuntimeError("poll failed")
            if case == "poll-exited":
                return 5
            return None

    present = True if case in {"guard-missing", "guard-error"} else None if case == "guard-unknown" else False
    worker._save_state(
        lane_mode="exec" if case == "exec" else "host",
        stop_signal="sent" if case == "already-signaled" else None,
        guard={"present": present},
    )
    worker.thrashguard_client = _Guard() if case not in {"guard-missing", "guard-unknown"} else None
    worker.process_signals = _Signals()
    try:
        process = type("ProcessWithoutPoll", (), {"pid": 778})() if case == "no-poll" else _Process()
        worker._request_worker_stop(process)
        state = worker._state()
        if case == "exec":
            assert expected_state in state["reason"]
        elif expected_state == "lane-exited":
            assert state["lane_process_status"] == 5
        elif expected_state in {"process-already-exited", "failed", "sent"}:
            assert state.get("stop_signal") == expected_state
        else:
            assert expected_state in state["reason"]
        assert bool(signal_calls) is expected_signal
        if case == "guard-error":
            assert guard_calls == [worker.job_id]
        elif case == "guard-missing":
            assert guard_calls == []
        elif case == "term-success":
            assert guard_calls == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_main_refuses_nonregular_lock_and_incomplete_handshake(tmp_path, monkeypatch, capsys):
    policy, _checkout = _policy(tmp_path)
    monkeypatch.setattr(executor_worker_module, "load_agent_policy", lambda _path: policy)
    lock_dir = tmp_path / "lock-directory"
    lock_dir.mkdir()
    lock_fd = os.open(lock_dir, os.O_RDONLY | os.O_DIRECTORY)
    read_fd, write_fd = os.pipe()
    try:
        result = worker_main([
            "worker", "--state-dir", str(tmp_path / "state"), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        assert result == int(ExitCode.RUNNER_FAILURE)
        assert "not a regular file" in capsys.readouterr().err
        os.close(write_fd)
        write_fd = -1
        assert os.read(read_fd, 1) == b""
    finally:
        os.close(lock_fd)
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)

    lock_fd = os.open(tmp_path / "lock-file", os.O_CREAT | os.O_RDWR, 0o600)
    read_fd, write_fd = os.pipe()
    real_write = os.write
    monkeypatch.setattr(
        executor_worker_module.os, "write",
        lambda fd, body: len(body) - 1 if fd == write_fd else real_write(fd, body),
    )
    try:
        result = worker_main([
            "worker", "--state-dir", str(tmp_path / "state"), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        assert result == int(ExitCode.RUNNER_FAILURE)
        assert "handshake was incomplete" in capsys.readouterr().err
        os.close(write_fd)
        write_fd = -1
        assert os.read(read_fd, 64) == b""
    finally:
        monkeypatch.setattr(executor_worker_module.os, "write", real_write)
        os.close(lock_fd)
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)


def test_stdin_file_rejects_invalid_size_and_preserves_existing_target(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        invalid_source = _pipe_with(b"x")
        with pytest.raises(ValueError, match="invalid expected digest or size"):
            _write_stdin_file(root_fd, "file", invalid_source, "bad", 1)
        os.close(invalid_source)

        too_long = _pipe_with(b"three")
        try:
            with pytest.raises(ValueError, match="size changed"):
                _write_stdin_file(root_fd, "too-long", too_long, hashlib.sha256(b"three").hexdigest(), 2)
        finally:
            os.close(too_long)
        assert not (root / "too-long").exists()

        existing = root / "existing"
        existing.write_bytes(b"original")
        source = _pipe_with(b"replacement")
        try:
            with pytest.raises(FileExistsError):
                _write_stdin_file(
                    root_fd, "existing", source, hashlib.sha256(b"replacement").hexdigest(), len(b"replacement"),
                )
        finally:
            os.close(source)
        assert existing.read_bytes() == b"original"

        source = _pipe_with(b"write error")
        real_write = os.write
        monkeypatch.setattr(
            executor_worker_module.os, "write",
            lambda _fd, _body: 0,
        )
        try:
            with pytest.raises(OSError, match="no progress"):
                _write_stdin_file(
                    root_fd, "no-progress", source, hashlib.sha256(b"write error").hexdigest(), len(b"write error"),
                )
        finally:
            monkeypatch.setattr(executor_worker_module.os, "write", real_write)
            os.close(source)
        assert not (root / "no-progress").exists()
    finally:
        os.close(root_fd)


def test_extract_seed_supports_nested_directory_members_and_toml_table_guard(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    body_stream = io.BytesIO()
    with tarfile.open(fileobj=body_stream, mode="w:gz") as archive:
        directory = tarfile.TarInfo("cache/store/nested/")
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
        member = tarfile.TarInfo("cache/store/nested/value")
        member.size = 3
        archive.addfile(member, io.BytesIO(b"val"))
    body = body_stream.getvalue()
    input_fd = _pipe_with(body)
    try:
        _extract_seed(root_fd, input_fd, "cache/store", hashlib.sha256(body).hexdigest(), len(body), 100)
    finally:
        os.close(input_fd)
        os.close(root_fd)
    assert (root / "cache" / "store" / "nested" / "value").read_bytes() == b"val"

    config = tmp_path / "table.toml"
    config.write_text("key='value'\n", encoding="utf-8")
    config_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    monkeypatch.setattr(executor_worker_module.tomllib, "loads", lambda _text: [])
    try:
        with pytest.raises(AdmissionError, match="is not a table"):
            executor_worker_module._parse_toml_fd(config_fd, "table.toml")
    finally:
        os.close(config_fd)


def test_tree_walker_closes_pending_descriptors_and_artifact_tree_errors(tmp_path, monkeypatch):
    root = tmp_path / "walk"
    root.mkdir()
    (root / "parent" / "first").mkdir(parents=True)
    (root / "parent" / "second").mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    real_scandir = os.scandir

    def fail_child(fd):
        target = os.readlink(f"/proc/self/fd/{fd}")
        if target.endswith("/second"):
            raise RuntimeError("injected directory enumeration failure")
        return real_scandir(fd)

    monkeypatch.setattr(executor_worker_module.os, "scandir", fail_child)
    try:
        with pytest.raises(RuntimeError, match="enumeration failure"):
            executor_worker_module._tree_entries(root_fd, "parent", reject_special=True)
        monkeypatch.setattr(executor_worker_module.os, "scandir", real_scandir)
        monkeypatch.setattr(
            executor_worker_module, "_tree_entries",
            lambda _fd, relative, **_kwargs: ([], "special") if relative == ".assay" else ([], "absent"),
        )
        output_fd = os.open(root / "artifacts.tgz", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            with pytest.raises(OSError, match="cannot inspect artifact tree"):
                executor_worker_module._archive_artifacts(root_fd, output_fd)
        finally:
            os.close(output_fd)
    finally:
        os.close(root_fd)


def test_worker_module_main_guard_runs_closed_refusal(tmp_path, monkeypatch):
    import runpy
    import sys

    monkeypatch.setattr("sys.argv", ["fleetd.executor_worker"])
    monkeypatch.delitem(sys.modules, "fleetd.executor_worker")
    with pytest.raises(SystemExit) as caught:
        runpy.run_module("fleetd.executor_worker", run_name="__main__")
    assert caught.value.code == int(ExitCode.REFUSAL)


def test_runner_input_uses_bounded_collector_and_inherited_source_fd(tmp_path):
    observed = {}

    def bounded_runner(argv, timeout, **kwargs):
        observed.update(argv=list(argv), timeout=timeout, **kwargs)
        return CommandResult(0, b"", b"recovered")

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1001, (1001,)), bounded_runner=bounded_runner,
    )
    source_fd = _pipe_with(b"input payload")
    cwd_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert runner.run_with_input(
            ["helper"], cwd_fd=cwd_fd, env={}, source_fd=source_fd,
        ) == CommandResult(0, b"", b"recovered")
        assert observed["argv"] == ["helper"]
        assert observed["timeout"] is None
        assert observed["environment"] == {}
        assert observed["cwd"] == "/"
        assert observed["stdin"] == source_fd
        assert set(observed["pass_fds"]) == {cwd_fd, source_fd}
        assert observed["output_limit"] == executor_worker_module.MAX_RUNNER_QUERY_OUTPUT_BYTES
    finally:
        os.close(source_fd)
        os.close(cwd_fd)


@pytest.mark.parametrize(
    ("method", "error", "detail"),
    [
        ("run_with_input", OSError("runner input failed"), "runner input query failed"),
        ("run_to_fd", ValueError("runner archive failed"), "runner archive command failed"),
    ],
)
def test_subprocess_runner_adapters_translate_bounded_collector_errors(tmp_path, method, error, detail):
    def fail(*_args, **_kwargs):
        raise error

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1001, (1001,)), bounded_runner=fail,
    )
    cwd_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    source_fd, write_fd = os.pipe()
    os.close(write_fd)
    try:
        with pytest.raises(AdmissionError, match=detail):
            if method == "run_with_input":
                runner.run_with_input(
                    ["helper"], cwd_fd=cwd_fd, env={}, source_fd=source_fd,
                )
            else:
                runner.run_to_fd(
                    ["helper"], cwd_fd=cwd_fd, env={}, output_fd=source_fd,
                )
    finally:
        os.close(cwd_fd)
        os.close(source_fd)


def test_docker_passwd_accepts_named_user_without_numeric_identity_check():
    calls = []

    def run(argv, **_kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"build:x:17:18::/home/build:/bin/sh\n", b"")

    DockerClient(
        2, run=run, cgroup_parent="test-gates.slice", unit_loaded=lambda _unit: True,
    ).check_passwd("image", "build", "job with unsafe chars")
    assert calls[0][-2:] == ["passwd", "build"]
    assert "fleetd-uid-job-with-unsafe-chars" in calls[0]


def test_executor_request_validation_accepts_nested_project(tmp_path):
    policy, _checkout = _policy(tmp_path)
    request = _submit()
    request.update(project="fleetd/src")
    assert validate_job_request(request, policy) == (request["job_id"], policy.repo_roots["vbpub"])


def test_executor_state_lock_open_failure_closes_no_unopened_descriptor(tmp_path, monkeypatch):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    real_open = executor_module.os.open
    attempted = []

    def fail_lock(path, flags, *args, **kwargs):
        attempted.append(Path(path).name)
        if Path(path).name == "state.lock":
            raise OSError("lock path denied")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(executor_module.os, "open", fail_lock)
    with pytest.raises(AdmissionError, match="cannot lock executor state"):
        with _job_state_lock(job_dir):
            pytest.fail("lock open must fail")
    assert attempted == ["state.lock"]


def test_executor_worker_reads_only_string_lane_environment_overrides(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["env"] = {"KEPT": "yes", "DROPPED": 4, 7: "not-a-key"}
    monkeypatch.setenv("PATH", "/usr/local/bin")
    try:
        environment = worker._environment()
        assert environment["PATH"] == "/usr/local/bin"
        assert environment["KEPT"] == "yes"
        assert "DROPPED" not in environment and 7 not in environment
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_exec_name_resolution_refuses_missing_deploy_identity(tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    config_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    try:
        (checkout / "ciu.global.toml").write_text("[other]\nname='x'\n", encoding="utf-8")
        with pytest.raises(AdmissionError, match="no persistent runner name"):
            executor_worker_module._exec_container_name(config_fd, "tester", {})
    finally:
        os.close(config_fd)


def test_worker_state_rejects_a_wrong_durable_identity(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    state = worker._state()
    state["job_id"] = "other-job"
    (job_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    try:
        with pytest.raises(AdmissionError, match="state identity is invalid"):
            worker._state()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_artifact_tree_closes_pending_directories_after_special_member(tmp_path):
    root = tmp_path / "artifacts"
    (root / ".assay" / "nested").mkdir(parents=True)
    (root / ".assay" / "z-link").symlink_to(root / ".assay" / "nested", target_is_directory=True)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        entries, reason = executor_worker_module._tree_entries(root_fd, ".assay", reject_special=True)
        assert entries == [] and reason == "symlink"
        assert executor_worker_module._tree_entries(root_fd, ".assay", reject_special=False)[1] is None
    finally:
        os.close(root_fd)


def test_store_archive_pack_failure_marks_collected_entries_failed(tmp_path, monkeypatch):
    root = tmp_path / "store-root"
    (root / "store").mkdir(parents=True)
    (root / "store" / "value").write_text("value", encoding="utf-8")
    output = root / "archive.tgz"
    output.touch()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(output, os.O_RDWR)
    monkeypatch.setattr(
        executor_worker_module, "_write_archive",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk full")),
    )
    try:
        result = executor_worker_module._archive_store(root_fd, output_fd, ["store"])
        assert result["status"] == "failed" and result["reason"] == "pack-failed"
        assert result["stores"] == [{"path": "store", "status": "failed", "reason": "pack-failed"}]
        assert result["logs"] == ["STORE-COLLECT-FAILED store pack-failed"]
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_store_archive_maps_unopenable_targets_and_preserves_noncollected_statuses(tmp_path, monkeypatch):
    root = tmp_path / "archive-root"
    root.mkdir()
    (root / "collected").mkdir()
    (root / "collected" / "value").write_text("value", encoding="utf-8")
    (root / "not-dir").write_text("file", encoding="utf-8")
    output = root / "archive.tgz"
    output.touch()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    output_fd = os.open(output, os.O_RDWR)
    real_tree = executor_worker_module._tree_entries

    def tree(root_descriptor, relative, *, reject_special):
        if relative == "loop":
            raise OSError(executor_worker_module.errno.ELOOP, "symlink loop")
        if relative == "denied":
            raise PermissionError("denied")
        return real_tree(root_descriptor, relative, reject_special=reject_special)

    monkeypatch.setattr(executor_worker_module, "_tree_entries", tree)
    monkeypatch.setattr(
        executor_worker_module, "_write_archive",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk full")),
    )
    try:
        result = executor_worker_module._archive_store(
            root_fd, output_fd, ["collected", "absent", "not-dir", "loop", "denied"],
        )
        assert result["status"] == "failed"
        assert result["stores"] == [
            {"path": "collected", "status": "failed", "reason": "pack-failed"},
            {"path": "absent", "status": "absent", "reason": None},
            {"path": "not-dir", "status": "failed", "reason": "not-a-directory"},
            {"path": "loop", "status": "failed", "reason": "symlink"},
            {"path": "denied", "status": "failed", "reason": "unreadable"},
        ]
        assert result["logs"][0] == "STORE-COLLECT-FAILED collected pack-failed"
        assert result["logs"][1] == "STORE-ABSENT absent"
    finally:
        os.close(output_fd)
        os.close(root_fd)


def test_upload_object_scan_closes_a_nonregular_descriptor(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "objects"
    upload_dir.mkdir(parents=True)
    digest = "b" * 64
    (upload_dir / digest).mkdir()
    real_open_beneath = executor_worker_module.open_beneath

    def allow_directory(root_fd, relative, *, directory=False):
        if relative == digest and not directory:
            return os.open(upload_dir / digest, os.O_RDONLY | os.O_DIRECTORY)
        return real_open_beneath(root_fd, relative, directory=directory)

    monkeypatch.setattr(executor_worker_module, "open_beneath", allow_directory)
    try:
        assert worker._uploaded_objects("objects") == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_checkout_with_host_seed_still_attempts_other_uploaded_bundles(tmp_path):
    worker, runner, _job_dir, _checkout = _ready_worker(tmp_path)
    seed = worker.repo_root / SHA
    seed.mkdir(exist_ok=True)
    worker.request.update(repo="vbpub", sha=SHA)
    worker._host_checkout_candidates = lambda: [SHA]
    worker._reset_checkout = lambda _seed: True
    copied_refs = []
    worker._copy_seed_refs = lambda _seed: copied_refs.append(_seed)
    fetched = []
    worker._uploaded_objects = lambda _name: [("a" * 64, 1)]
    worker._fetch_uploaded_bundle = lambda seeds: fetched.append(tuple(seeds))
    worker._synchronize_job_refs = lambda: None
    command_calls = []
    runner.run = lambda argv, **_kwargs: command_calls.append(list(argv)) or CommandResult(
        0, f"{SHA}\n".encode() if argv[-1] == "HEAD" else b"", b"",
    )
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    try:
        worker._create_checkout()
        assert copied_refs == [SHA]
        assert fetched == []
        assert any("checkout" in call for call in command_calls)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_ready_host_seed_ignores_an_unrelated_broken_retained_bundle(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    repo_root = worker.repo_root
    source = tmp_path / "host-seed-source"
    source.mkdir()
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(source)], check=True)
    (source / "base.txt").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "add", "base.txt"], check=True)
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "base",
    ], check=True)
    base_sha = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    (source / "run-gate.toml").write_text(
        f"[lanes.r0-r1]\nenvironment='host'\nbase='{base_sha}'\n\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    (source / "job.txt").write_text("requested commit\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "add", "run-gate.toml", "job.txt"], check=True)
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "target",
    ], check=True)
    target_sha = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    shutil.copytree(source, repo_root / target_sha)

    worker.request.update(repo="vbpub", sha=target_sha, project=".", lane="r0-r1", extra_argv=[])
    unrelated = b"this retained upload is not a git bundle"
    unrelated_digest = hashlib.sha256(unrelated).hexdigest()
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    (upload_dir / unrelated_digest).write_bytes(unrelated)
    streamed = []

    class _GitRunner:
        def run(self, argv, *, cwd_fd, env, timeout=None):
            cwd = os.readlink(f"/proc/self/fd/{cwd_fd}")
            answer = subprocess.run(argv, cwd=cwd, capture_output=True, check=False)
            return CommandResult(answer.returncode, answer.stdout, answer.stderr)

        def run_with_input(self, argv, *, cwd_fd, env, source_fd, timeout=None):
            streamed.append(list(argv))
            helper_args = list(argv[6:])
            relative = helper_args[helper_args.index("--relative") + 1]
            destination = repo_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            body = bytearray()
            while True:
                chunk = os.read(source_fd, 4096)
                if not chunk:
                    break
                body.extend(chunk)
            destination.write_bytes(body)
            return CommandResult(0)

    worker.runner = _GitRunner()

    def helper(mode, *args, **_kwargs):
        values = list(args)
        if mode == "prepare":
            (repo_root / values[values.index("--relative") + 1]).mkdir(parents=True, exist_ok=True)
        elif mode == "remove-tree":
            target = repo_root / values[values.index("--relative") + 1]
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        return CommandResult(0)

    worker._helper = helper
    try:
        worker._create_checkout()
        actual = subprocess.run(
            ["git", "-C", str(repo_root / worker.checkout_rel), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        assert actual == target_sha
        assert not streamed
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_checkout_reset_refuses_a_checkout_path_that_becomes_unsafe(tmp_path, monkeypatch):
    class _Commands:
        def run(self, argv, **_kwargs):
            if argv[0] == "git" and argv[1] == "init":
                (worker.repo_root / worker.checkout_rel).mkdir(parents=True, exist_ok=True)
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner = _Commands()
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    real_open_beneath = executor_worker_module.open_beneath

    def fail_checkout(root_fd, relative, *, directory=False):
        if relative == worker.checkout_rel:
            raise OSError("checkout path replaced")
        return real_open_beneath(root_fd, relative, directory=directory)

    monkeypatch.setattr(executor_worker_module, "open_beneath", fail_checkout)
    try:
        with pytest.raises(AdmissionError, match="host checkout path is unsafe"):
            worker._reset_checkout(None)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bundle_transfer_refuses_staging_failures_and_unreadable_uploads(tmp_path, monkeypatch):
    content = b"uploaded bundle"
    digest = hashlib.sha256(content).hexdigest()
    worker, runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    (upload_dir / digest).write_bytes(content)
    worker.request.update(sha=SHA)
    worker._uploaded_objects = lambda _name: [(digest, len(content))]
    worker.runner = runner
    runner.run_with_input = lambda *_args, **_kwargs: CommandResult(1, b"", b"stage failed")
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    try:
        with pytest.raises(AdmissionError, match="could not stage the verified bundle"):
            worker._fetch_uploaded_bundle()
        real_open_beneath = executor_worker_module.open_beneath

        def fail_object(root_fd, relative, *, directory=False):
            if relative == digest and not directory:
                raise PermissionError("upload denied")
            return real_open_beneath(root_fd, relative, directory=directory)

        worker._uploaded_objects = lambda _name: [(digest, len(content))]
        monkeypatch.setattr(executor_worker_module, "open_beneath", fail_object)
        with pytest.raises(AdmissionError, match="cannot open verified bundle upload"):
            worker._fetch_uploaded_bundle()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bundle_retry_uses_other_candidate_and_records_failed_tag_listing(tmp_path):
    content = b"valid object"
    digest = hashlib.sha256(content).hexdigest()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    (upload_dir / digest).write_bytes(content)
    worker.request.update(sha=SHA)
    worker._uploaded_objects = lambda _name: [(digest, len(content))]
    worker._reset_checkout = lambda _seed: True
    removed = []
    worker._helper = lambda mode, *args, **_kwargs: removed.append((mode, args)) or CommandResult(0)

    class _Runner:
        def __init__(self):
            self.head_fetches = 0
            self.calls = []

        def run_with_input(self, *_args, **_kwargs):
            return CommandResult(0)

        def run(self, argv, **_kwargs):
            call = list(argv)
            self.calls.append(call)
            if "verify" in call:
                return CommandResult(0)
            if "fetch" in call and call[-1] == "HEAD":
                self.head_fetches += 1
                return CommandResult(1 if self.head_fetches == 1 else 0)
            if len(call) > 1 and call[1] == "ls-remote":
                return CommandResult(1, b"", b"bundle has no tag listing")
            if "cat-file" in call:
                return CommandResult(0)
            return CommandResult(0)

    runner = _Runner()
    worker.runner = runner
    try:
        worker._fetch_uploaded_bundle(seeds=("host-seed",))
        assert runner.head_fetches == 2
        assert any("release tag listing from bundle failed" in line for line in (worker.job_dir / "job.log").read_text().splitlines())
        assert len(removed) == 1
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bundle_resolution_tries_other_upload_until_requested_sha_and_base_resolve(tmp_path):
    first_digest, second_digest = "a" * 64, "b" * 64
    base = "e" * 40
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    (upload_dir / first_digest).write_bytes(b"first bundle")
    (upload_dir / second_digest).write_bytes(b"second bundle")
    worker.request.update(sha=SHA)
    worker._uploaded_objects = lambda _name: [(first_digest, 12), (second_digest, 13)]
    worker._reset_checkout = lambda _seed: True
    staged = []
    removed = []
    worker._helper = lambda mode, *args, **_kwargs: removed.append((mode, args)) or CommandResult(0)

    class _Runner:
        def __init__(self):
            self.active_digest = ""
            self.head_fetches = []

        def run_with_input(self, argv, **_kwargs):
            helper_args = list(argv[6:])
            target = helper_args[helper_args.index("--relative") + 1]
            self.active_digest = target.rsplit("bundle-", 1)[1]
            staged.append(self.active_digest)
            return CommandResult(0)

        def run(self, argv, **_kwargs):
            call = list(argv)
            if "verify" in call:
                return CommandResult(0)
            if "fetch" in call and call[-1] == "HEAD":
                self.head_fetches.append(self.active_digest)
                return CommandResult(0)
            if len(call) > 1 and call[1] == "ls-remote":
                return CommandResult(1, b"", b"no tags")
            if "cat-file" in call:
                target = call[-1]
                if target == f"{base}^{{commit}}":
                    return CommandResult(1 if self.active_digest == first_digest else 0)
                return CommandResult(0)
            return CommandResult(0)

    runner = _Runner()
    worker.runner = runner
    try:
        worker._fetch_uploaded_bundle(required_base=base)
        assert staged == [first_digest, second_digest]
        assert runner.head_fetches == [first_digest, second_digest]
        assert len(removed) == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bundle_refusal_after_verified_fetch_without_requested_commit(tmp_path):
    content = b"verified but unrelated"
    digest = hashlib.sha256(content).hexdigest()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    (upload_dir / digest).write_bytes(content)
    worker.request.update(sha=SHA)
    worker._uploaded_objects = lambda _name: [(digest, len(content))]
    worker._reset_checkout = lambda _seed: True
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)

    class _Runner:
        def run_with_input(self, *_args, **_kwargs):
            return CommandResult(0)

        def run(self, argv, **_kwargs):
            if "cat-file" in argv:
                return CommandResult(1, b"", b"missing commit")
            return CommandResult(0)

    worker.runner = _Runner()
    try:
        with pytest.raises(AdmissionError, match="do not contain the requested commit"):
            worker._fetch_uploaded_bundle()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_complete_admission_checks_and_transfers_the_inherited_lock(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.group = "controller"
    worker.request_digest = "digest-value"
    descriptor = os.open(tmp_path / "admission.lock", os.O_CREAT | os.O_RDWR, 0o600)
    worker.lock_fd = descriptor
    captured = {}

    class _Book:
        def __init__(self, state_dir, *, clock, waiter):
            captured["state_dir"] = state_dir
            captured["clock"] = clock
            captured["waiter"] = waiter

        def complete(self, handle, *, terminal_details):
            captured["handle"] = handle
            captured["terminal"] = terminal_details

    monkeypatch.setattr(executor_worker_module, "AdmissionBook", _Book)
    monkeypatch.setattr(executor_worker_module, "AdmissionHandle", lambda *args: args)
    try:
        worker.group = ""
        with pytest.raises(AdmissionError, match="no inherited live admission lock"):
            worker._complete_admission({})
        worker.group = "controller"
        worker.request_digest = "digest-value"
        worker._complete_admission({"verdict": "PASS"})
        assert captured["state_dir"] == worker.state_dir
        assert captured["clock"] is time.time
        assert captured["waiter"] is time.sleep
        assert captured["handle"][1] == {
            "job_id": worker.job_id, "group": "controller", "digest": "digest-value",
        }
        assert captured["terminal"] == {"verdict": "PASS"}
        assert worker.lock_fd == -1
        os.fstat(descriptor)
    finally:
        os.close(descriptor)
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("damage, expected", [
    ("identity", "run-gate-request-identity-invalid"),
    ("mode", "environment-changed-during-lane"),
    ("assay-unreadable", "assay-directory-unreadable-after-lane"),
])
def test_run_gate_after_run_rechecks_identity_mode_and_assay_access(tmp_path, monkeypatch, damage, expected):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    worker._save_state(lane_mode="exec" if damage == "mode" else "host")
    if damage == "identity":
        worker.request["project"] = None
    elif damage == "assay-unreadable":
        real_stat = executor_worker_module.os.stat

        def fail_assay(path, *args, **kwargs):
            if path == ".assay":
                raise PermissionError("assay denied")
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(executor_worker_module.os, "stat", fail_assay)
    try:
        worker._validate_run_gate_after_run()
        assert worker.lane_error is not None and expected in worker.lane_error
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("verdict, expected_state", [
    ("PASS", "done"),
    ("CANCELLED", "cancelled"),
])
def test_finalize_lane_resumes_pending_terminal_after_cleanup_proofs(tmp_path, verdict, expected_state):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    terminal = {
        "verdict": verdict, "exit_code": 0 if verdict == "PASS" else int(ExitCode.CANCELLED),
        "lane": "r0-r1", "api": "fleet-host-agent/1", "collected_at": "2026-11-27T00:00:00Z",
        "result_sha256": "a" * 64, "result_size": 321,
    }
    worker._persist_pending_terminal(terminal)
    (job_dir / "result-pending.json").write_text(json.dumps({
        "containers": [
            {"id": "b" * 64, "lane": "r0-r1", "mode": "ephemeral", "status": "verified"},
            {"id": "c" * 64, "lane": "r0-r1", "mode": "host", "status": "no-container"},
            "malformed-entry",
        ],
        "binding": {"status": "verified", "reasons": []},
    }), encoding="utf-8")
    calls = []
    worker._teardown_containers = lambda containers, **_kwargs: calls.append(("teardown", list(containers)))
    worker._ensure_job_containers_stopped = lambda **kwargs: calls.append(("containers", kwargs["remove"]))
    worker._ensure_scope_is_only_worker = lambda: calls.append(("scope", None))
    worker._remove_checkout = lambda: calls.append(("checkout", None))
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    if verdict == "CANCELLED":
        worker._save_state(cancel_reason="operator requested cancellation")
    try:
        assert worker._finalize_lane(terminal["exit_code"]) == terminal["exit_code"]
        assert calls[0][0] == "teardown" and len(calls[0][1]) == 1
        assert [call for call in calls if call[0] == "containers"] == [
            ("containers", True), ("containers", False),
        ]
        assert calls.index(("checkout", None)) < len(calls) - 1
        assert published[0][1]["final_state"] == expected_state
        if verdict == "CANCELLED":
            assert published[0][1]["reason"] == "operator requested cancellation"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure, reason", [
    ("term", "TERM failed; cancellation finalization is refused"),
    ("missing-client", "thrashguard-deregister-unavailable"),
    ("deregister", "thrashguard-deregister-failed"),
    ("unknown-guard", "thrashguard-presence-unknown"),
])
def test_finalize_lane_keeps_charge_on_unproved_cancel_guard_state(tmp_path, failure, reason):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    guard_present = True if failure in {"missing-client", "deregister"} else None if failure == "unknown-guard" else False
    worker._save_state(cancel_requested=True, lane_mode="host", guard={"present": guard_present})
    if failure == "term":
        worker._save_state(stop_signal="failed", reason="TERM failed; cancellation finalization is refused")
    elif failure == "deregister":
        class _Guard:
            def deregister(self, _job_id):
                raise OSError("guard offline")
        worker.thrashguard_client = _Guard()
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("end retry loop"))
    with pytest.raises(StopRetry):
        worker._finalize_lane(0)
    state = worker._state()
    assert state["state"] == "stopping" and reason in state["reason"]
    assert not (_job_dir / "terminal-pending.json").exists()
    assert not (_job_dir / "result.json").exists()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_uploaded_object_scan_filters_bad_entries_and_wraps_directory_errors(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    content = b"verified bundle bytes"
    digest = hashlib.sha256(content).hexdigest()
    (upload_dir / digest).write_bytes(content)
    (upload_dir / "not-a-digest").write_bytes(content)
    (upload_dir / ("a" * 64)).write_bytes(b"wrong content")
    (upload_dir / ("b" * 64)).mkdir()
    (upload_dir / ("c" * 64)).symlink_to(upload_dir / digest)
    try:
        assert worker._uploaded_objects("in.bundle") == [(digest, len(content))]
        monkeypatch.setattr(
            executor_worker_module, "open_beneath",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("denied")),
        )
        with pytest.raises(AdmissionError, match="cannot inspect host upload objects"):
            worker._uploaded_objects("in.bundle")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_checkout_ref_synchronization_always_removes_untrusted_main_refs(tmp_path):
    class _Commands:
        def __init__(self):
            self.calls = []
            self.absence_queries = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            if "rev-parse" in argv:
                reference = argv[-1]
                self.absence_queries.append(reference)
                if reference in {"main^{object}", "origin/main^{object}"}:
                    return CommandResult(1, b"", b"missing")
                raise AssertionError(f"unexpected ref query: {reference!r}")
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["base"] = None
    commands = _Commands()
    worker.runner = commands
    try:
        worker._synchronize_job_refs()
        deleted = [call for call in commands.calls if "-d" in call]
        assert any("refs/remote-gate/base" in call for call in deleted)
        assert any("refs/remotes/origin/main" in call for call in deleted)
        assert any("refs/heads/main" in call for call in deleted)
        assert commands.absence_queries == ["main^{object}", "origin/main^{object}"]

        commands.calls.clear()
        commands.absence_queries.clear()
        worker.request["base"] = SHA
        worker._synchronize_job_refs()
        assert any("refs/remote-gate/base" in call and SHA in call for call in commands.calls)
        assert any("refs/remotes/origin/main" in call and "-d" in call for call in commands.calls)
        assert any("refs/heads/main" in call and "-d" in call for call in commands.calls)
        assert commands.absence_queries == ["main^{object}", "origin/main^{object}"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_declared_main_base_requires_an_explicit_request_base(tmp_path):
    class _BaseRunner:
        def __init__(self):
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    commands = _BaseRunner()
    worker.runner = commands
    worker.request.pop("base", None)
    try:
        with pytest.raises(AdmissionError, match="lane base 'main' requires an explicit request base"):
            worker._check_declared_base({"base": "main"})
        with pytest.raises(AdmissionError, match="lane base 'origin/main' requires an explicit request base"):
            worker._check_declared_base({"base": "origin/main"})
        assert commands.calls == []

        worker.request["base"] = SHA
        worker._check_declared_base({"base": "main"})
        assert commands.calls[-1][-1] == f"{SHA}^{{commit}}"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_copy_seed_refs_uses_only_release_tags_and_never_seed_main(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)

    class _RefRunner:
        def __init__(self):
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            if "for-each-ref" in argv:
                return CommandResult(
                    0,
                    b"refs/tags/run-gate-v25.1.0\nrefs/tags/notes\nrefs/tags/assay-v7.2.0\n",
                )
            return CommandResult(0)

    commands = _RefRunner()
    worker.runner = commands
    try:
        worker._copy_seed_refs(SHA)
        fetches = [call for call in commands.calls if "fetch" in call]
        assert all("refs/remotes/origin/main" not in call for call in fetches)
        assert [call[-1] for call in fetches] == [
            "+refs/tags/run-gate-v25.1.0:refs/tags/run-gate-v25.1.0",
            "+refs/tags/assay-v7.2.0:refs/tags/assay-v7.2.0",
        ]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("seed", [None, SHA])
def test_checkout_reset_opens_successful_new_or_seeded_clone(tmp_path, seed):
    class _Commands:
        def __init__(self, repo, checkout_rel):
            self.repo = repo
            self.checkout_rel = checkout_rel
            self.calls = []

        def run(self, argv, **_kwargs):
            self.calls.append(list(argv))
            if argv[0] == "git" and argv[1] in {"init", "clone"}:
                (self.repo / self.checkout_rel).mkdir(parents=True, exist_ok=True)
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    if seed is not None:
        (worker.repo_root / seed).mkdir(exist_ok=True)
    commands = _Commands(worker.repo_root, worker.checkout_rel)
    worker.runner = commands
    try:
        assert worker._reset_checkout(seed) is True
        assert worker.checkout_fd >= 0
        git_call = next(call for call in commands.calls if call[0] == "git")
        assert ("clone" if seed else "init") in git_call
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_create_checkout_verifies_base_checkout_head_and_records_host_sha(tmp_path):
    class _Commands:
        def __init__(self, repo, checkout_rel):
            self.repo = repo
            self.checkout_rel = checkout_rel
            self.calls = []

        def run(self, argv, **_kwargs):
            call = list(argv)
            self.calls.append(call)
            if call[:2] == ["git", "clone"]:
                (self.repo / self.checkout_rel).mkdir(parents=True, exist_ok=True)
            if "rev-parse" in call:
                if call[-1] == "HEAD":
                    return CommandResult(0, f"{SHA}\n".encode(), b"")
                if call[-1] in {"main^{object}", "origin/main^{object}"}:
                    return CommandResult(1, b"", b"missing")
            return CommandResult(0)

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    (worker.repo_root / SHA).mkdir(exist_ok=True)
    commands = _Commands(worker.repo_root, worker.checkout_rel)
    worker.runner = commands
    worker.request.update(repo="vbpub", sha=SHA, base=SHA)
    helper_calls = []

    def helper(mode, *args, **kwargs):
        helper_calls.append((mode, args, kwargs))
        if mode == "prepare":
            (worker.repo_root / ".fleetd-worktrees").mkdir(exist_ok=True)
        return CommandResult(0)

    worker._helper = helper
    try:
        worker._create_checkout()
        assert any("cat-file" in call and f"{SHA}^{{commit}}" in call for call in commands.calls)
        assert any("checkout" in call and SHA in call for call in commands.calls)
        assert any("refs/remote-gate/base" in call and SHA in call for call in commands.calls)
        assert any("rev-parse" in call and call[-1] == "HEAD" for call in commands.calls)
        assert any("rev-parse" in call and call[-1] == "main^{object}" for call in commands.calls)
        assert any("rev-parse" in call and call[-1] == "origin/main^{object}" for call in commands.calls)
        assert worker._state()["checkout"] == {"ready": True, "sha": SHA}
        assert helper_calls[0][0:2] == ("prepare", ("--relative", ".fleetd-worktrees"))
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("damage, message", [
    ("missing", "event file is missing"),
    ("symlink", "event file is unreadable"),
    ("mode", "unsafe ownership or links"),
    ("hardlink", "unsafe ownership or links"),
])
def test_event_reader_refuses_untrusted_file_boundaries(tmp_path, damage, message):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    event_dir = worker.repo_root.parent / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / f"{worker.job_id}.jsonl"
    if damage != "missing":
        event_path.write_text("", encoding="utf-8")
        event_path.chmod(0o600)
    if damage == "symlink":
        event_path.unlink()
        event_path.symlink_to(event_dir / "target")
    elif damage == "mode":
        event_path.chmod(0o644)
    elif damage == "hardlink":
        (event_dir / "second-link").hardlink_to(event_path)
    worker.event_rel = f".fleetd-events/vbpub/{worker.job_id}.jsonl"
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._read_events()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_event_reader_accepts_reason_field_and_null_lane_exit_code(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    event_dir = worker.repo_root.parent / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / f"{worker.job_id}.jsonl"
    events = [
        {
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-started",
            "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": False,
            "reason": "host lane",
        },
        {
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
            "lane": "r0-r1", "verdict": "ERROR", "exit_code": 79, "lane_exit_code": None,
        },
    ]
    event_path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    event_path.chmod(0o600)
    worker.event_rel = f".fleetd-events/vbpub/{worker.job_id}.jsonl"
    try:
        assert worker._read_events() == events
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_constructs_bound_argv_environment_and_persists_child_status(tmp_path):
    class _Process:
        pid = 4242

        def __init__(self):
            self.statuses = [None, 0]

        def poll(self):
            return self.statuses.pop(0)

    class _Commands:
        def __init__(self):
            self.started = None

        def start(self, argv, *, cwd_fd, env, output_fd):
            self.started = (list(argv), cwd_fd, dict(env), output_fd)
            return process

    process = _Process()
    commands = _Commands()
    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub", base=SHA, extra_argv=["--strict"])
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, commands, request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._environment = lambda: {"PATH": "/usr/bin", "RUN_GATE_PROFILE": "off"}
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        status = worker._run_lane("/usr/bin/run-gate", "ephemeral", {"image": "tester:local"}, None)
        assert status == 0
        argv, cwd_fd, env, output_fd = commands.started
        assert argv[:5] == ["/usr/bin/run-gate", "r0-r1", "--strict", "--base", SHA]
        assert argv[-2:] == ["--job-id", worker.job_id]
        assert argv[-4] == "--event-file"
        assert argv[-3] == str(worker.event_path)
        assert cwd_fd == worker.project_fd and output_fd >= 0
        assert env["RUN_GATE_TESTER_UNIFIED_IMAGE"] == "tester:local"
        assert worker._state()["lane_process_status"] == 0
        assert worker._state()["lane_status_owner"] == "worker"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("poll_case", ["exited-during-settle", "poll-error-then-exit"])
def test_run_lane_releases_memory_ticket_when_child_exits_or_poll_errors(tmp_path, poll_case):
    class _Process:
        pid = 4243

        def __init__(self):
            self.statuses = [0] if poll_case == "exited-during-settle" else [RuntimeError("poll failed"), 0]

        def poll(self):
            result = self.statuses.pop(0)
            if isinstance(result, BaseException):
                raise result
            return result

    process = _Process()

    class _Commands:
        def start(self, *_args, **_kwargs):
            return process

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._environment = lambda: {"PATH": "/usr/bin"}
    worker.waiter = lambda _seconds: None
    lock_fd = os.open(worker.state_dir / "memory-lock", os.O_CREAT | os.O_RDWR, 0o600)
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, lock_fd) == 0
        assert worker.memory_lock_fd == -1
        assert worker._state()["lane_process_status"] == 0
        with pytest.raises(OSError):
            os.fstat(lock_fd)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_refuses_non_string_extra_arguments_before_child_start(tmp_path):
    class _Commands:
        def start(self, *_args, **_kwargs):
            pytest.fail("invalid argv must be rejected before start")

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub", extra_argv=["--valid", 4])
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        with pytest.raises(AdmissionError, match="extra_argv is invalid"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_gate_selection_deduplicates_the_fallback_and_handles_bad_version_parser(tmp_path, monkeypatch):
    from fleetd.executor_worker import _RG_FALLBACK

    runner = _VersionRunner({_RG_FALLBACK: CommandResult(0, b"run-gate 25.11.0\n", b"")})
    worker = _worker(tmp_path, runner, finder=lambda _name: _RG_FALLBACK)
    try:
        assert worker._select_run_gate() == (_RG_FALLBACK, "25.11.0")
        assert len(runner.calls) == 1
    finally:
        os.close(worker.repo_root_fd)

    bad_version_dir = tmp_path / "bad-version"
    bad_version_dir.mkdir()
    runner = _VersionRunner({_RG_FALLBACK: CommandResult(0, b"run-gate 25.11.0\n", b"")})
    worker = _worker(bad_version_dir, runner, finder=lambda _name: _RG_FALLBACK)
    monkeypatch.setattr(executor_worker_module, "_version_from_output", lambda _output: "unsupported-version")
    try:
        with pytest.raises(AdmissionError, match="no usable run-gate"):
            worker._select_run_gate()
    finally:
        os.close(worker.repo_root_fd)


def test_prerequisite_refusals_cover_invalid_project_image_and_persistent_runner(tmp_path):
    worker, runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker._select_run_gate = lambda: ("run-gate", "25.0.2")
    worker.request.update(project=None, lane="r0-r1")
    try:
        with pytest.raises(AdmissionError, match="project or lane is invalid"):
            worker._prerequisites()
        worker.request["project"] = "."
        (checkout / "run-gate.toml").write_text(
            "[lanes.r0-r1]\nenvironment='container'\n"
            "[environments.container]\nmode='ephemeral'\nimage_env=7\n",
            encoding="utf-8",
        )
        worker._environment = lambda: {}
        with pytest.raises(AdmissionError, match="no resolved image"):
            worker._prerequisites()
        (checkout / "run-gate.toml").write_text(
            "[lanes.r0-r1]\nenvironment='exec'\n"
            "[environments.exec]\nmode='exec'\ncontainer_name='invalid/name'\n",
            encoding="utf-8",
        )
        with pytest.raises(AdmissionError, match="runner name is invalid"):
            worker._prerequisites()
        (checkout / "run-gate.toml").write_text(
            "[lanes.r0-r1]\nenvironment='exec'\n"
            "[environments.exec]\nmode='exec'\ncontainer_name='persistent-runner'\n",
            encoding="utf-8",
        )
        worker.docker = type("_Docker", (), {"inspect": lambda _self, _name: None})()
        with pytest.raises(AdmissionError, match="is not running"):
            worker._prerequisites()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_user_zero_gid_and_base_refusal_paths(tmp_path):
    class _Docker:
        def __init__(self):
            self.calls = []

        def check_passwd(self, *args, **kwargs):
            self.calls.append((args, kwargs))

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    docker = _Docker()
    worker.docker = docker
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    try:
        worker._check_lane_user("image", {}, {"user": "0"})
        worker._check_lane_user("image", {}, {"user": "00"})
        worker._check_lane_user("image", {}, {"user": "23"})
        assert docker.calls[-1][1] == {"expected_gid": None}
        worker._check_lane_user("image", {}, {"user": "23:44"})
        assert docker.calls[-1][1] == {"expected_gid": 44}
        with pytest.raises(AdmissionError, match="gid is invalid"):
            worker._check_lane_user("image", {}, {"user": "23:not-a-gid"})
        worker._check_lane_user("image", {"Config": {"User": "named"}}, {})
        assert docker.calls[-1][0][1] == "named"

        worker._check_declared_base({})
        for base in ("", "-bad", "bad\0ref"):
            with pytest.raises(AdmissionError, match="invalid comparison base"):
                worker._check_declared_base({"base": base})
        worker.runner = _VersionRunner({"git": CommandResult(1, b"", b"missing")})
        with pytest.raises(AdmissionError, match="is missing from the host checkout"):
            worker._check_declared_base({"base": SHA})
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_seed_store_invalid_descriptor_and_tracked_check_refusal(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["stores"] = {"seed": "invalid"}
    try:
        with pytest.raises(AdmissionError, match="invalid-descriptor"):
            worker._seed_stores()
        assert worker._find_seed_upload("bad", 5) is None
        payload = b"seed archive"
        digest = hashlib.sha256(payload).hexdigest()
        worker.request["stores"] = {"seed": {"path": "cache/store", "sha256": digest, "bytes": len(payload)}}
        worker._find_seed_upload = lambda _digest, _size: "assay-seed-1.tgz"
        worker.runner = _VersionRunner({"git": CommandResult(1, b"", b"git error")})
        with pytest.raises(AdmissionError, match="tracked-check"):
            worker._seed_stores()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_seed_upload_scanner_rejects_checksum_candidates_and_wraps_io_errors(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_root = worker.state_dir / "uploads" / worker.group
    (upload_root / "assay-seed-1.tgz").mkdir(parents=True)
    calls = []

    def objects(name):
        calls.append(name)
        if name == "assay-seed-1.tgz":
            return [("a" * 64, 20)]
        if name == "assay-seed-1.tgz.sha256":
            return [("b" * 64, 513)]
        return []

    worker._uploaded_objects = objects
    try:
        assert worker._find_seed_upload("a" * 64, 20) is None
        assert calls == ["assay-seed-1.tgz", "assay-seed-1.tgz.sha256"]
        monkeypatch.setattr(
            executor_worker_module, "open_beneath",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("denied")),
        )
        with pytest.raises(AdmissionError, match="cannot inspect seed upload directory"):
            worker._find_seed_upload("a" * 64, 20)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_open_upload_object_refuses_non_regular_and_unreadable_objects(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group / "in.bundle"
    upload_dir.mkdir(parents=True)
    digest = "d" * 64
    (upload_dir / digest).mkdir()
    real_open_beneath = executor_worker_module.open_beneath

    def open_directory_for_final_file(root_fd, relative, *, directory=False):
        if relative == digest and not directory:
            return os.open(upload_dir / digest, os.O_RDONLY | os.O_DIRECTORY)
        return real_open_beneath(root_fd, relative, directory=directory)

    monkeypatch.setattr(executor_worker_module, "open_beneath", open_directory_for_final_file)
    try:
        with pytest.raises(AdmissionError, match="not a regular file"):
            worker._open_upload_object("in.bundle", digest)
        monkeypatch.setattr(
            executor_worker_module, "open_beneath",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("denied")),
        )
        with pytest.raises(AdmissionError, match="cannot open uploaded object"):
            worker._open_upload_object("in.bundle", digest)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_cancel_checkpoint_prevents_start_and_clears_live_marker(tmp_path):
    class _Commands:
        def start(self, *_args, **_kwargs):
            pytest.fail("cancel checkpoint must run before child start")

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    worker._save_state(cancel_requested=True, cancel_reason="operator requested stop")
    try:
        with pytest.raises(AdmissionError, match="operator requested stop"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
        state = worker._state()
        assert state["lane_may_be_live"] is False
        assert state["lane_start_attempted"] is False
        assert state["lane_status_owner"] == "worker"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_refuses_invalid_repo_and_retains_live_marker_on_other_checkpoint_error(tmp_path):
    class _Commands:
        def start(self, *_args, **_kwargs):
            pytest.fail("checkpoint or repo validation must refuse before child start")

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker.request["repo"] = None
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        with pytest.raises(AdmissionError, match="request repo is invalid"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
        os.close(worker.project_fd)
        worker.project_fd = -1
        worker.request["repo"] = "vbpub"
        checkpoint_calls = {"count": 0}

        def fail_checkpoint():
            checkpoint_calls["count"] += 1
            if checkpoint_calls["count"] == 1:
                raise AdmissionError(ExitCode.RUNNER_FAILURE, "state is unreadable")

        worker._cancel_checkpoint = fail_checkpoint
        with pytest.raises(AdmissionError, match="state is unreadable"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
        state = worker._state()
        assert state["lane_may_be_live"] is True
        assert state["lane_status_owner"] == "worker"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_memory_settle_does_not_swallow_non_cancel_checkpoint_failures(tmp_path):
    class _Process:
        pid = 4250

        def poll(self):
            return None

    process = _Process()

    class _Commands:
        def start(self, *_args, **_kwargs):
            return process

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    checkpoint_calls = {"count": 0}

    def fail_after_start():
        checkpoint_calls["count"] += 1
        if checkpoint_calls["count"] == 2:
            raise AdmissionError(ExitCode.RUNNER_FAILURE, "state read failed after start")

    worker._cancel_checkpoint = fail_after_start
    lock_fd = os.open(worker.state_dir / "memory-lock", os.O_CREAT | os.O_RDWR, 0o600)
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        with pytest.raises(AdmissionError, match="state read failed after start"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, lock_fd)
        state = worker._state()
        assert state["lane_may_be_live"] is True
        assert state["lane_pid"] == process.pid
        assert worker.memory_lock_fd == -1
        with pytest.raises(OSError):
            os.fstat(lock_fd)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_poll_errors_and_cancel_checks_stay_in_the_worker(tmp_path):
    class _Process:
        pid = 4251

        def __init__(self):
            self.statuses = [RuntimeError("poll one"), None, 0]

        def poll(self):
            result = self.statuses.pop(0)
            if isinstance(result, BaseException):
                state_control["fail_next_state"] = True
                raise result
            return result

    state_control = {"fail_next_state": False}
    process = _Process()

    class _Commands:
        def start(self, *_args, **_kwargs):
            worker._save_state(cancel_requested=True, cancel_reason="test cancel")
            return process

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    original_state = worker._state

    def state_reader():
        if state_control["fail_next_state"]:
            state_control["fail_next_state"] = False
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "transient state read")
        return original_state()

    worker._state = state_reader
    stops = []

    def refuse_signal(_process):
        stops.append("worker-stop")
        raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "stop retry")

    worker._request_worker_stop = refuse_signal
    final_calls = []

    def follow(*, final):
        final_calls.append(final)
        if final:
            raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "final event unreadable")

    worker._follow_lane_events = follow
    worker.waiter = lambda _seconds: None
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert stops == ["worker-stop"]
        assert worker.lane_error == "final event unreadable"
        assert final_calls[-1] is True
        assert worker._state()["lane_process_status"] == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_checks_cancel_before_and_after_each_wait(tmp_path):
    class _Process:
        pid = 4252

        def __init__(self):
            self.statuses = [None, None, 0]

        def poll(self):
            return self.statuses.pop(0)

    process = _Process()

    class _Commands:
        def start(self, *_args, **_kwargs):
            worker._save_state(cancel_requested=True, cancel_reason="test cancel")
            return process

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    stop_calls = []
    worker._request_worker_stop = lambda _process: stop_calls.append("stop")
    worker._follow_lane_events = lambda **_kwargs: None
    worker.waiter = lambda _seconds: None
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert stop_calls == ["stop", "stop"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_runner_input_uses_bounded_collector_with_timeout_and_inherited_source_fd(tmp_path):
    observed = {}

    def bounded_runner(argv, timeout, **kwargs):
        observed.update(argv=list(argv), timeout=timeout, **kwargs)
        return CommandResult(0, b"", b"recovered")

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1001, (1001,)), bounded_runner=bounded_runner,
    )
    source_fd, write_fd = os.pipe()
    os.close(write_fd)
    cwd_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        result = runner.run_with_input(
            ["helper"], cwd_fd=cwd_fd, env={"PATH": "/usr/bin"}, source_fd=source_fd, timeout=7,
        )
        assert result == CommandResult(0, b"", b"recovered")
        assert observed["argv"] == ["helper"]
        assert observed["timeout"] == 7
        assert observed["environment"] == {"PATH": "/usr/bin"}
        assert observed["cwd"] == "/"
        assert observed["stdin"] == source_fd
        assert set(observed["pass_fds"]) == {cwd_fd, source_fd}
        assert observed["output_limit"] == executor_worker_module.MAX_RUNNER_QUERY_OUTPUT_BYTES
    finally:
        os.close(source_fd)
        os.close(cwd_fd)


def test_memory_admission_refuses_when_available_memory_never_recovers(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["resources"] = {"declared_peak_bytes": 64 * 1024 * 1024}
    worker.meminfo_reader = lambda: "MemTotal: 1048576 kB\nMemAvailable: 0 kB\n"
    waits = []
    worker.waiter = waits.append
    monkeypatch.setattr(executor_worker_module, "_MEMORY_WAIT_S", 0)
    try:
        with pytest.raises(AdmissionError, match="memory admission wait expired"):
            worker._memory_admission()
        assert waits == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_seed_upload_rejects_a_validly_hashed_but_wrong_checksum_sidecar(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    payload = b"candidate seed archive"
    payload_digest = hashlib.sha256(payload).hexdigest()
    sidecar = f"{'0' * 64}  assay-seed-1.tgz\n".encode("ascii")
    sidecar_digest = hashlib.sha256(sidecar).hexdigest()
    upload_root = worker.state_dir / "uploads" / worker.group
    archive_dir = upload_root / "assay-seed-1.tgz"
    checksum_dir = upload_root / "assay-seed-1.tgz.sha256"
    archive_dir.mkdir(parents=True)
    checksum_dir.mkdir()
    (archive_dir / payload_digest).write_bytes(payload)
    (checksum_dir / sidecar_digest).write_bytes(sidecar)
    try:
        assert worker._find_seed_upload(payload_digest, len(payload)) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_job_container_stop_proof_can_confirm_without_removal(tmp_path):
    container_id = "d" * 64

    class _Docker:
        removed = False

        def job_containers(self, job_id):
            assert job_id == "controller-run-1"
            return (container_id,)

        def inspect(self, target):
            assert target == container_id
            return {
                "Id": container_id,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": False},
            }

        def remove_stopped(self, _target):
            self.removed = True

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    docker = _Docker()
    worker.docker = docker
    try:
        worker._ensure_job_containers_stopped(remove=False)
        assert docker.removed is False
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_complete_admission_refuses_a_closed_inherited_lock(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.group = "controller"
    worker.request_digest = "a" * 64
    worker.lock_fd = 987654
    try:
        with pytest.raises(AdmissionError, match="inherited admission lock is unavailable"):
            worker._complete_admission({"verdict": "PASS"})
        assert worker.lock_fd == 987654
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_memory_admission_refuses_an_unavailable_ticket_without_waiting(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["resources"] = {"declared_peak_bytes": 2 * 1024 * 1024}
    lock_path = worker.state_dir / "memory-admit.lock"
    held_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(held_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    monkeypatch.setattr(executor_worker_module, "_MEMORY_WAIT_S", 0)
    waits = []
    worker.waiter = waits.append
    try:
        with pytest.raises(AdmissionError, match="memory admission ticket wait expired"):
            worker._memory_admission()
        assert waits == []
    finally:
        fcntl.flock(held_fd, fcntl.LOCK_UN)
        os.close(held_fd)
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_declared_base_accepts_a_commit_present_in_the_host_checkout(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    runner = _VersionRunner({"git": CommandResult(0, b"", b"")})
    worker.runner = runner
    try:
        worker._check_declared_base({"base": "refs/remotes/origin/main"})
        assert runner.calls[0][3:] == ["cat-file", "-e", "refs/remotes/origin/main^{commit}"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("project,lane", [(None, "r0-r1"), (".", None)])
def test_run_lane_refuses_non_string_project_or_lane_before_side_effects(tmp_path, project, lane):
    class _Runner:
        def start(self, *_args, **_kwargs):
            pytest.fail("invalid request identity must be rejected before child start")

    request = _submit()
    request.update(project=project, lane=lane, repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Runner(), request=request)
    try:
        with pytest.raises(AdmissionError, match="request project or lane is invalid"):
            worker._run_lane("run-gate", "host", {"runner_name": None}, None)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("updates,cancel", [
    ({"stop_signal": "sent"}, True),
    ({"cancel_refused": True}, True),
    ({"guard_deregistered": True}, True),
    ({"ordinary": True}, False),
])
def test_retry_state_save_handles_cancel_probe_skip_and_false_cases(tmp_path, updates, cancel):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(cancel_requested=cancel)
    real_save = worker._save_state
    attempts = []

    def fail_once(**values):
        attempts.append(dict(values))
        if len(attempts) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "transient state error")
        return real_save(**values)

    worker._save_state = fail_once
    worker.runner_process = type("Process", (), {"pid": 778, "poll": lambda _self: None})()
    worker.process_signals = type("Signals", (), {
        "terminate_group": lambda *_args: pytest.fail("cancel probe must not run for terminal updates"),
    })()
    waits = []
    worker.waiter = waits.append
    try:
        state = worker._retry_state_save(**updates)
        assert all(state.get(key) == value for key, value in updates.items())
        assert waits == [1]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("cancel", [False, True])
def test_finalize_lane_completes_verified_host_result_and_cancel_guard(tmp_path, cancel):
    class _Guard:
        def __init__(self):
            self.calls = []

        def deregister(self, job_id):
            self.calls.append(job_id)

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(
        lane_mode="host", runner_name=None, cancel_requested=cancel,
        cancel_reason="operator cancellation" if cancel else None,
        guard={"present": True if cancel else False},
    )
    events = []
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: events
    worker._validate_run_gate_after_run = lambda: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []
    worker._collect = lambda: {"status": "none"}
    published = []
    worker._publish_terminal = lambda terminal, **kwargs: published.append((dict(terminal), kwargs))
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    terminal = {
        "verdict": "CANCELLED" if cancel else "PASS",
        "exit_code": int(ExitCode.CANCELLED) if cancel else 0,
        "lane": "r0-r1", "api": "fleet-host-agent/1",
        "collected_at": "2026-11-27T00:00:00Z", "result_sha256": "a" * 64,
        "result_size": 17, "binding_reasons": [],
    }

    def bind(_events, _status, _containers, *, cancelled=False):
        assert cancelled is cancel
        (job_dir / "result-pending.json").write_text(json.dumps({
            "containers": [], "binding": {"status": "verified", "reasons": []},
        }), encoding="utf-8")
        return terminal

    worker._bind_verdict = bind
    guard = _Guard()
    worker.thrashguard_client = guard
    try:
        assert worker._finalize_lane(terminal["exit_code"]) == terminal["exit_code"]
        assert len(published) == 1
        assert published[0][1]["final_state"] == ("cancelled" if cancel else "done")
        assert guard.calls == ([worker.job_id] if cancel else [])
        if cancel:
            assert published[0][1]["reason"] == "operator cancellation"
        assert (job_dir / "terminal-pending.json").is_file()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("mode,cancel,events,reason", [
    ("exec", True, [], "exec-cancel-cannot-prove-runner-process-stopped"),
    ("exec", False, [], "exec-end-without-run-gate-verdict"),
])
def test_finalize_lane_refuses_exec_end_without_stop_proof(tmp_path, mode, cancel, events, reason):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(lane_mode=mode, cancel_requested=cancel, guard={"present": False})
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: events
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("stop retrying"))
    try:
        with pytest.raises(StopRetry):
            worker._finalize_lane(0)
        assert reason in worker._state()["reason"]
        assert worker._state()["retry_required"] is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_retries_unobserved_events_and_transient_event_reader_failure(tmp_path):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(lane_mode="host")
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: [{"event": "lane-started", "lane": "r0-r1"}]
    waits = []

    def stop_retry(_seconds):
        waits.append(1)
        raise StopRetry(f"wait {len(waits)}")

    worker.waiter = stop_retry
    try:
        with pytest.raises(StopRetry, match="wait 1"):
            worker._finalize_lane(0)
        worker.event_cursor = 0
        worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
            AdmissionError(ExitCode.QUEUED_WITHDRAWN, "event transport unavailable"),
        )
        with pytest.raises(StopRetry, match="wait 2"):
            worker._finalize_lane(0)
        assert "event transport unavailable" in worker._state()["reason"]
        assert worker._state()["retry_required"] is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("exit_code,reason,verdict", [
    (int(ExitCode.REFUSAL), "invalid request", "ERROR"),
    (int(ExitCode.PREREQUISITE_MISSING), "Run-Gate missing", "ERROR"),
    (int(ExitCode.PREREQUISITE_MISSING), "image missing", "NOT_RUN"),
    (int(ExitCode.RUNNER_FAILURE), "worker did not start", "NOT_RUN"),
    (int(ExitCode.CANCELLED), "operator cancelled", "CANCELLED"),
])
def test_finish_unstarted_maps_pre_lane_outcomes_and_publishes_terminal_record(
    tmp_path, exit_code, reason, verdict,
):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.group = "controller"
    worker.request_digest = "a" * 64
    worker.checkout_rel = ""
    worker.runner = None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    published = []
    worker._publish_terminal = lambda terminal, **kwargs: published.append((dict(terminal), kwargs))
    try:
        assert worker._finish_unstarted(exit_code, reason) == exit_code
        assert len(published) == 1
        assert published[0][0]["verdict"] == verdict
        assert published[0][1]["final_state"] == ("cancelled" if verdict == "CANCELLED" else "failed")
        assert (job_dir / "result-pending.json").is_file()
        assert (job_dir / "terminal-pending.json").is_file()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finish_unstarted_keeps_charge_for_live_lane_or_missing_identity(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(lane_may_be_live=True)
    try:
        assert worker._finish_unstarted(79, "uncertain start") == int(ExitCode.QUEUED_WITHDRAWN)
        assert "could not be confirmed stopped" in worker._state()["reason"]
        worker._save_state(lane_may_be_live=False)
        worker.group = ""
        assert worker._finish_unstarted(79, "missing durable identity") == int(ExitCode.QUEUED_WITHDRAWN)
        assert "inherited admission lock" in worker._state()["reason"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_collect_artifacts_only_and_absent_store_preserves_explicit_status(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker._saved_collection = lambda _store_rel: None
    calls = []

    def write_archive(helper, destination, _arguments, *, kind, **_kwargs):
        calls.append((helper, destination, kind))
        part = job_dir / f".{destination}.part"
        if kind == "artifacts":
            content = b"verified artifacts"
            part.write_bytes(content)
            return hashlib.sha256(content).hexdigest(), len(content), {"files": ["log.txt"]}
        part.write_bytes(b"")
        return "", 0, {"status": "absent", "reason": None, "log": "STORE-ABSENT store"}

    worker._write_archive_from_runner = write_archive
    try:
        worker.request["stores"] = None
        artifacts_only = worker._collect()
        assert artifacts_only["store_rel"] is None
        assert artifacts_only["store"] == {"status": "none"}
        assert (job_dir / "artifacts.tgz").is_file()

        worker._save_state(collection=None)
        worker.request["stores"] = {"collect": "store"}
        for stale in (
            ".assay-store.tgz.part", "assay-store.tgz", "assay-store.tgz.sha256",
            ".assay-store.tgz.sha256.part",
        ):
            (job_dir / stale).write_bytes(b"stale")
        absent = worker._collect()
        assert absent["store_rel"] == "store"
        assert absent["store"]["status"] == "absent"
        assert not (job_dir / ".assay-store.tgz.part").exists()
        assert not (job_dir / "assay-store.tgz").exists()
        assert not (job_dir / "assay-store.tgz.sha256").exists()
        log = (job_dir / "job.log").read_text(encoding="utf-8")
        assert "STORE-ABSENT store" in log
        assert calls == [
            ("archive-artifacts", "artifacts.tgz", "artifacts"),
            ("archive-artifacts", "artifacts.tgz", "artifacts"),
            ("archive-store", "assay-store.tgz", "store"),
        ]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_collect_store_failure_removes_part_and_keeps_artifact_archive(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["stores"] = {"collect": ["store"]}
    worker._saved_collection = lambda _store_rel: None
    calls = []

    def write_archive(_helper, destination, _arguments, *, kind, **_kwargs):
        part = job_dir / f".{destination}.part"
        part.write_bytes(b"artifact" if kind == "artifacts" else b"partial store")
        calls.append(kind)
        if kind == "store":
            raise AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "store stream was unreadable")
        content = b"artifact"
        return hashlib.sha256(content).hexdigest(), len(content), {"files": []}

    worker._write_archive_from_runner = write_archive
    try:
        with pytest.raises(AdmissionError, match="store stream was unreadable"):
            worker._collect()
        assert calls == ["artifacts", "store"]
        assert (job_dir / "artifacts.tgz").is_file()
        assert not (job_dir / ".assay-store.tgz.part").exists()
        assert "collection" not in worker._state()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("mode,container_id", [
    ("host", None),
    ("ephemeral", None),
])
def test_wait_for_lane_containers_accepts_host_event_and_refuses_missing_container_id(
    tmp_path, mode, container_id,
):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker._save_state(lane_mode=mode, runner_name=None)
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    worker._read_events = lambda **_kwargs: [event]
    worker.docker = type("Docker", (), {"inspect": lambda *_args: None})()
    try:
        if mode == "host":
            assert worker._wait_for_lane_containers() == [event]
            assert worker._state()["live_containers"] == []
        else:
            with pytest.raises(AdmissionError, match="has no full container id"):
                worker._wait_for_lane_containers()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_wait_for_lane_containers_requires_inspect_for_container_events(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    worker.docker = object()
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: [{
        "event": "lane-started", "lane": "r0-r1", "container_id": "e" * 64,
    }]
    try:
        with pytest.raises(AdmissionError, match="inspect provider is unavailable"):
            worker._wait_for_lane_containers()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_event_follower_marks_invalid_lane_and_ignores_retryable_event_read(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._read_events = lambda **_kwargs: [{"event": "lane-started", "lane": None}]
    try:
        worker._follow_lane_events(final=False)
        assert worker.lane_error == "lane-started event has no lane"
        assert worker.event_cursor == 0
        worker.lane_error = None
        worker.event_cursor = 0
        worker._read_events = lambda **_kwargs: (_ for _ in ()).throw(
            AdmissionError(ExitCode.QUEUED_WITHDRAWN, "event is not readable yet"),
        )
        worker._follow_lane_events(final=False)
        assert worker.lane_error is None and worker.event_cursor == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_job_container_query_and_inspect_wrap_non_admission_errors(tmp_path):
    container_id = "e" * 64

    class _QueryFailure:
        def job_containers(self, _job_id):
            raise RuntimeError("daemon unavailable")

        def inspect(self, _target):
            return None

        def remove_stopped(self, _target):
            pytest.fail("query failure must not remove containers")

    class _InspectFailure:
        def job_containers(self, _job_id):
            return (container_id,)

        def inspect(self, _target):
            raise RuntimeError("inspect transport failed")

        def remove_stopped(self, _target):
            pytest.fail("inspect failure must not remove containers")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        worker.docker = _QueryFailure()
        with pytest.raises(AdmissionError, match="query failed: daemon unavailable"):
            worker._ensure_job_containers_stopped(remove=True)
        worker.docker = _InspectFailure()
        with pytest.raises(AdmissionError, match="inspect .* failed: inspect transport failed"):
            worker._ensure_job_containers_stopped(remove=True)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_mode_resolves_captured_and_sharded_lane_facts(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    try:
        worker._save_state(lane_mode="host", runner_name=9)
        assert worker._container_mode("r0-r1") == ("host", None)
        worker._save_state(lane_mode="unrecognized", runner_name=None)
        assert worker._container_mode("r0-r1.shard1of2") == ("host", None)
        worker.request["project"] = None
        with pytest.raises(AdmissionError, match="request project is invalid"):
            worker._container_mode("r0-r1.shard1of2")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_observation_requires_exact_mount_identity_labels_and_state(tmp_path):
    container_id = "f" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", sha=SHA, lane="r0-r1")
    source = str(worker.repo_root / worker.checkout_rel)
    labels = {
        "run-gate.repo": "vbpub", "run-gate.project": ".", "run-gate.lane": "r0-r1",
        "run-gate.commit": SHA, "run-gate.name-schema": "2", "run-gate.started": "now",
        "run-gate.job": worker.job_id,
    }
    answer = {
        "Id": container_id,
        "State": {"Running": False},
        "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
        "Config": {"Labels": labels},
    }
    try:
        binding = worker._verify_container_observation(
            answer, container_id=container_id, event_lane="r0-r1", mode="ephemeral",
            persistent_name=None, expected_sha=SHA,
        )
        assert binding["labels"]["run-gate.job"] == worker.job_id
        assert worker._verify_container_observation(
            {**answer, "State": {"Running": True}}, container_id=container_id,
            event_lane="r0-r1", mode="ephemeral", persistent_name=None,
            expected_sha=SHA, require_stopped=False,
        )["id"] == container_id
        for bad_answer, message in (
            ({**answer, "Id": "short"}, "exact container id"),
            ({**answer, "Mounts": "not-a-mount-list"}, "does not mount this job's checkout"),
            ({**answer, "Config": {"Labels": {}}}, "incomplete run-gate labels"),
            ({**answer, "Config": {"Labels": {**labels, "run-gate.commit": "0" * 40}}},
             "do not bind repo, project, lane, commit, and job"),
            ({**answer, "State": {"Running": True}}, "not confirmed stopped"),
        ):
            with pytest.raises(AdmissionError, match=message):
                worker._verify_container_observation(
                    bad_answer, container_id=container_id, event_lane="r0-r1", mode="ephemeral",
                    persistent_name=None, expected_sha=SHA,
                )
        with pytest.raises(AdmissionError, match="host-mode lane"):
            worker._verify_container_observation(
                answer, container_id=container_id, event_lane="r0-r1", mode="host",
                persistent_name=None, expected_sha=SHA,
            )
        for persistent_name, name, state, message in (
            (None, "/persistent", {"Running": True}, "no persistent runner name"),
            ("persistent", "/wrong", {"Running": True}, "does not match the persistent runner name"),
            ("persistent", "/persistent", {"Running": False}, "persistent runner is not running"),
        ):
            with pytest.raises(AdmissionError, match=message):
                worker._verify_container_observation(
                    {**answer, "Name": name, "State": state}, container_id=container_id,
                    event_lane="r0-r1", mode="exec", persistent_name=persistent_name,
                    expected_sha=SHA,
                )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_inspect_container_binding_handles_host_null_and_unavailable_answers(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None)
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": None}
    try:
        assert worker._inspect_container_binding(event, expected_sha=SHA) is None
        worker.docker = object()
        with pytest.raises(AdmissionError, match="inspect provider is unavailable"):
            worker._inspect_container_binding(
                {**event, "container_id": "a" * 64}, expected_sha=SHA,
            )
        worker.docker = type("Docker", (), {"inspect": lambda *_args: None})()
        assert worker._inspect_container_binding(
            {**event, "container_id": "a" * 64}, expected_sha=SHA,
        ) is None
        with pytest.raises(AdmissionError, match="invalid container id"):
            worker._inspect_container_binding({**event, "container_id": "short"}, expected_sha=SHA)
        with pytest.raises(AdmissionError, match="no lane"):
            worker._inspect_container_binding(
                {**event, "lane": None, "container_id": "a" * 64}, expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_teardown_skips_exec_runner_and_accepts_already_missing_container(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    calls = []
    worker.docker = type("Docker", (), {
        "inspect": lambda *_args: calls.append("inspect"),
        "remove_stopped": lambda *_args: calls.append("remove"),
    })()
    try:
        worker._teardown_containers([{"id": "a" * 64, "lane": "r0-r1", "mode": "exec"}], expected_sha=SHA)
        assert calls == []
        worker.docker = type("Docker", (), {
            "inspect": lambda *_args: None,
            "remove_stopped": lambda *_args: calls.append("remove"),
        })()
        worker._teardown_containers([{"id": "b" * 64, "lane": "r0-r1", "mode": "ephemeral"}], expected_sha=SHA)
        assert calls == []
        with pytest.raises(AdmissionError, match="record is incomplete"):
            worker._teardown_containers([{"mode": "ephemeral"}], expected_sha=SHA)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_archive_output_and_checksum_failures_clean_transient_files(tmp_path, monkeypatch):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    try:
        for name in ("", ".", "..", "nested/file"):
            with pytest.raises(AdmissionError, match="invalid executor output name"):
                worker._open_job_output(name)
        directory = job_dir / "output-directory"
        directory.mkdir()
        with pytest.raises(AdmissionError, match="cannot create output-directory"):
            worker._open_job_output("output-directory")

        class _RaisingRunner:
            def run_to_fd(self, *_args, **_kwargs):
                raise OSError("runner stream disconnected")

        worker.runner = _RaisingRunner()
        with pytest.raises(OSError, match="stream disconnected"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd, kind="artifacts",
            )
        assert not (job_dir / ".artifacts.tgz.part").exists()

        class _InvalidJsonRunner:
            def run_to_fd(self, _argv, *, output_fd, **_kwargs):
                os.write(output_fd, b"partial")
                return CommandResult(0, b"\xff", b"")

        worker.runner = _InvalidJsonRunner()
        with pytest.raises(AdmissionError, match="invalid artifacts collection details"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd, kind="artifacts",
            )
        assert not (job_dir / ".artifacts.tgz.part").exists()

        class _GoodJsonRunner:
            def run_to_fd(self, _argv, *, output_fd, **_kwargs):
                os.write(output_fd, b"archive")
                return CommandResult(0, b'{"files": []}', b"")

        worker.runner = _GoodJsonRunner()
        monkeypatch.setattr(executor_worker_module, "_verify_archive_fd", lambda *_args, **_kwargs: 9)
        with pytest.raises(AdmissionError, match="size changed during verification"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd, kind="artifacts",
            )
        assert not (job_dir / ".artifacts.tgz.part").exists()

        checksum = job_dir / ".assay-store.tgz.sha256.part"
        monkeypatch.setattr(
            executor_worker_module, "_fsync_dir",
            lambda _path: (_ for _ in ()).throw(OSError("directory sync failed")),
        )
        with pytest.raises(AdmissionError, match="cannot persist assay-store.tgz checksum"):
            worker._write_checksum("a" * 64, "assay-store.tgz")
        assert not checksum.exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_hashes_empty_archive_and_refuses_unavailable_saved_file(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    empty = job_dir / "empty"
    empty.touch()
    fd = os.open(empty, os.O_RDWR)
    try:
        assert HostJobWorker._hash_fd(fd) == (hashlib.sha256(b"").hexdigest(), 0)
        with pytest.raises(AdmissionError, match="cannot reopen missing.tgz"):
            worker._archive_saved("missing.tgz", kind="artifacts")
    finally:
        os.close(fd)
        for owned in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if owned >= 0:
                os.close(owned)


def test_run_lane_tolerates_transient_poll_and_state_read_errors_until_child_exit(tmp_path):
    class _Process:
        pid = 987

        def __init__(self):
            self.outcomes = [RuntimeError("poll before wait"), RuntimeError("poll after wait"), 0]

        def poll(self):
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

    class _Runner:
        def start(self, *_args, **_kwargs):
            return process

    request = _submit()
    request.update(project=".", repo="vbpub", lane="r0-r1", extra_argv=[], base=None)
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Runner(), request=request)
    process = _Process()
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    worker._follow_lane_events = lambda **_kwargs: None
    real_state = worker._state
    state_calls = []

    def state_with_transient_errors():
        state_calls.append(len(state_calls) + 1)
        if state_calls[-1] in {4, 5}:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "temporary state read failure")
        return real_state()

    worker._state = state_with_transient_errors
    waits = []
    worker.waiter = waits.append
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert waits == [1]
        assert worker._state()["lane_process_status"] == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_host_checkout_line_requires_one_utf8_record_matching_state_and_request(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["sha"] = SHA
    worker._save_state(checkout={"sha": SHA})
    expected = str(worker.repo_root / worker.checkout_rel)
    line = f"2026-11-27T00:00:00Z checkout {expected} at {SHA}\n"
    path = job_dir / "job.log"
    try:
        path.write_text(line, encoding="utf-8")
        assert worker._host_checkout_line() == (line.rstrip("\n"), SHA)
        path.write_text(line + line, encoding="utf-8")
        with pytest.raises(AdmissionError, match="missing, duplicated, or differs"):
            worker._host_checkout_line()
        path.write_bytes(b"\xff\n")
        with pytest.raises(AdmissionError, match="checkout log is unreadable"):
            worker._host_checkout_line()
        path.write_text(line, encoding="utf-8")
        worker._save_state(checkout={"sha": "0" * 40})
        with pytest.raises(AdmissionError, match="do not agree"):
            worker._host_checkout_line()
        worker._save_state(checkout={"sha": SHA})
        worker.request["sha"] = "not-a-commit"
        with pytest.raises(AdmissionError, match="do not agree"):
            worker._host_checkout_line()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_parser_handles_ignored_lines_null_exit_and_bad_open(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    path = job_dir / "lane.log"
    try:
        with pytest.raises(AdmissionError, match="lane log is unavailable"):
            worker._last_lane_summary()
        path.mkdir()
        with pytest.raises(AdmissionError, match="not a regular file"):
            worker._last_lane_summary()
        path.rmdir()
        path.write_bytes(
            b"ordinary output " + b"x" * 70000 + b"\n"
            b"ordinary incomplete tail"
            b"\nrun-gate: lane 'r0-r1' verdict PASS; exit_code null; log lane.log\r\n"
        )
        line, verdict, lane_exit = worker._last_lane_summary()
        assert line.endswith("exit_code null; log lane.log")
        assert verdict == "PASS" and lane_exit is None
        path.write_bytes(b"run-gate: lane 'r0-r1' verdict PASS\xff; exit_code 0\n")
        with pytest.raises(AdmissionError, match="summary is unreadable"):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("event,process_status,cancelled,expected", [
    ({"lane": "r0-r1", "verdict": "MAYBE", "exit_code": 0, "lane_exit_code": 0}, 0, False,
     "unknown verdict"),
    ({"lane": "r0-r1", "verdict": "PASS", "exit_code": True, "lane_exit_code": 0}, 0, False,
     "integer process status"),
    ({"lane": "r0-r1", "verdict": "PASS", "exit_code": 0}, 0, False,
     "valid lane_exit_code"),
    ({"lane": "other", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0}, 0, False,
     "different lane"),
    ({"lane": "r0-r1", "verdict": "PASS", "exit_code": 8, "lane_exit_code": 0}, 8, False,
     "outside its closed verdict table"),
])
def test_verdict_binding_rejects_malformed_or_out_of_table_event_facts(
    tmp_path, event, process_status, cancelled, expected,
):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", sha=SHA, lane="r0-r1")
    worker._save_state(
        lane_mode="host", runner_name=None, checkout={"sha": SHA},
        collection={"collected_at": "2026-11-27T00:00:00Z"},
    )
    path = str(worker.repo_root / worker.checkout_rel)
    (job_dir / "job.log").write_text(f"now checkout {path} at {SHA}\n", encoding="utf-8")
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n", encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        **event,
    }
    try:
        terminal = worker._bind_verdict([event], process_status, [], cancelled=cancelled)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert any(expected in reason for reason in result["binding"]["reasons"])
        assert terminal["verdict"] == ("CANCELLED" if cancelled else "ERROR")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_verdict_binding_requires_started_event_for_ephemeral_lane(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", sha=SHA, lane="r0-r1")
    worker._save_state(
        lane_mode="ephemeral", runner_name=None, checkout={"sha": SHA},
        collection={"collected_at": "2026-11-27T00:00:00Z"},
    )
    path = str(worker.repo_root / worker.checkout_rel)
    (job_dir / "job.log").write_text(f"now checkout {path} at {SHA}\n", encoding="utf-8")
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0; log lane.log\n", encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    try:
        terminal = worker._bind_verdict([event], 0, [])
        assert terminal["verdict"] == "ERROR"
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert any("no lane-started event" in reason for reason in result["binding"]["reasons"])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_output_open_rejects_nonregular_leaf_and_saved_archive_size_change(tmp_path, monkeypatch):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    fifo = job_dir / "fifo-output"
    os.mkfifo(fifo)
    real_open = executor_worker_module.os.open

    def open_fifo_nonblocking(path, flags, *args, **kwargs):
        if Path(path) == fifo:
            return real_open(path, os.O_RDONLY | os.O_NONBLOCK, *args, **kwargs)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "open", open_fifo_nonblocking)
    try:
        with pytest.raises(AdmissionError, match="fifo-output is not a regular file"):
            worker._open_job_output("fifo-output")
    finally:
        monkeypatch.setattr(executor_worker_module.os, "open", real_open)
    archive = job_dir / "artifacts.tgz"
    archive.write_bytes(b"archive bytes")
    monkeypatch.setattr(executor_worker_module, "_verify_archive_fd", lambda *_args, **_kwargs: 1)
    try:
        with pytest.raises(AdmissionError, match="changed during verification"):
            worker._archive_saved("artifacts.tgz", kind="artifacts")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_event_reader_requires_host_owned_event_path_and_container_events_bind_by_observation(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        with pytest.raises(AdmissionError, match="event file was not established"):
            worker._read_events()
        worker.request.update(project=".", lane="r0-r1")
        worker._save_state(lane_mode="host", runner_name=None, lane_event_observations=[{
            "index": 0, "event": {"event": "lane-started", "lane": "r0-r1", "container_id": None},
            "binding": {"id": None, "lane": "r0-r1", "mode": "host", "status": "no-container"},
        }])
        result = worker._bind_container_events([{
            "event": "lane-started", "lane": "r0-r1", "container_id": None,
        }], expected_sha=SHA)
        assert result == [{
            "id": None, "lane": "r0-r1", "mode": "host", "name": None, "status": "no-container",
        }]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_simple_result_and_terminal_read_refuse_missing_identity_or_corrupt_json(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    try:
        worker.request["lane"] = None
        with pytest.raises(AdmissionError, match="without the request lane"):
            worker._simple_result("ERROR", int(ExitCode.REFUSAL), "invalid lane")
        (job_dir / "result-pending.json").unlink()
        (job_dir / "terminal-pending.json").write_bytes(b"\xff")
        with pytest.raises(AdmissionError, match="pending terminal result is unreadable"):
            worker._read_pending_terminal()
        worker.terminal_completed = True
        with pytest.raises(AdmissionError, match="no result artifact"):
            worker._publish_terminal({}, final_state="failed", reason="no artifact")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_remove_checkout_noop_does_not_call_helper(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.checkout_rel = ""
    worker._helper = lambda *_args, **_kwargs: pytest.fail("empty checkout path must be a no-op")
    try:
        worker._remove_checkout()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure,expected_code", [
    ("unknown-user", int(ExitCode.REFUSAL)),
    ("root-user", int(ExitCode.REFUSAL)),
    ("runner-factory", int(ExitCode.RUNNER_FAILURE)),
    ("prerequisite", int(ExitCode.PREREQUISITE_MISSING)),
])
def test_worker_run_routes_setup_failures_to_pre_lane_terminal_path(tmp_path, failure, expected_code):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: None
    worker._create_checkout = lambda: None
    worker.request["kind"] = "lane"
    worker._finish_unstarted = lambda code, _reason: int(code)
    worker._check_run_gate = lambda: None
    if failure == "unknown-user":
        worker.user_resolver = lambda _name: (_ for _ in ()).throw(KeyError("missing account"))
    else:
        worker.user_resolver = lambda name: RunnerIdentity(
            name, 0 if failure == "root-user" else 1001, 1001, (1001,), "/runner",
        )
    if failure == "runner-factory":
        worker.runner_factory = lambda _identity: (_ for _ in ()).throw(RuntimeError("factory failed"))
    else:
        worker.runner_factory = lambda _identity: object()
    if failure == "prerequisite":
        worker._prerequisites = lambda: (_ for _ in ()).throw(
            AdmissionError(ExitCode.PREREQUISITE_MISSING, "Run-Gate unavailable"),
        )
    assert worker.run() == expected_code


@pytest.mark.parametrize("failure,exit_code", [
    ("live-admission", int(ExitCode.CANCELLED)),
    ("recorded-exit", int(ExitCode.RUNNER_FAILURE)),
    ("live-exception", int(ExitCode.REFUSAL)),
])
def test_worker_run_keeps_charge_after_lane_start_or_recorded_exit(tmp_path, failure, exit_code):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: None
    worker._create_checkout = lambda: None
    worker.request.update(kind="lane", sha=SHA)
    worker._check_run_gate = lambda: None
    worker.runner_factory = lambda _identity: object()
    worker._prerequisites = lambda: ("run-gate", "host", {"runner_name": None})
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    worker._follow_lane_events = lambda **_kwargs: None

    class _Process:
        pid = 771

        def __init__(self):
            self.status = None

        def poll(self):
            return self.status

    process = _Process()
    waits = []

    def waiter(_duration):
        waits.append(1)
        process.status = 143

    worker.waiter = waiter
    stop_attempts = []
    worker._request_worker_stop = lambda _process: stop_attempts.append(1)

    def finalize_pending(status):
        worker._save_state(
            state="stopping", lane_process_status=status, lane_may_be_live=False,
            exit_code=status, retry_required=True, reason="finalization remains pending",
        )
        return int(ExitCode.QUEUED_WITHDRAWN)

    worker._finalize_lane = finalize_pending
    if failure == "live-admission":
        def start_then_fail(*_args):
            worker.runner_process = process
            worker._save_state(lane_may_be_live=True, cancel_requested=True)
            raise AdmissionError(exit_code, "cancel observed during lane start")
    elif failure == "recorded-exit":
        def start_then_fail(*_args):
            worker._save_state(lane_process_status=0, lane_may_be_live=False)
            raise AdmissionError(exit_code, "finalizer transport failed")
    else:
        def start_then_fail(*_args):
            worker.runner_process = process
            worker._save_state(lane_may_be_live=True)
            raise RuntimeError("worker crashed after start")
    worker._run_lane = start_then_fail
    assert worker.run() == int(ExitCode.QUEUED_WITHDRAWN)
    state = worker._state()
    assert state["state"] == "stopping" and state["retry_required"] is True
    if failure == "recorded-exit":
        assert waits == []
        assert state["lane_process_status"] == 0
    else:
        assert waits == [1]
        assert state["lane_process_status"] == 143
        assert stop_attempts == [1]


def test_finish_unstarted_returns_when_durable_state_cannot_be_read(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._state = lambda: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "state unavailable"),
    )
    try:
        assert worker._finish_unstarted(79, "state unavailable") == 79
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_post_run_gate_validation_skips_project_stat_after_fd_was_closed(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    worker._save_state(lane_mode="host")
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        worker._validate_run_gate_after_run()
        assert worker.lane_error is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_inspect_container_binding_wraps_generic_and_invalid_docker_answers(tmp_path):
    container_id = "a" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None)

    class _ErrorDocker:
        def inspect(self, _target):
            raise RuntimeError("inspect transport broke")

    class _InvalidDocker:
        def inspect(self, _target):
            return ["not", "an", "object"]

    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    try:
        worker.docker = _ErrorDocker()
        with pytest.raises(AdmissionError, match="inspect .* failed: inspect transport broke"):
            worker._inspect_container_binding(event, expected_sha=SHA)
        worker.docker = _InvalidDocker()
        with pytest.raises(AdmissionError, match="returned an invalid object"):
            worker._inspect_container_binding(event, expected_sha=SHA)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_exec_binding_wraps_persistent_runner_inspect_errors(tmp_path):
    container_id = "b" * 64
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='runner'\n"
        "[environments.runner]\nmode='exec'\ncontainer_name='persistent-runner'\n",
        encoding="utf-8",
    )
    worker._save_state(lane_mode="exec", runner_name="persistent-runner")
    source = str(worker.repo_root / worker.checkout_rel)
    answer = {
        "Id": container_id, "Name": "/persistent-runner", "State": {"Running": True},
        "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
    }

    class _Docker:
        def inspect(self, target):
            if target == container_id:
                return answer
            raise RuntimeError("runner inspect failed")

    worker.docker = _Docker()
    try:
        with pytest.raises(AdmissionError, match="inspect runner .* failed: runner inspect failed"):
            worker._inspect_container_binding(
                {"event": "lane-started", "lane": "r0-r1", "container_id": container_id},
                expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_publish_terminal_uses_existing_result_without_pending_artifact(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.terminal_completed = True
    (job_dir / "result.json").write_text("{}", encoding="utf-8")
    terminal = {
        "verdict": "ERROR", "exit_code": int(ExitCode.REFUSAL),
        "result_sha256": "a" * 64, "result_size": 2, "lane": "r0-r1",
        "api": "fleet-host-agent/1", "collected_at": "2026-11-27T00:00:00Z",
    }
    try:
        worker._publish_terminal(terminal, final_state="failed", reason="refused")
        state = worker._state()
        assert state["state"] == "failed" and state["verdict"] == "ERROR"
        assert state["retry_required"] is False
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_event_follower_advances_over_verdict_events_without_inspection(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._read_events = lambda **_kwargs: [{"event": "lane-verdict", "lane": "r0-r1"}]
    try:
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 1
        assert worker.event_observations == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_saved_collection_reuses_archive_when_store_was_absent(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    collection = {
        "store_rel": None, "artifacts_sha256": "a" * 64, "artifacts_size": 12,
        "store": {"status": "absent"},
    }
    worker._save_state(collection=collection)
    worker._archive_saved = lambda _name, **_kwargs: ("a" * 64, 12)
    try:
        assert worker._saved_collection(None) == collection
        worker._save_state(collection={**collection, "store_rel": "store"})
        assert worker._saved_collection(None) is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_wait_for_lane_containers_handles_empty_events_null_inspect_and_bad_state(tmp_path):
    container_id = "d" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker.docker = object()
    try:
        assert worker._wait_for_lane_containers() == []
        assert worker._state()["live_containers"] == []

        worker._save_state(lane_mode="ephemeral", runner_name=None)
        event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
        worker._read_events = lambda **_kwargs: [event]
        worker.docker = type("MissingDocker", (), {"inspect": lambda *_args: None})()
        assert worker._wait_for_lane_containers() == [event]

        worker.docker = type("BadStateDocker", (), {
            "inspect": lambda *_args: {"Id": container_id, "State": {"Running": "false"}},
        })()
        with pytest.raises(AdmissionError, match="state .* is unreadable"):
            worker._wait_for_lane_containers()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("lane,environment,message", [
    ({"environment": "x"}, {"mode": "mystery"}, "no resolved execution mode"),
    ({}, {"mode": "exec"}, "no environment name"),
])
def test_container_mode_refuses_unresolved_fallback_facts(tmp_path, monkeypatch, lane, environment, message):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="top")
    worker._save_state(lane_mode=None, runner_name=None)
    monkeypatch.setattr(
        executor_worker_module, "_lane_environment", lambda *_args: (lane, environment),
    )
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._container_mode("different-lane")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bind_container_events_preserves_each_observation_status(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None, lane_event_observations=[
        {"index": 0, "binding": {"status": "no-container"}},
        {"index": 1, "binding": {"status": "no-container"}},
        {"index": 2, "binding": {"id": "c" * 64, "mode": "ephemeral"}},
        {"index": 3, "error": "docker transport refused"},
    ])
    events = [
        {"event": "lane-started", "lane": "r0-r1", "container_id": None},
        {"event": "lane-started", "lane": "r0-r1", "container_id": "a" * 64},
        {"event": "lane-started", "lane": "r0-r1", "container_id": "c" * 64},
        {"event": "lane-started", "lane": "r0-r1", "container_id": "d" * 64},
        {"event": "lane-started", "lane": "r0-r1", "container_id": "e" * 64},
    ]
    try:
        bindings = worker._bind_container_events(events, expected_sha=SHA)
        assert [item["status"] for item in bindings] == [
            "no-container", "missing-object", "verified", "inspection-error", "inspection-error",
        ]
        assert "not durably observed" in bindings[-1]["reason"]
        assert worker.lane_error is not None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_retry_state_save_retries_after_transient_state_read_error(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    real_save = worker._save_state
    real_state = worker._state
    attempts = []
    state_attempts = []

    def fail_save_once(**updates):
        attempts.append(dict(updates))
        if len(attempts) == 1:
            raise OSError("state write unavailable")
        return real_save(**updates)

    def fail_state_once():
        state_attempts.append(1)
        if len(state_attempts) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "state read unavailable")
        return real_state()

    worker._save_state = fail_save_once
    worker._state = fail_state_once
    worker.runner_process = type("Process", (), {"pid": 321, "poll": lambda _self: None})()
    worker.waiter = lambda _seconds: None
    try:
        result = worker._retry_state_save(saved=True)
        assert result["saved"] is True
        assert len(attempts) == 2 and len(state_attempts) == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_scope_process_reader_and_host_fact_parsers_cover_injected_sources(monkeypatch):
    import builtins

    real_open = builtins.open
    documents = {
        "/proc/self/cgroup": "2:cpu:/unified\n0::/system.slice/job.scope\n",
        "/sys/fs/cgroup/system.slice/job.scope/cgroup.procs": "123\n456\n",
        "/proc/meminfo": "MemTotal: 1048576 kB\nMemAvailable: 524288 kB\n",
    }

    def fake_open(path, *args, **kwargs):
        if str(path) in documents:
            return io.StringIO(documents[str(path)])
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)
    assert executor_worker_module._scope_processes("job.scope") == (123, 456)
    assert executor_worker_module._read_meminfo().startswith("MemTotal:")
    assert executor_worker_module._parse_meminfo("junk\nMemTotal: 1024 kB\nMemAvailable: 512 kB\n") == (1, 0)
    for text, row in (
        ("some avg10=-1 total=0\n", "some"),
        ("some avg10=nan total=0\n", "some"),
        ("full avg60=1 total=0\n", "full"),
    ):
        with pytest.raises(ValueError, match="avg10 is unavailable"):
            executor_worker_module._pressure_value(text, row)
    for meminfo in (
        "MemAvailable: 1 kB\n", "MemTotal: 0 kB\nMemAvailable: 1 kB\n",
        "MemTotal: 1 kB\nMemAvailable: -1 kB\n",
    ):
        with pytest.raises(ValueError, match="MemTotal/MemAvailable"):
            executor_worker_module._parse_meminfo(meminfo)

    documents["/proc/self/cgroup"] = "2:cpu:/other\n"
    with pytest.raises(OSError, match="does not match scope"):
        executor_worker_module._scope_processes("job.scope")
    documents["/proc/self/cgroup"] = "0::/system.slice/../job.scope\n"
    with pytest.raises(OSError, match="does not match scope"):
        executor_worker_module._scope_processes("job.scope")
    documents["/proc/self/cgroup"] = "0::/system.slice/job.scope\n"
    documents["/sys/fs/cgroup/system.slice/job.scope/cgroup.procs"] = "0\n"
    with pytest.raises(OSError, match="invalid pid"):
        executor_worker_module._scope_processes("job.scope")


def test_extract_seed_rejects_unreadable_and_empty_archives_with_closed_descriptors(tmp_path):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        content = b"not a tar archive"
        input_fd = _pipe_with(content)
        try:
            with pytest.raises(ValueError, match="unreadable-archive"):
                _extract_seed(root_fd, input_fd, "store", hashlib.sha256(content).hexdigest(), len(content), 128)
        finally:
            os.close(input_fd)

        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz"):
            pass
        empty_archive = stream.getvalue()
        input_fd = _pipe_with(empty_archive)
        try:
            _extract_seed(
                root_fd, input_fd, "empty-store", hashlib.sha256(empty_archive).hexdigest(),
                len(empty_archive), 128,
            )
        finally:
            os.close(input_fd)
        assert (root / "empty-store").is_dir()
        assert not list(root.glob(".fleetd-seed-input-*"))

        for target, expected_sha, expected_size, max_bytes, fragment in (
            ("store", "a" * 64, 0, 128, "invalid-descriptor"),
            ("store", "a" * 64, 1, 0, "invalid-descriptor"),
        ):
            input_fd = _pipe_with(b"x")
            try:
                with pytest.raises(ValueError, match=fragment):
                    _extract_seed(root_fd, input_fd, target, expected_sha, expected_size, max_bytes)
            finally:
                os.close(input_fd)
    finally:
        os.close(root_fd)


@pytest.mark.parametrize("failure", ["policy", "nonregular-lock", "lock", "handshake"])
def test_worker_main_refuses_each_pre_handshake_failure_without_running_worker(
    tmp_path, monkeypatch, capsys, failure,
):
    policy, _checkout = _policy(tmp_path)
    if failure == "policy":
        monkeypatch.setattr(
            executor_worker_module, "load_agent_policy",
            lambda _path: (_ for _ in ()).throw(ValueError("bad policy")),
        )
    else:
        monkeypatch.setattr(executor_worker_module, "load_agent_policy", lambda _path: policy)
    if failure == "nonregular-lock":
        lock_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    else:
        lock_path = tmp_path / "worker-lock"
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    read_fd, write_fd = os.pipe()
    if failure == "lock":
        monkeypatch.setattr(
            executor_worker_module.fcntl, "flock",
            lambda *_args: (_ for _ in ()).throw(BlockingIOError("lock held")),
        )
    if failure == "handshake":
        real_write = executor_worker_module.os.write
        monkeypatch.setattr(
            executor_worker_module.os, "write",
            lambda fd, data: 0 if fd == write_fd else real_write(fd, data),
        )
    try:
        status = worker_main([
            "worker", "--state-dir", str(tmp_path / "state"), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        assert status == int(ExitCode.RUNNER_FAILURE)
        assert "fleetd-executor-worker:" in capsys.readouterr().err
    finally:
        os.close(lock_fd)
        os.close(write_fd)
        assert os.read(read_fd, 64) == b""
        os.close(read_fd)


def test_helper_main_catches_invalid_event_path_and_closes_working_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    status = worker_main(["prepare-event", "--relative", "no-parent-separator"])
    assert status == int(ExitCode.RUNNER_FAILURE)
    assert "fleetd-executor-worker:" in capsys.readouterr().err


def test_seed_upload_scanner_skips_candidate_with_wrong_uploaded_object_metadata(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    upload_dir = worker.state_dir / "uploads" / worker.group
    (upload_dir / "assay-seed-2.tgz").mkdir(parents=True)
    calls = []

    def wrong_objects(name):
        calls.append(name)
        if name == "assay-seed-2.tgz":
            return [("b" * 64, 11)]
        return []

    worker._uploaded_objects = wrong_objects
    try:
        assert worker._find_seed_upload("a" * 64, 10) is None
        assert calls == ["assay-seed-2.tgz"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_wait_for_lane_containers_inspects_and_accepts_stopped_full_id(tmp_path):
    container_id = "c" * 64

    class _Docker:
        def __init__(self):
            self.calls = []

        def inspect(self, target):
            self.calls.append(target)
            return {"Id": container_id, "State": {"Running": False}}

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    worker._read_events = lambda **_kwargs: [event]
    docker = _Docker()
    worker.docker = docker
    try:
        assert worker._wait_for_lane_containers() == [event]
        assert docker.calls == [container_id]
        assert worker._state()["live_containers"] == []
        assert worker._state()["retry_required"] is False
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_job_state_lock_closes_without_unlocking_when_acquire_fails(tmp_path, monkeypatch):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    observed_fd = []

    def fail_lock(fd, operation):
        observed_fd.append(fd)
        raise OSError("lock unavailable")

    monkeypatch.setattr(executor_module.fcntl, "flock", fail_lock)
    with pytest.raises(AdmissionError, match="cannot lock executor state"):
        with _job_state_lock(job_dir):
            pytest.fail("lock acquisition unexpectedly succeeded")
    assert len(observed_fd) == 1
    with pytest.raises(OSError):
        os.fstat(observed_fd[0])


def test_event_follower_retries_an_inspect_failure_without_advancing_cursor(tmp_path):
    container_id = "a" * 64
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(lane="r0-r1", sha=SHA)
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    worker._read_events = lambda **_kwargs: [event]
    attempts = []

    def inspect(_event, **_kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "temporary Docker inspection error")
        return {"id": container_id, "mode": "ephemeral", "lane": "r0-r1"}

    worker._inspect_container_binding = inspect
    try:
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 0
        assert worker.event_observations == []
        assert worker.lane_error is None
        worker._follow_lane_events(final=False)
        assert worker.event_cursor == 1
        assert worker.event_observations[0]["binding"]["id"] == container_id
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_archive_and_checksum_cleanup_ignore_parts_removed_by_failed_writers(tmp_path, monkeypatch):
    class _Runner:
        def run_to_fd(self, _argv, **_kwargs):
            (job_dir / ".artifacts.tgz.part").unlink()
            return CommandResult(1, b"", b"collection failed")

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, _Runner())
    worker._environment = lambda: {"PATH": "/usr/bin"}
    try:
        with pytest.raises(AdmissionError, match="could not collect artifacts archive"):
            worker._write_archive_from_runner(
                "archive-artifacts", "artifacts.tgz", (), root_fd=worker.project_fd, kind="artifacts",
            )

        temporary = job_dir / ".assay-store.tgz.sha256.part"
        real_replace = executor_worker_module.os.replace

        def remove_then_fail(source, destination):
            if Path(source) == temporary:
                temporary.unlink()
                raise OSError("checksum rename failed")
            return real_replace(source, destination)

        monkeypatch.setattr(executor_worker_module.os, "replace", remove_then_fail)
        with pytest.raises(AdmissionError, match="cannot persist assay-store.tgz checksum"):
            worker._write_checksum("a" * 64, "assay-store.tgz")
        assert not temporary.exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("store_rel,store,checksum,expected", [
    (None, {"status": "collected"}, b"unused", False),
    ([".assay"], {"status": "collected", "sha256": "b" * 64, "size": 7}, b"wrong", False),
    ([".assay"], {"status": "collected", "sha256": "c" * 64, "size": 7}, b"b" * 64 + b"  assay-store.tgz\n", False),
    ([".assay"], {"status": "collected", "sha256": "b" * 64, "size": 8}, b"b" * 64 + b"  assay-store.tgz\n", False),
    ([".assay"], {"status": "failed"}, b"unused", True),
])
def test_saved_collection_revalidates_store_archive_and_checksum(
    tmp_path, monkeypatch, store_rel, store, checksum, expected,
):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    collection = {
        "store_rel": store_rel,
        "artifacts_sha256": "a" * 64,
        "artifacts_size": 3,
        "store": store,
    }
    worker._state = lambda: {"collection": collection}
    calls = []

    def archive(name, *, kind, store_path=None):
        calls.append((name, kind, store_path))
        return ("a" * 64, 3) if kind == "artifacts" else ("b" * 64, 7)

    worker._archive_saved = archive
    monkeypatch.setattr(executor_worker_module, "_read_regular", lambda *_args, **_kwargs: checksum)
    try:
        result = worker._saved_collection(store_rel)
        assert (result is not None) is expected
        if store_rel is None:
            assert calls == [("artifacts.tgz", "artifacts", None)]
        elif store.get("status") == "collected":
            assert calls[-1] == ("assay-store.tgz", "store", store_rel)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_collect_records_noncollected_store_log_and_absent_part(tmp_path):
    request = _submit()
    request.update(project=".", stores={"collect": [".assay"], "seed": None})
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, request=request)
    calls = []

    def archive(_command, destination, _arguments, *, kind, **_kwargs):
        calls.append((destination, kind))
        if kind == "artifacts":
            path = job_dir / ".artifacts.tgz.part"
            path.write_bytes(b"artifact")
            return "a" * 64, 8, {"files": 1}
        return "", 0, {"status": "failed", "reason": "store unavailable", "log": "store log"}

    worker._write_archive_from_runner = archive
    messages = []
    worker._log = messages.append
    try:
        collection = worker._collect()
        assert collection["store"] == {
            "status": "failed", "reason": "store unavailable", "stores": None,
        }
        assert "store log" in messages
        assert not (job_dir / ".assay-store.tgz.part").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_collect_store_error_cleans_missing_partial_and_preserves_artifact(tmp_path):
    request = _submit()
    request.update(project=".", stores={"collect": [".assay"], "seed": None})
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path, request=request)

    def archive(_command, destination, _arguments, *, kind, **_kwargs):
        if kind == "artifacts":
            (job_dir / ".artifacts.tgz.part").write_bytes(b"artifact")
            return "a" * 64, 8, {"files": 1}
        raise AdmissionError(ExitCode.STORE_COLLECTION_FAILED, "store transfer failed")

    worker._write_archive_from_runner = archive
    try:
        with pytest.raises(AdmissionError, match="store transfer failed"):
            worker._collect()
        assert (job_dir / "artifacts.tgz").exists()
        assert not (job_dir / ".assay-store.tgz.part").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_collect_reads_repository_relative_store_from_checkout_root(tmp_path):
    request = _submit()
    request.update(
        project="fleetd", stores={"collect": ["fleetd/.assay"], "seed": None},
    )
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path, request=request)
    project = checkout / "fleetd"
    project.mkdir()
    worker.project_fd = os.open(project, os.O_RDONLY | os.O_DIRECTORY)
    observations = []

    def archive(_command, destination, arguments, *, root_fd, kind, **_kwargs):
        observations.append((destination, tuple(arguments), root_fd, kind))
        if kind == "artifacts":
            (job_dir / ".artifacts.tgz.part").write_bytes(b"artifacts")
            return "a" * 64, 9, {"files": []}
        return "", 0, {"status": "absent", "reason": "no carry"}

    worker._write_archive_from_runner = archive
    try:
        collection = worker._collect()
        assert observations[0][2] == worker.project_fd
        assert observations[1][2] == worker.checkout_fd
        assert observations[1][1] == ("--relative", "fleetd/.assay")
        assert collection["store"]["status"] == "absent"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_lane_waits_through_a_second_nonexiting_poll(tmp_path):
    request = _submit()
    request.update(project=".", lane="r0-r1", extra_argv=[], base=None)

    class _Process:
        pid = 991

        def __init__(self):
            self.values = [None, None, None, 0]

        def poll(self):
            return self.values.pop(0)

    process = _Process()

    class _Runner:
        def start(self, *_args, **_kwargs):
            return process

    waits = []
    worker, _runner, _job_dir, _checkout = _ready_worker(
        tmp_path, _Runner(), request=request, waiter=waits.append,
    )
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    worker._follow_lane_events = lambda **_kwargs: None
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert waits == [1, 1]
        assert worker._state()["lane_process_status"] == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("state_sequence,expected_waits", [
    ([{"Running": False}], 0),
    ([{"Running": True}, {"Running": False}], 1),
])
def test_lane_container_wait_handles_host_events_missing_ids_and_running_transitions(
    tmp_path, state_sequence, expected_waits,
):
    container_id = "d" * 64

    class _Docker:
        def __init__(self):
            self.answers = iter(state_sequence)
            self.calls = []

        def inspect(self, target):
            self.calls.append(target)
            state = next(self.answers)
            return {"Id": container_id, "State": state}

    request = _submit()
    request.update(project=".", lane="r0-r1")
    waits = []
    worker, _runner, _job_dir, _checkout = _ready_worker(
        tmp_path, request=request, waiter=waits.append,
    )
    worker._save_state(lane_mode="ephemeral", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}
    worker._read_events = lambda **_kwargs: [event]
    docker = _Docker()
    worker.docker = docker
    try:
        assert worker._wait_for_lane_containers() == [event]
        assert docker.calls == [container_id] * (expected_waits + 1)
        assert waits == [1] * expected_waits
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_container_wait_accepts_host_lane_without_container_id(tmp_path):
    request = _submit()
    request.update(project=".", lane="r0-r1")

    class _Docker:
        def inspect(self, _target):
            pytest.fail("host lane without a container must not be inspected")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, request=request, docker=_Docker())
    worker._save_state(lane_mode="host", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": None}
    worker._read_events = lambda **_kwargs: [event]
    try:
        assert worker._wait_for_lane_containers() == [event]
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure, expected", [
    ("inspect", "Docker inspect"),
    ("remove", "Docker remove"),
])
def test_job_container_teardown_keeps_errors_retryable(tmp_path, failure, expected):
    container_id = "e" * 64

    class _Docker:
        def __init__(self):
            self.queries = 0

        def job_containers(self, _job_id):
            self.queries += 1
            return [container_id] if self.queries == 1 else []

        def inspect(self, _target):
            if failure == "inspect":
                raise RuntimeError("inspect transport failed")
            return {
                "Id": container_id,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": False},
            }

        def remove_stopped(self, _container_id):
            raise RuntimeError("remove transport failed")

    docker = _Docker()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, docker=docker)
    with pytest.raises(AdmissionError, match=expected):
        worker._ensure_job_containers_stopped(remove=True)
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


@pytest.mark.parametrize("summary,fragment", [
    (b"run-gate: lane 'r0-r1' verdict PASS" + b"x" * 65540 + b"\n", "too large"),
    (b"run-gate: lane 'r0-r1' verdict PASS", "incomplete"),
    (b"run-gate: lane 'r0-r1' verdict UNKNOWN; exit_code 0\n", "unknown verdict"),
    (b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0; exit_code 0\n", "repeats exit_code"),
    (b"run-gate: lane 'r0-r1' verdict PASS; exit_code nope\n", "invalid exit_code"),
])
def test_lane_summary_refuses_oversized_incomplete_and_invalid_exact_lines(tmp_path, summary, fragment):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    path = job_dir / "lane.log"
    path.write_bytes(summary)
    try:
        with pytest.raises(AdmissionError, match=fragment):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_refuses_non_string_request_lane(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = None
    with pytest.raises(AdmissionError, match="request lane is invalid"):
        worker._last_lane_summary()
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_lane_summary_accepts_a_verdict_without_lane_exit_code(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; duration 2s\n", encoding="utf-8",
    )
    try:
        _line, verdict, lane_exit = worker._last_lane_summary()
        assert verdict == "PASS"
        assert lane_exit is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_bind_container_events_skips_lane_verdict_event_records(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None)
    try:
        assert worker._bind_container_events(
            [{"event": "lane-verdict", "lane": "r0-r1"}], expected_sha=SHA,
        ) == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("updates", [
    {"container_id": 7},
    {"image_id": 7},
    {"adopted": 1},
    {"reason": 7},
])
def test_event_reader_rejects_invalid_lane_started_fields(tmp_path, updates):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.runner_identity = RunnerIdentity("runner", os.getuid(), os.getgid(), (os.getgid(),))
    event_dir = worker.repo_root.parent / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / f"{worker.job_id}.jsonl"
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-started",
        "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": False,
    }
    event.update(updates)
    event_path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    event_path.chmod(0o600)
    worker.event_rel = f".fleetd-events/vbpub/{worker.job_id}.jsonl"
    try:
        with pytest.raises(AdmissionError, match="invalid lane-started fields"):
            worker._read_events()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_checksum_writer_refuses_a_zero_progress_write_and_removes_partial(tmp_path, monkeypatch):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    monkeypatch.setattr(executor_worker_module.os, "write", lambda *_args: 0)
    try:
        with pytest.raises(AdmissionError, match="checksum write made no progress"):
            worker._write_checksum("a" * 64, "assay-store.tgz")
        assert not (job_dir / ".assay-store.tgz.sha256.part").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_seed_extract_handles_nested_directories_missing_stream_and_cleanup_races(tmp_path, monkeypatch):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            directory = tarfile.TarInfo("group/store/nested/")
            directory.type = tarfile.DIRTYPE
            archive.addfile(directory)
            content = b"nested seed"
            member = tarfile.TarInfo("group/store/nested/value")
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
        body = stream.getvalue()
        input_fd = _pipe_with(body)
        try:
            _extract_seed(root_fd, input_fd, "group/store", hashlib.sha256(body).hexdigest(), len(body), 128)
        finally:
            os.close(input_fd)
        assert (root / "group" / "store" / "nested" / "value").read_bytes() == content

        missing_source = b"x"
        current_target = ["missing"]

        class _Archive:
            def __init__(self):
                self.member = tarfile.TarInfo(f"{current_target[0]}/value")
                self.member.size = 1
                self.done = False

            def next(self):
                if self.done:
                    return None
                self.done = True
                return self.member

            def extractfile(self, _member):
                return None

            def close(self):
                return None

        monkeypatch.setattr(executor_worker_module.tarfile, "open", lambda **_kwargs: _Archive())
        input_fd = _pipe_with(missing_source)
        try:
            with pytest.raises(ValueError, match="unreadable-archive"):
                _extract_seed(
                    root_fd, input_fd, "missing", hashlib.sha256(missing_source).hexdigest(),
                    len(missing_source), 128,
                )
        finally:
            os.close(input_fd)

        current_target[0] = "short"

        class _ShortArchive(_Archive):
            def extractfile(self, _member):
                return io.BytesIO(b"")

        monkeypatch.setattr(executor_worker_module.tarfile, "open", lambda **_kwargs: _ShortArchive())
        input_fd = _pipe_with(missing_source)
        try:
            with pytest.raises(ValueError, match="unreadable-archive"):
                _extract_seed(
                    root_fd, input_fd, "short", hashlib.sha256(missing_source).hexdigest(),
                    len(missing_source), 128,
                )
        finally:
            os.close(input_fd)

        current_target[0] = "missing-again"
        def missing_cleanup(_name, *, dir_fd=None):
            raise FileNotFoundError("temporary already removed")

        monkeypatch.setattr(executor_worker_module.os, "unlink", missing_cleanup)
        input_fd = _pipe_with(missing_source)
        try:
            with pytest.raises(ValueError, match="unreadable-archive"):
                _extract_seed(
                    root_fd, input_fd, "missing-again", hashlib.sha256(missing_source).hexdigest(),
                    len(missing_source), 128,
                )
        finally:
            os.close(input_fd)
    finally:
        os.close(root_fd)


def test_seed_extract_rejects_input_overrun_and_zero_member_write(tmp_path, monkeypatch):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        content = b"oversized"
        input_fd = _pipe_with(content)
        try:
            with pytest.raises(ValueError, match="size"):
                _extract_seed(
                    root_fd, input_fd, "store", hashlib.sha256(content).hexdigest(), 1, 128,
                )
        finally:
            os.close(input_fd)

        body = _seed_archive("store/value", b"content")
        real_write = executor_worker_module.os.write
        calls = []
        input_fd = _pipe_with(body)

        def zero_member_write(fd, data):
            calls.append(fd)
            if len(calls) == 2:
                return 0
            return real_write(fd, data)

        monkeypatch.setattr(executor_worker_module.os, "write", zero_member_write)
        try:
            with pytest.raises(ValueError, match="unpack-failed"):
                _extract_seed(
                    root_fd, input_fd, "store", hashlib.sha256(body).hexdigest(), len(body), 128,
                )
        finally:
            os.close(input_fd)
    finally:
        os.close(root_fd)


def test_seed_extract_rejects_zero_progress_while_staging_archive(tmp_path, monkeypatch):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    body = _seed_archive("store/value", b"content")
    input_fd = _pipe_with(body)

    def zero_staging_write(_fd, _data):
        return 0

    monkeypatch.setattr(executor_worker_module.os, "write", zero_staging_write)
    try:
        with pytest.raises(ValueError, match="unpack-failed"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(body).hexdigest(), len(body), 128,
            )
        assert list(root.iterdir()) == []
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_seed_extract_handles_temp_open_failure_without_cleanup(tmp_path, monkeypatch):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    content = b"x"
    input_fd = _pipe_with(content)
    real_open = executor_worker_module.os.open
    attempted = []

    def fail_temp_open(path, flags, *args, **kwargs):
        attempted.append(str(path))
        if str(path).startswith(".fleetd-seed-input-"):
            raise OSError("seed staging unavailable")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(executor_worker_module.os, "open", fail_temp_open)
    try:
        with pytest.raises(ValueError, match="unpack-failed"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(content).hexdigest(), len(content), 128,
            )
        assert len(attempted) == 1
        assert attempted[0].startswith(".fleetd-seed-input-")
        assert list(root.iterdir()) == []
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_checkout_seed_directory_and_file_modes_match_runner_access_policy(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        nested_fd = executor_worker_module._mkdir_beneath(root_fd, "checkout/.assay")
        os.close(nested_fd)
        assert os.stat(root / "checkout").st_mode & 0o777 == 0o755
        assert os.stat(root / "checkout" / ".assay").st_mode & 0o777 == 0o755

        body = _seed_archive("store/value", b"seed")
        input_fd = _pipe_with(body)
        prior_umask = os.umask(0o077)
        try:
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(body).hexdigest(), len(body), 128,
            )
        finally:
            os.umask(prior_umask)
            os.close(input_fd)
        assert os.stat(root / "store" / "value").st_mode & 0o777 == 0o644
    finally:
        os.close(root_fd)


def test_uploaded_file_cleanup_ignores_a_leaf_removed_during_failure(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "nested").mkdir(parents=True)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    content = b"payload"
    input_fd = _pipe_with(content)
    real_unlink = executor_worker_module.os.unlink
    cleanup_calls = []

    def remove_then_report_missing(name, *, dir_fd=None):
        cleanup_calls.append(name)
        real_unlink(name, dir_fd=dir_fd)
        raise FileNotFoundError("already removed")

    monkeypatch.setattr(executor_worker_module.os, "unlink", remove_then_report_missing)
    try:
        with pytest.raises(ValueError, match="digest or size changed"):
            _write_stdin_file(
                root_fd, "nested/partial", input_fd,
                hashlib.sha256(content).hexdigest(), len(content) + 1,
            )
        assert not (root / "nested" / "partial").exists()
        assert cleanup_calls == ["partial"]
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_publish_terminal_renames_pending_result_after_durable_completion(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    pending = job_dir / "result-pending.json"
    pending.write_text('{"verdict":"ERROR"}', encoding="utf-8")
    completions = []
    state_updates = []
    worker._complete_admission = lambda details: completions.append(dict(details))
    worker._retry_state_save = lambda **updates: state_updates.append(dict(updates)) or updates
    terminal = {
        "verdict": "ERROR", "exit_code": 3, "lane": "r0-r1", "api": "fleet-host-agent/1",
        "collected_at": "2026-11-27T00:00:00Z", "result_sha256": "a" * 64, "result_size": 21,
    }
    try:
        worker._publish_terminal(terminal, final_state="failed", reason="binding failed")
        assert completions == [terminal]
        assert not pending.exists()
        assert (job_dir / "result.json").read_text(encoding="utf-8") == '{"verdict":"ERROR"}'
        assert state_updates[-1]["verdict"] == "ERROR"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_gate_post_validation_accepts_an_absent_assay_directory(tmp_path, monkeypatch):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    (checkout / "run-gate.toml").write_text("[lanes.r0-r1]\n", encoding="utf-8")
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host")
    monkeypatch.setattr(
        executor_worker_module, "_lane_environment",
        lambda *_args, **_kwargs: ({"environment": "host"}, {"mode": "host"}),
    )
    try:
        worker._validate_run_gate_after_run()
        assert worker.lane_error is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_job_container_teardown_removes_only_stopped_exact_ids_and_rechecks(tmp_path):
    container_id = "9" * 64

    class _Docker:
        def __init__(self):
            self.queries = 0
            self.removed = []

        def job_containers(self, _job_id):
            self.queries += 1
            return [container_id] if self.queries == 1 else []

        def inspect(self, target):
            return {
                "Id": target,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": False},
            }

        def remove_stopped(self, target):
            self.removed.append(target)

    waits = []
    docker = _Docker()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, docker=docker, waiter=waits.append)
    try:
        worker._ensure_job_containers_stopped(remove=True)
        assert docker.removed == [container_id]
        assert docker.queries == 2
        assert waits == [1]
        assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_job_container_teardown_treats_an_explicit_missing_inspect_as_gone(tmp_path):
    container_id = "8" * 64

    class _Docker:
        def __init__(self):
            self.queries = 0

        def job_containers(self, _job_id):
            self.queries += 1
            return [container_id] if self.queries == 1 else []

        def inspect(self, _target):
            return None

        def remove_stopped(self, _target):
            pytest.fail("already missing object should not be removed")

    docker = _Docker()
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, docker=docker)
    try:
        worker._ensure_job_containers_stopped(remove=True)
        assert worker._state()["live_containers"] == []
        assert docker.queries == 2
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure,expected", [
    ("query", "query refused"),
    ("inspect", "inspect refused"),
    ("remove", "remove refused"),
])
def test_job_container_teardown_propagates_admission_refusals(tmp_path, failure, expected):
    container_id = "7" * 64

    class _Docker:
        def job_containers(self, _job_id):
            if failure == "query":
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "query refused")
            return [container_id]

        def inspect(self, _target):
            if failure == "inspect":
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "inspect refused")
            return {
                "Id": container_id,
                "Config": {"Labels": {"run-gate.job": "controller-run-1"}},
                "State": {"Running": False},
            }

        def remove_stopped(self, _target):
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "remove refused")

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, docker=_Docker())
    with pytest.raises(AdmissionError, match=expected):
        worker._ensure_job_containers_stopped(remove=True)
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


def test_worker_environment_does_not_invent_run_gate_expected_runner(tmp_path, monkeypatch):
    monkeypatch.setenv("RUN_GATE_EXPECTED_RUNNER", "host-selected-name")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        environment = worker._environment()
        assert "RUN_GATE_EXPECTED_RUNNER" not in environment
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_simple_result_uses_clock_when_collection_timestamp_is_unavailable(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker.clock = lambda: "2026-11-27T00:00:00Z"
    worker._save_state(collection={"status": "missing-timestamp"})
    try:
        terminal = worker._simple_result("ERROR", int(ExitCode.REFUSAL), "missing collection timestamp")
        assert terminal["collected_at"] == "2026-11-27T00:00:00Z"
        result = json.loads((worker.job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["collection"] == {"status": "missing-timestamp"}
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_mount_validation_rejects_each_nonmatching_mount_shape(tmp_path):
    container_id = "6" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", project=".", lane="r0-r1", sha=SHA)
    source = str(worker.repo_root / worker.checkout_rel)
    base = {"Id": container_id, "State": {"Running": False}}
    bad_mount_sets = (
        None,
        [],
        ["not-a-mount"],
        [{"Type": "volume", "Source": source, "Destination": "/workspace"}],
        [{"Type": "bind", "Source": "/other", "Destination": "/workspace"}],
        [{"Type": "bind", "Source": source, "Destination": "relative"}],
        [{"Type": "bind", "Source": source, "Destination": 7}],
    )
    try:
        for mounts in bad_mount_sets:
            with pytest.raises(AdmissionError, match="does not mount this job's checkout"):
                worker._verify_container_observation(
                    {**base, "Mounts": mounts}, container_id=container_id, event_lane="r0-r1",
                    mode="ephemeral", persistent_name=None, expected_sha=SHA,
                )
        with pytest.raises(AdmissionError, match="host-mode lane.*emitted a container id"):
            worker._verify_container_observation(
                {**base, "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}]},
                container_id=container_id, event_lane="r0-r1", mode="host",
                persistent_name=None, expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_exec_binding_preserves_admission_inspect_failure_and_refuses_wrong_runner_id(tmp_path):
    container_id = "5" * 64
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='runner'\n"
        "[environments.runner]\nmode='exec'\ncontainer_name='persistent-runner'\n",
        encoding="utf-8",
    )
    worker._save_state(lane_mode="exec", runner_name="persistent-runner")
    event = {"event": "lane-started", "lane": "r0-r1", "container_id": container_id}

    class _InspectRefusal:
        def inspect(self, _target):
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "inspect refused")

    worker.docker = _InspectRefusal()
    try:
        with pytest.raises(AdmissionError, match="inspect refused"):
            worker._inspect_container_binding(event, expected_sha=SHA)

        source = str(worker.repo_root / worker.checkout_rel)
        answer = {
            "Id": container_id, "Name": "/persistent-runner", "State": {"Running": True},
            "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
        }

        class _WrongNameTarget:
            def inspect(self, target):
                return answer if target == container_id else {**answer, "Id": "4" * 64}

        worker.docker = _WrongNameTarget()
        with pytest.raises(AdmissionError, match="does not match event container"):
            worker._inspect_container_binding(event, expected_sha=SHA)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_teardown_rejects_incomplete_records_and_missing_providers(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        with pytest.raises(AdmissionError, match="record is incomplete"):
            worker._teardown_containers([{"mode": "ephemeral", "lane": "r0-r1"}], expected_sha=SHA)
        worker.docker = object()
        with pytest.raises(AdmissionError, match="teardown provider is unavailable"):
            worker._teardown_containers(
                [{"mode": "ephemeral", "id": "3" * 64, "lane": "r0-r1"}], expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_worker_run_unlocks_memory_ticket_when_unlock_itself_fails(tmp_path, monkeypatch):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    memory_lock = os.open(tmp_path / "memory.ticket", os.O_CREAT | os.O_RDWR, 0o600)
    worker.memory_lock_fd = memory_lock
    worker._await_scope_confirmation = lambda: True

    def fail_request():
        raise AdmissionError(ExitCode.REFUSAL, "invalid durable request")

    worker._read_request = fail_request
    worker._finish_unstarted = lambda exit_code, _reason: int(exit_code)
    real_flock = executor_worker_module.fcntl.flock

    def fail_memory_unlock(fd, operation):
        if fd == memory_lock and operation == fcntl.LOCK_UN:
            raise OSError("memory lock unlock failed")
        return real_flock(fd, operation)

    monkeypatch.setattr(executor_worker_module.fcntl, "flock", fail_memory_unlock)
    assert worker.run() == int(ExitCode.REFUSAL)
    with pytest.raises(OSError):
        os.fstat(memory_lock)


def test_finish_unstarted_keeps_charge_when_request_identity_is_missing(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.group = None
    try:
        result = worker._finish_unstarted(int(ExitCode.REFUSAL), "missing identity")
        assert result == int(ExitCode.QUEUED_WITHDRAWN)
        assert worker._state()["retry_required"] is True
        assert "inherited admission lock" in worker._state()["reason"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_retries_oserror_during_collection_then_publishes(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker._validate_run_gate_after_run = lambda: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []
    collects = []

    def collect():
        collects.append(1)
        if len(collects) == 1:
            raise OSError("temporary store read failure")
        worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
        return worker._state()["collection"]

    worker._collect = collect
    terminal = {
        "verdict": "ERROR", "exit_code": 3, "lane": "r0-r1", "api": "fleet-host-agent/1",
        "collected_at": "2026-11-27T00:00:00Z", "result_sha256": "a" * 64,
        "result_size": 12, "binding_reasons": ["test binding failure"],
    }

    def bind(*_args, **_kwargs):
        (job_dir / "result-pending.json").write_text(json.dumps({
            "containers": [], "binding": {"reasons": ["test binding failure"]},
        }), encoding="utf-8")
        return terminal

    worker._bind_verdict = bind
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((value, kwargs))
    waits = []
    worker.waiter = waits.append
    try:
        assert worker._finalize_lane(0) == 3
        assert len(collects) == 2
        assert waits == [1]
        assert len(published) == 1
        assert worker._state()["retry_required"] is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finish_unstarted_skips_collection_without_checkout(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker.request_digest = "d" * 64
    worker.group = "controller"
    os.close(worker.checkout_fd)
    worker.checkout_fd = -1
    worker.runner = None
    worker.checkout_rel = ""
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    calls = []
    worker._publish_terminal = lambda *_args, **_kwargs: calls.append("published")
    try:
        assert worker._finish_unstarted(int(ExitCode.PREREQUISITE_MISSING), "missing optional image") == int(ExitCode.PREREQUISITE_MISSING)
        assert calls == ["published"]
        assert json.loads((worker.job_dir / "result-pending.json").read_text())["verdict"] == "NOT_RUN"
    finally:
        for fd in (worker.project_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("guard_present", [None, True])
def test_finalize_lane_without_a_cancel_ignores_guard_presence(tmp_path, guard_present):
    """FD-129 F3: the guard deferral belongs to a cancel, never to a ceiling stop.

    A lane stopped only at its ceiling records no cancel, so `_finalize_lane`
    must not read the guard for it: with presence unknown or true the job still
    finalizes ERROR with the ceiling reason instead of looping in `stopping`.
    """

    worker, _runner, job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    worker._save_state(
        lane_mode="host", runner_name=None, checkout={"ready": True, "sha": SHA},
        cancel_requested=False, guard={"present": guard_present},
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n", encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    worker._read_events = lambda **_kwargs: [event]
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []

    def collect():
        worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
        return worker._state()["collection"]

    worker._collect = collect
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    worker.lane_error = "lane-log-limit-exceeded"
    waits = []

    def bounded_waiter(seconds):
        waits.append(seconds)
        if len(waits) > 1:
            raise AssertionError("finalization deferred a ceiling stop instead of finalizing it")

    worker.waiter = bounded_waiter
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert waits == [], waits
        state = worker._state()
        # The ceiling reason is the durable one: it is in the pending result's
        # binding reasons and in the published final state.
        assert state["state"] != "stopping", state
        assert "lane-log-limit-exceeded" in str(published[0][1].get("reason") or ""), published
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "ERROR"
        assert "lane-log-limit-exceeded" in result["binding"]["reasons"]
        assert published[0][1]["final_state"] == "failed"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("damage,expected", [
    ("broken-config", "run-gate-config-invalid-after-lane"),
    ("assay-symlink", "assay-directory-symlink-after-lane"),
])
def test_finalize_lane_turns_permanent_repository_damage_into_terminal_error(tmp_path, damage, expected):
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    config = checkout / "run-gate.toml"
    config.write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    if damage == "broken-config":
        config.write_text("[lanes.r0-r1\n", encoding="utf-8")
    else:
        (checkout / ".assay").symlink_to(checkout / "missing-assay")
    worker._save_state(
        lane_mode="host", runner_name=None, checkout={"ready": True, "sha": SHA},
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n", encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    worker._read_events = lambda **_kwargs: [event]
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []

    def collect():
        worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
        return worker._state()["collection"]

    worker._collect = collect
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "ERROR"
        assert any(expected in reason for reason in result["binding"]["reasons"])
        assert published[0][1]["final_state"] == "failed"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_turns_a_tree_limit_into_terminal_error_after_stop_proofs(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker._save_state(lane_mode="host", runner_name=None, checkout={"ready": True, "sha": SHA})
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n", encoding="utf-8",
    )
    event = {
        "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
        "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
    }
    worker._read_events = lambda **_kwargs: [event]
    worker._validate_run_gate_after_run = lambda: None
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []

    def too_many_entries():
        worker.permanent_defect = "MAX_TREE_ENTRIES exceeded"
        worker.lane_error = worker.permanent_defect
        raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, worker.permanent_defect)

    worker._collect = too_many_entries
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "ERROR"
        assert "MAX_TREE_ENTRIES exceeded" in result["binding"]["reasons"]
        assert worker._state()["collection"]["reason"] == "MAX_TREE_ENTRIES exceeded"
        assert published[0][1]["final_state"] == "failed"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_turns_null_container_id_into_terminal_error(tmp_path):
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='tester'\n"
        "[environments.tester]\nmode='ephemeral'\nimage='tester:local'\n",
        encoding="utf-8",
    )
    worker._save_state(
        lane_mode="ephemeral", runner_name=None, checkout={"ready": True, "sha": SHA},
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n", encoding="utf-8",
    )
    events = [
        {
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-started",
            "lane": "r0-r1", "container_id": None, "image_id": None, "adopted": False,
        },
        {
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
            "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
        },
    ]
    worker._read_events = lambda **_kwargs: events
    worker.docker = object()
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None

    def collect():
        worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
        return worker._state()["collection"]

    worker._collect = collect
    worker._teardown_containers = lambda *_args, **_kwargs: None
    worker._remove_checkout = lambda: None
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        result = json.loads((job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "ERROR"
        assert any("has no full lane-started id" in reason for reason in result["binding"]["reasons"])
        assert published[0][1]["final_state"] == "failed"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_saved_collection_discards_a_store_archive_that_cannot_be_reopened(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    digest = "a" * 64
    worker._save_state(collection={
        "store_rel": "stores/cache",
        "artifacts_sha256": digest,
        "artifacts_size": 4,
        "store": {"status": "collected", "sha256": digest, "size": 4},
    })

    def archive_saved(name, **_kwargs):
        if name == "artifacts.tgz":
            return digest, 4
        raise AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "saved store archive disappeared")

    worker._archive_saved = archive_saved
    try:
        assert worker._saved_collection("stores/cache") is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("mode,event,answer,message", [
    ("host", {"event": "lane-started", "container_id": "a" * 64}, None, "has no lane"),
    ("ephemeral", {"event": "lane-started", "lane": "r0-r1", "container_id": "short"}, None, "non-full container id"),
    ("host", {"event": "lane-started", "lane": "r0-r1", "container_id": "a" * 64}, None, "host-mode lane"),
    ("ephemeral", {"event": "lane-started", "lane": "r0-r1", "container_id": "a" * 64},
     {"Id": "b" * 64, "State": {"Running": False}}, "did not confirm full id"),
    ("exec", {"event": "lane-started", "lane": "r0-r1", "container_id": "a" * 64},
     {"Id": "a" * 64, "State": {"Running": True}}, None),
])
def test_lane_container_wait_covers_bad_host_exec_and_full_id_answers(tmp_path, mode, event, answer, message):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker._save_state(lane_mode=mode, runner_name="persistent-runner" if mode == "exec" else None)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: [event]

    class _Docker:
        def inspect(self, _target):
            return answer

    worker.docker = _Docker()
    try:
        if message is not None:
            with pytest.raises(AdmissionError, match=message):
                worker._wait_for_lane_containers()
        else:
            assert worker._wait_for_lane_containers() == [event]
            assert worker._state()["live_containers"] == []
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure,message", [
    ("admission", "wrapped inspect refusal"),
    ("generic", "Docker inspect .* failed"),
    ("invalid-answer", "returned an invalid object"),
    ("invalid-state", "state for .* is unreadable"),
])
def test_container_teardown_retries_only_after_confirmable_inspection(tmp_path, failure, message):
    container_id = "c" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1", sha=SHA)
    source = str(worker.repo_root / worker.checkout_rel)
    labels = {
        "run-gate.repo": "vbpub", "run-gate.project": ".", "run-gate.lane": "r0-r1",
        "run-gate.commit": SHA, "run-gate.name-schema": "2", "run-gate.started": "now",
        "run-gate.job": worker.job_id,
    }
    answer = {
        "Id": container_id, "State": {"Running": False},
        "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
        "Config": {"Labels": labels},
    }

    class _Docker:
        def inspect(self, _target):
            if failure == "admission":
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "wrapped inspect refusal")
            if failure == "generic":
                raise RuntimeError("socket unavailable")
            if failure == "invalid-answer":
                return []
            if failure == "invalid-state":
                return {**answer, "State": {"Running": "false"}}
            return answer

        def remove_stopped(self, _target):
            pytest.fail("unconfirmed container must not be removed")

    worker.docker = _Docker()
    record = {"id": container_id, "lane": "r0-r1", "mode": "ephemeral", "name": None}
    try:
        with pytest.raises(AdmissionError, match=message):
            worker._teardown_containers([record], expected_sha=SHA)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_exec_binding_preserves_admission_failure_from_persistent_name_inspect(tmp_path):
    container_id = "d" * 64
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(project=".", lane="r0-r1", sha=SHA)
    worker._save_state(lane_mode="exec", runner_name="persistent-runner")
    source = str(worker.repo_root / worker.checkout_rel)

    class _Docker:
        def inspect(self, target):
            if target == "persistent-runner":
                raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "named runner inspect refused")
            return {
                "Id": container_id, "Name": "/persistent-runner", "State": {"Running": True},
                "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
            }

    worker.docker = _Docker()
    try:
        with pytest.raises(AdmissionError, match="named runner inspect refused"):
            worker._inspect_container_binding(
                {"event": "lane-started", "lane": "r0-r1", "container_id": container_id},
                expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_skips_long_and_partial_unanchored_lines(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    (job_dir / "lane.log").write_bytes(
        b"x" * 70000 + b"\n"
        + b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n"
        + b"partial diagnostic"
    )
    try:
        summary, verdict, exit_code = worker._last_lane_summary()
        assert summary == "run-gate: lane 'r0-r1' verdict PASS; exit_code 0"
        assert verdict == "PASS" and exit_code == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_log_drain_caps_bytes_and_marks_overflow_for_normal_stop(tmp_path):
    from dataclasses import replace

    worker = _worker(tmp_path, _VersionRunner({}))
    worker.policy = replace(worker.policy, lane_log_max_bytes=1048576)
    log_path = tmp_path / "lane.log"
    log_fd = os.open(log_path, os.O_CREAT | os.O_WRONLY, 0o600)
    read_fd, write_fd = os.pipe()
    payload = b"x" * (1048576 + 1)

    def write_payload():
        try:
            view = memoryview(payload)
            while view:
                count = os.write(write_fd, view)
                view = view[count:]
        finally:
            os.close(write_fd)

    class Process:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    writer = threading.Thread(target=write_payload)
    writer.start()
    process = Process()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    writer.join()
    stop_calls = []
    worker.runner_process = process
    worker._request_worker_stop = lambda process: stop_calls.append(process)
    worker._check_lane_log_limit(process)
    assert log_path.stat().st_size == 1048576
    assert worker._lane_log_bytes == 1048576
    assert worker.lane_error == "lane-log-limit-exceeded"
    assert worker._lane_log_overflow.is_set()
    assert stop_calls == [process]
    os.close(worker.repo_root_fd)


def test_lane_log_drain_stops_after_bounded_pipe_capacity_when_lane_exited(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    pipe_capacity = fcntl.fcntl(read_fd, fcntl.F_GETPIPE_SZ)
    log_path = tmp_path / "lane-stopped.log"
    log_fd = os.open(log_path, os.O_CREAT | os.O_WRONLY, 0o600)
    delivered = 0
    real_read = os.read

    def descendant_keeps_writing(fd, size):
        nonlocal delivered
        if fd != read_fd:
            return real_read(fd, size)
        if delivered >= pipe_capacity * 2:
            raise BlockingIOError()
        amount = min(size, pipe_capacity * 2 - delivered)
        delivered += amount
        return b"x" * amount

    monkeypatch.setattr(executor_worker_module.os, "read", descendant_keeps_writing)

    class Process:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    process = Process()
    worker._lane_log_stop.set()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    os.close(write_fd)
    assert log_path.stat().st_size == pipe_capacity
    assert worker._lane_log_bytes == pipe_capacity
    os.close(worker.repo_root_fd)


def test_lane_log_write_failure_keeps_draining_and_stop_error_is_handled(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    os.write(write_fd, b"diagnostic output")
    os.close(write_fd)
    log_fd = os.open(tmp_path / "unwritable-lane.log", os.O_CREAT | os.O_WRONLY, 0o600)
    real_write = os.write

    def fail_log_write(fd, data):
        if fd == log_fd:
            raise OSError("disk full")
        return real_write(fd, data)

    monkeypatch.setattr(executor_worker_module.os, "write", fail_log_write)

    class Process:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

        def poll(self):
            return None

    process = Process()
    worker.runner_process = process
    worker._request_worker_stop = lambda _process: (_ for _ in ()).throw(AdmissionError(2, "stop unavailable"))
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    assert worker._lane_log_write_failed.is_set()
    assert worker._lane_log_failure_reason == "lane-log-write-failed: disk full"
    assert worker.lane_error is None
    worker._check_lane_log_limit(process)
    assert worker.lane_error == "lane-log-write-failed: disk full"
    os.close(worker.repo_root_fd)


def test_lane_log_error_preserves_prior_error_and_does_not_stop_exited_lane(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.lane_error = "earlier lane error"
    worker._lane_log_write_failed.set()
    worker._lane_log_failure_reason = "lane-log-write-failed: disk full"
    stopped = []

    class ExitedProcess:
        def poll(self):
            return 0

    process = ExitedProcess()
    worker.runner_process = None
    worker._request_worker_stop = lambda item: stopped.append(item)
    worker._check_lane_log_limit(process)
    assert worker.lane_error == "earlier lane error"
    assert stopped == []
    os.close(worker.repo_root_fd)


def test_lane_log_drain_handles_missing_stream_and_stopped_pipe_events(tmp_path, monkeypatch):
    eagain_root = tmp_path / "eagain"
    eagain_root.mkdir()
    worker = _worker(eagain_root, _VersionRunner({}))
    empty_fd = os.open(tmp_path / "empty.log", os.O_CREAT | os.O_WRONLY, 0o600)
    worker._drain_lane_log(None, empty_fd)
    os.close(worker.repo_root_fd)

    worker = _worker(tmp_path, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    log_fd = os.open(eagain_root / "eagain.log", os.O_CREAT | os.O_WRONLY, 0o600)

    class Process:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    process = Process()
    worker._lane_log_stop.set()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    os.close(write_fd)
    os.close(worker.repo_root_fd)

    post_read_root = tmp_path / "post-read"
    post_read_root.mkdir()
    worker = _worker(post_read_root, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    log_fd = os.open(post_read_root / "post-read.log", os.O_CREAT | os.O_WRONLY, 0o600)
    real_read = os.read
    set_once = [True]

    def stop_after_chunk(fd, size):
        if fd == read_fd and set_once[0]:
            set_once[0] = False
            worker._lane_log_stop.set()
            return b"buffered"
        if fd == read_fd:
            raise BlockingIOError()
        return real_read(fd, size)

    monkeypatch.setattr(executor_worker_module.os, "read", stop_after_chunk)
    class PostReadProcess:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    process = PostReadProcess()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    os.close(write_fd)
    assert (post_read_root / "post-read.log").read_bytes() == b"buffered"
    os.close(worker.repo_root_fd)

    wait_root = tmp_path / "wait-branch"
    wait_root.mkdir()
    worker = _worker(wait_root, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    log_fd = os.open(wait_root / "wait-branch.log", os.O_CREAT | os.O_WRONLY, 0o600)

    class StepStop:
        set_value = False
        waits = 0

        def is_set(self):
            return self.set_value

        def wait(self, _duration):
            self.waits += 1
            self.set_value = True
            return self.waits > 1

    step_stop = StepStop()
    worker._lane_log_stop = step_stop

    def empty_pipe(fd, _size):
        if fd == read_fd:
            raise BlockingIOError()
        return real_read(fd, _size)

    monkeypatch.setattr(executor_worker_module.os, "read", empty_pipe)

    class WaitProcess:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    process = WaitProcess()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    os.close(write_fd)
    assert step_stop.waits == 2
    os.close(worker.repo_root_fd)


def test_lane_log_short_write_becomes_write_failure_and_discards(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    os.write(write_fd, b"diagnostic")
    os.close(write_fd)
    log_fd = os.open(tmp_path / "short-write.log", os.O_CREAT | os.O_WRONLY, 0o600)
    monkeypatch.setattr(executor_worker_module.os, "write", lambda _fd, _data: 0)

    class Process:
        stdout = os.fdopen(read_fd, "rb", buffering=0)

    process = Process()
    worker._drain_lane_log(process.stdout, log_fd)
    process.stdout.close()
    assert worker._lane_log_write_failed.is_set()
    assert worker._lane_log_failure_reason == "lane-log-write-failed: short lane.log write"
    os.close(worker.repo_root_fd)


def test_lane_log_drain_closes_pipe_and_log_fd_after_cleanup_errors(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    read_fd, write_fd = os.pipe()
    log_fd = os.open(tmp_path / "cleanup-errors.log", os.O_CREAT | os.O_WRONLY, 0o600)
    real_close = os.close

    class BrokenClosePipe:
        def fileno(self):
            return read_fd

        def close(self):
            raise OSError("pipe close failed")

    def fail_duplicate_close(fd):
        if fd == log_fd:
            raise OSError("duplicate log close failed")
        real_close(fd)

    real_close(write_fd)
    monkeypatch.setattr(executor_worker_module.os, "close", fail_duplicate_close)
    try:
        worker._drain_lane_log(BrokenClosePipe(), log_fd)
        assert worker._lane_log_setup_failed.is_set()
        assert worker._lane_log_setup_error == "lane-log-setup-failed: pipe close failed"
        with pytest.raises(OSError):
            os.fstat(read_fd)
    finally:
        real_close(log_fd)
        os.close(worker.repo_root_fd)


def test_close_lane_stdout_leaves_a_reused_descriptor_number_alone():
    read_fd, write_fd = os.pipe()
    os.close(write_fd)

    class ReusingPipe:
        def fileno(self):
            return read_fd

        def close(self):
            # Stand in for another thread taking the number right after close.
            replacement = os.open(os.devnull, os.O_RDONLY)
            os.dup2(replacement, read_fd)
            os.close(replacement)

    try:
        assert executor_worker_module.HostJobWorker._close_lane_stdout(ReusingPipe()) is None
        os.fstat(read_fd)
    finally:
        os.close(read_fd)


def test_lane_log_drain_reports_a_log_descriptor_that_will_not_close(tmp_path, monkeypatch):
    worker = _worker(tmp_path, _VersionRunner({}))
    log_fd = os.open(tmp_path / "log-close.log", os.O_CREAT | os.O_WRONLY, 0o600)
    real_close = os.close

    def fail_log_close(fd):
        if fd == log_fd:
            raise OSError("duplicate log close failed")
        real_close(fd)

    monkeypatch.setattr(executor_worker_module.os, "close", fail_log_close)
    try:
        worker._drain_lane_log(None, log_fd)
        assert worker._lane_log_setup_failed.is_set()
        assert worker._lane_log_setup_error == "lane-log-setup-failed: duplicate log close failed"
    finally:
        real_close(log_fd)
        os.close(worker.repo_root_fd)


def test_lane_log_drain_keeps_the_first_error_when_the_pipe_close_fails_too(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    log_fd = os.open(tmp_path / "two-errors.log", os.O_CREAT | os.O_WRONLY, 0o600)

    class UnusablePipe:
        closed = True

        def fileno(self):
            raise OSError("pipe fileno failed")

        def close(self):
            raise OSError("pipe close failed")

    try:
        worker._drain_lane_log(UnusablePipe(), log_fd)
        assert worker._lane_log_setup_error == "lane-log-setup-failed: pipe fileno failed"
        with pytest.raises(OSError):
            os.fstat(log_fd)
    finally:
        os.close(worker.repo_root_fd)


def test_close_lane_stdout_returns_the_close_error_when_the_number_is_gone():
    class GonePipe:
        def fileno(self):
            return -1

        def close(self):
            raise OSError("pipe close failed")

    error = executor_worker_module.HostJobWorker._close_lane_stdout(GonePipe())
    assert str(error) == "pipe close failed"


def test_record_lane_exit_persists_only_the_first_observed_status(tmp_path):
    worker = _worker(tmp_path, _VersionRunner({}))
    saves = []
    worker._retry_state_save = lambda **updates: saves.append(updates)
    try:
        worker._record_lane_exit(7)
        worker._record_lane_exit(7)
        assert worker._lane_exit_status == 7
        assert len(saves) == 1
        assert saves[0]["lane_process_status"] == 7
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("close_error", [False, True])
def test_run_lane_joins_pipe_drainer_and_keeps_normal_exit_output(tmp_path, close_error):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1", "extra_argv": [], "base": None}
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    worker.repo_root = repo
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": worker.job_id, "state": "running",
        "guard": {"present": False}, "lane_mode": "host",
    }), encoding="utf-8")
    worker._helper = lambda mode, *args, cwd_fd=None: (
        executor_worker_module._prepare_event(cwd_fd, args[1]), CommandResult(0)
    )[1]
    worker._read_events = lambda *, final=True: []
    payload = b"normal buffered lane output\n"
    read_fd, write_fd = os.pipe()

    raw_stdout_fd = read_fd

    class RawStdout:
        closed = False
        close_calls = 0

        def fileno(self):
            return raw_stdout_fd

        def close(self):
            self.close_calls += 1
            if close_error and self.close_calls == 1:
                raise OSError("injected close error")
            if not self.closed:
                try:
                    os.close(raw_stdout_fd)
                except OSError:
                    pass
                self.closed = True

    raw_stdout = RawStdout()

    class LaneOutput:
        def fileno(self):
            return raw_stdout.fileno()

        def close(self):
            if close_error:
                raise OSError("injected close error")
            raw_stdout.close()

    class Process:
        pid = 876
        stdout = LaneOutput()

        @staticmethod
        def poll():
            return 0

    process = Process()

    class Runner:
        def start(self, *_args, **_kwargs):
            os.write(write_fd, payload)
            os.close(write_fd)
            return process

    worker.runner = Runner()
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert (worker.job_dir / "lane.log").read_bytes() == payload
        assert worker._lane_log_bytes == len(payload)
        assert raw_stdout.closed is not close_error
        with pytest.raises(OSError):
            os.fstat(raw_stdout_fd)
    finally:
        if not raw_stdout.closed:
            raw_stdout.close_calls = 1
            raw_stdout.close()
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure", [
    "dup", "thread-start", "dup-stop-refused", "thread-start-close-error",
    "drain-fileno-refused", "drain-fcntl-refused", "dup-after-exit", "stdout-lookup",
    "dup-stop-oserror", "thread-start-dup-close-error",
])
def test_run_lane_log_setup_failure_stops_live_child_and_records_exit(tmp_path, monkeypatch, failure):
    worker = _worker(tmp_path, _VersionRunner({}))
    worker.runner_identity = RunnerIdentity("runner", 1001, 1002, (1002,))
    worker.request = {"repo": "vbpub", "project": ".", "lane": "r0-r1", "extra_argv": [], "base": None}
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    worker.repo_root = repo
    worker.checkout_rel = ".fleetd-worktrees/controller-run-1"
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.job_dir.mkdir(parents=True)
    (worker.job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": worker.job_id, "state": "running",
        "guard": {"present": False}, "lane_mode": "host",
    }), encoding="utf-8")
    worker._helper = lambda mode, *args, cwd_fd=None: (
        executor_worker_module._prepare_event(cwd_fd, args[1]), CommandResult(0)
    )[1]
    worker._read_events = lambda *, final=True: []
    read_fd, write_fd = os.pipe()
    write_fd_open = [True]

    class LaneOutput:
        def __init__(self):
            self.raw = os.fdopen(read_fd, "rb", buffering=0)

        @property
        def closed(self):
            return self.raw.closed

        def fileno(self):
            if failure == "drain-fileno-refused":
                raise OSError("injected fileno failure")
            return self.raw.fileno()

        def close(self):
            self.raw.close()
            if failure == "thread-start-close-error":
                raise OSError("injected stdout close failure")

    lane_output = LaneOutput()

    class Process:
        pid = 991
        status = None
        poll_calls = 0
        stdout_reads = 0

        @property
        def stdout(self):
            self.stdout_reads += 1
            if failure == "stdout-lookup":
                raise OSError("injected stdout lookup failure")
            return lane_output

        def poll(self):
            self.poll_calls += 1
            if self.poll_calls > 12:
                pytest.fail("fake process was polled beyond its finite stop sequence")
            return self.status

    process = Process()
    if failure == "dup-after-exit":
        process.status = 0

    class Runner:
        log_fd = None

        def start(self, *_args, output_fd, **_kwargs):
            self.log_fd = output_fd
            return process

    runner = Runner()
    worker.runner = runner
    stopped = []

    class Signals:
        def terminate_group(self, pid):
            stopped.append(pid)
            process.status = 143
            if write_fd_open[0]:
                os.close(write_fd)
                write_fd_open[0] = False

    worker.process_signals = Signals()
    if failure in {"dup-stop-refused", "drain-fileno-refused", "drain-fcntl-refused"}:
        def refuse_stop(_process):
            raise AdmissionError(ExitCode.REFUSAL, "injected stop refusal")

        worker._request_worker_stop = refuse_stop
    if failure == "dup-stop-oserror":
        def break_stop(_process):
            raise OSError("injected stop state failure")

        worker._request_worker_stop = break_stop
    saved_states = []
    original_save_state = worker._save_state

    def capture_state(**updates):
        if "state" in updates:
            saved_states.append(updates["state"])
        return original_save_state(**updates)

    worker._save_state = capture_state
    recorded_exits = []
    original_record_exit = worker._record_lane_exit

    def capture_exit(status):
        recorded_exits.append(status)
        return original_record_exit(status)

    worker._record_lane_exit = capture_exit
    duplicate_fds = []
    real_dup = os.dup
    if failure in {"dup", "dup-stop-refused", "dup-after-exit", "dup-stop-oserror"}:
        def fail_log_dup(fd):
            if fd == runner.log_fd:
                raise OSError("dup failed")
            return real_dup(fd)

        monkeypatch.setattr(executor_worker_module.os, "dup", fail_log_dup)
    elif failure.startswith("thread-start") or failure in {"drain-fileno-refused", "drain-fcntl-refused"}:
        def record_dup(fd):
            duplicate = real_dup(fd)
            if fd == runner.log_fd:
                duplicate_fds.append(duplicate)
            return duplicate

        monkeypatch.setattr(executor_worker_module.os, "dup", record_dup)
        if failure == "thread-start-dup-close-error":
            real_close = os.close

            def close_then_report(fd):
                real_close(fd)
                if fd in duplicate_fds:
                    monkeypatch.setattr(executor_worker_module.os, "close", real_close)
                    raise OSError("injected duplicate close failure")

            monkeypatch.setattr(executor_worker_module.os, "close", close_then_report)
        if failure.startswith("thread-start"):
            monkeypatch.setattr(
                executor_worker_module.threading.Thread, "start",
                lambda _thread: (_ for _ in ()).throw(RuntimeError("thread start failed")),
            )
        else:
            class SynchronousThread:
                def __init__(self, *, target, args, daemon):
                    self.target = target
                    self.args = args
                    self.daemon = daemon
                    self.joined = False

                def start(self):
                    self.target(*self.args)

                def join(self):
                    self.joined = True
                    return None

            monkeypatch.setattr(executor_worker_module.threading, "Thread", SynchronousThread)
            if failure == "drain-fcntl-refused":
                real_fcntl = executor_worker_module.fcntl.fcntl

                def fail_pipe_capacity(fd, command):
                    if fd == read_fd and command == fcntl.F_GETPIPE_SZ:
                        raise OSError("injected pipe capacity failure")
                    return real_fcntl(fd, command)

                monkeypatch.setattr(executor_worker_module.fcntl, "fcntl", fail_pipe_capacity)
    try:
        waiter_calls = []
        memory_lock = None
        if failure == "dup-after-exit":
            memory_lock = os.open(tmp_path / "memory.lock", os.O_CREAT | os.O_RDWR, 0o600)

        def bounded_waiter(_seconds):
            waiter_calls.append(None)
            if len(waiter_calls) > 4:
                pytest.fail("worker loop exceeded its finite fake wait sequence")
            if failure in {"dup-stop-refused", "drain-fileno-refused", "drain-fcntl-refused"} and len(waiter_calls) == 2:
                process.status = 143
                if write_fd_open[0]:
                    os.close(write_fd)
                    write_fd_open[0] = False

        worker.waiter = bounded_waiter
        expected_status = 0 if failure == "dup-after-exit" else 143
        if failure == "dup-stop-oserror":
            with pytest.raises(OSError, match="injected stop state failure"):
                worker._run_lane("run-gate", "host", {"runner_name": None}, memory_lock)
            assert lane_output.closed
            return
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, memory_lock) == expected_status
        state = worker._state()
        assert worker.lane_error.startswith("lane-log-setup-failed:")
        assert stopped == ([] if failure in {"dup-stop-refused", "drain-fileno-refused", "drain-fcntl-refused", "dup-after-exit"} else [process.pid])
        assert state["lane_process_status"] == expected_status
        assert state["lane_may_be_live"] is False
        if failure not in {"dup-stop-refused", "drain-fileno-refused", "drain-fcntl-refused", "dup-after-exit"}:
            assert state["stop_signal"] == "sent"
        # With no stream object there is nothing the worker could close.
        assert lane_output.closed is (failure != "stdout-lookup")
        assert worker.runner_process is None
        assert (worker._lane_log_thread is not None) is (failure in {"drain-fileno-refused", "drain-fcntl-refused"})
        if failure in {"drain-fileno-refused", "drain-fcntl-refused"}:
            assert worker._lane_log_thread.joined
        assert process.stdout_reads == 1
        if failure == "dup-after-exit":
            assert recorded_exits == [0]
            assert "running" not in saved_states
            assert saved_states[-1] == "collecting"
        for descriptor in duplicate_fds:
            with pytest.raises(OSError):
                os.fstat(descriptor)
    finally:
        if not lane_output.closed:
            lane_output.raw.close()
        if write_fd_open[0]:
            os.close(write_fd)
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_long_line_continuation_does_not_read_past_ceiling(tmp_path, monkeypatch):
    from dataclasses import replace

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker.policy = replace(worker.policy, lane_log_max_bytes=65540)
    (job_dir / "lane.log").write_bytes(
        b"x" * 65540 + b"\nrun-gate: lane 'r0-r1' verdict PASS; exit_code 0\n",
    )
    bytes_read = 0
    real_read = os.read

    def count_read(fd, size):
        nonlocal bytes_read
        chunk = real_read(fd, size)
        bytes_read += len(chunk)
        return chunk

    monkeypatch.setattr(executor_worker_module.os, "read", count_read)
    try:
        with pytest.raises(AdmissionError, match="anchored Run-Gate summary is missing"):
            worker._last_lane_summary()
        assert bytes_read == 65540
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_skips_multichunk_unanchored_line_and_finds_following_summary(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    summary = b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n"
    (job_dir / "lane.log").write_bytes(b"x" * 200000 + b"\n" + summary)
    try:
        assert worker._last_lane_summary() == (
            "run-gate: lane 'r0-r1' verdict PASS; exit_code 0", "PASS", 0,
        )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_rejects_oversized_anchored_line(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    prefix = b"run-gate: lane 'r0-r1' verdict "
    (job_dir / "lane.log").write_bytes(prefix + b"x" * 70000 + b"\n")
    try:
        with pytest.raises(AdmissionError, match="anchored Run-Gate summary is too large"):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_rejects_incomplete_anchored_line(tmp_path):
    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    (job_dir / "lane.log").write_bytes(b"run-gate: lane 'r0-r1' verdict PASS; exit_code 0")
    try:
        with pytest.raises(AdmissionError, match="anchored Run-Gate summary is incomplete"):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_lane_summary_scan_stops_at_configured_ceiling(tmp_path):
    from dataclasses import replace

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    worker.request["lane"] = "r0-r1"
    worker.policy = replace(worker.policy, lane_log_max_bytes=16)
    (job_dir / "lane.log").write_bytes(b"x" * 16)
    try:
        with pytest.raises(AdmissionError, match="anchored Run-Gate summary is missing"):
            worker._last_lane_summary()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_verdict_binding_records_inspection_errors_and_rejects_invalid_lane(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(repo="vbpub", lane="r0-r1", sha=SHA)
    worker._host_checkout_line = lambda: ("checkout line", SHA)
    worker._container_mode = lambda _lane: ("host", None)
    worker._last_lane_summary = lambda: (
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0", "PASS", 0,
    )
    verdict_event = {
        "event": "lane-verdict", "lane": "r0-r1", "verdict": "PASS",
        "exit_code": 0, "lane_exit_code": 0,
    }
    try:
        terminal = worker._bind_verdict(
            [verdict_event], 0,
            [{"id": "e" * 64, "status": "inspection-error", "reason": "inspection was unavailable"}],
        )
        assert terminal["verdict"] == "ERROR"
        saved = json.loads((worker.job_dir / "result-pending.json").read_text(encoding="utf-8"))
        assert "inspection was unavailable" in saved["binding"]["reasons"]

        verified = worker._bind_verdict(
            [verdict_event], 0, [{"id": "e" * 64, "status": "verified"}],
        )
        assert verified["verdict"] == "PASS"

        worker.request["lane"] = None
        with pytest.raises(AdmissionError, match="request lane is invalid"):
            worker._bind_verdict([verdict_event], 0, [])
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_container_event_binding_rejects_a_missing_lane(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        with pytest.raises(AdmissionError, match="lane-started event has no lane"):
            worker._bind_container_events(
                [{"event": "lane-started", "lane": None, "container_id": None}],
                expected_sha=SHA,
            )
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_simple_result_preserves_a_string_collection_timestamp(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})
    worker.clock = lambda: pytest.fail("a durable collection timestamp must be retained")
    try:
        result = worker._simple_result("ERROR", 3, "test error")
        assert result["collected_at"] == "2026-11-27T00:00:00Z"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_run_gate_post_validation_accepts_a_regular_assay_directory(tmp_path):
    worker, _runner, _job_dir, checkout = _ready_worker(tmp_path)
    (checkout / "run-gate.toml").write_text(
        "[lanes.r0-r1]\nenvironment='host'\n[environments.host]\nmode='host'\n",
        encoding="utf-8",
    )
    (checkout / ".assay").mkdir()
    worker.request.update(project=".", lane="r0-r1")
    worker._save_state(lane_mode="host")
    try:
        worker._validate_run_gate_after_run()
        assert worker.lane_error is None
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("case", [
    "unobserved-event", "exec-cancel", "term-failed", "guard-unavailable",
    "guard-deregister-error", "guard-unknown", "exec-without-verdict",
])
def test_finalize_lane_keeps_retryable_stop_proofs_pending(tmp_path, case):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1", project=".")
    mode = "exec" if case in {"exec-cancel", "exec-without-verdict"} else "host"
    state_updates = {"lane_mode": mode, "runner_name": "persistent-runner" if mode == "exec" else None}
    if case != "unobserved-event":
        state_updates["cancel_requested"] = case != "exec-without-verdict"
    if case in {"term-failed", "guard-unavailable", "guard-deregister-error", "guard-unknown"}:
        state_updates.update(cancel_requested=True, stop_signal="sent")
    if case == "term-failed":
        state_updates["stop_signal"] = "failed"
        state_updates["reason"] = "TERM failed: denied"
    if case in {"guard-unavailable", "guard-deregister-error", "guard-unknown"}:
        guard_present = None if case == "guard-unknown" else True
        state_updates["guard"] = {"present": guard_present}
    worker._save_state(**state_updates)
    event = {"event": "lane-verdict", "lane": "r0-r1"}
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: [event] if case == "unobserved-event" else []
    worker.event_cursor = 0
    if case == "guard-deregister-error":
        worker.thrashguard_client = type(
            "Guard", (), {"deregister": lambda *_args: (_ for _ in ()).throw(RuntimeError("guard unavailable"))},
        )()
    waits = []

    def wait_twice(_seconds):
        waits.append(1)
        if len(waits) == 2:
            raise StopRetry("retry requested")

    worker.waiter = wait_twice
    worker._ensure_scope_is_only_worker = lambda: pytest.fail("stop proof must defer before teardown")
    try:
        with pytest.raises(StopRetry, match="retry requested"):
            worker._finalize_lane(0)
        assert waits == [1, 1]
        if case == "unobserved-event":
            assert worker._state()["state"] == "running"
        else:
            assert worker._state()["state"] == "stopping"
            assert worker._state()["retry_required"] is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finalize_lane_records_invalid_request_sha_and_retries(tmp_path):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=None, lane="r0-r1", project=".")
    worker._save_state(lane_mode="host", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker._validate_run_gate_after_run = lambda: None
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("invalid sha deferred"))
    try:
        with pytest.raises(StopRetry, match="invalid sha deferred"):
            worker._finalize_lane(0)
        assert "request sha is invalid" in worker._state()["reason"]
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure", ["admission", "oserror"])
def test_finalize_lane_retries_after_terminal_proof_or_collection_failure(tmp_path, failure):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request.update(sha=SHA, lane="r0-r1", project=".")
    worker._save_state(lane_mode="host", runner_name=None)
    worker._follow_lane_events = lambda **_kwargs: None
    worker._read_events = lambda **_kwargs: []
    worker._validate_run_gate_after_run = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    worker._bind_container_events = lambda *_args, **_kwargs: []
    if failure == "admission":
        worker._ensure_scope_is_only_worker = lambda: (_ for _ in ()).throw(
            AdmissionError(ExitCode.IDENTITY_OR_TRANSPORT, "scope proof lost"),
        )
        worker._save_state = lambda **_updates: (_ for _ in ()).throw(OSError("state persistence unavailable"))
    else:
        worker._ensure_scope_is_only_worker = lambda: None
        worker.lane_error = "preexisting binding error"

        def fail_collect():
            worker._save_state = lambda **_updates: (_ for _ in ()).throw(
                OSError("state persistence unavailable"),
            )
            raise OSError("store read failed")

        worker._collect = fail_collect

    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("retry after failed state"))
    try:
        with pytest.raises(StopRetry, match="retry after failed state"):
            worker._finalize_lane(0)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_publish_terminal_retries_when_state_save_fails_after_admission_refusal(tmp_path):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._complete_admission = lambda _terminal: (_ for _ in ()).throw(
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "terminal write refused"),
    )
    worker._save_state = lambda **_updates: (_ for _ in ()).throw(OSError("state write failed"))
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("terminal retry"))
    terminal = {
        "verdict": "ERROR", "exit_code": 3, "lane": "r0-r1", "api": "fleet-host-agent/1",
        "collected_at": "2026-11-27T00:00:00Z", "result_sha256": "a" * 64, "result_size": 12,
    }
    try:
        with pytest.raises(StopRetry, match="terminal retry"):
            worker._publish_terminal(terminal, final_state="failed", reason="test")
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_finish_unstarted_resumes_pending_record_and_removes_checkout(tmp_path):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request_digest = "d" * 64
    terminal = {
        "verdict": "NOT_RUN", "exit_code": int(ExitCode.PREREQUISITE_MISSING),
        "lane": "r0-r1", "api": "fleet-host-agent/1", "collected_at": "2026-11-27T00:00:00Z",
        "result_sha256": "a" * 64, "result_size": 12,
    }
    worker._persist_pending_terminal(terminal)
    worker._ensure_scope_is_only_worker = lambda: None
    worker._ensure_job_containers_stopped = lambda **_kwargs: None
    removed = []
    worker._remove_checkout = lambda: removed.append(worker.checkout_rel)
    published = []
    worker._publish_terminal = lambda value, **kwargs: published.append((dict(value), kwargs))
    try:
        assert worker._finish_unstarted(
            int(ExitCode.PREREQUISITE_MISSING), "missing optional image",
        ) == int(ExitCode.PREREQUISITE_MISSING)
        assert removed == [worker.checkout_rel]
        assert published[0][0] == terminal
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure", ["admission", "oserror"])
def test_finish_unstarted_keeps_charge_when_teardown_needs_retry(tmp_path, failure):
    class StopRetry(RuntimeError):
        pass

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker.request_digest = "d" * 64
    worker._ensure_scope_is_only_worker = lambda: None
    exc = (
        AdmissionError(ExitCode.QUEUED_WITHDRAWN, "container query unavailable")
        if failure == "admission" else OSError("checkout removal unavailable")
    )
    def fail_teardown(**_kwargs):
        worker._save_state = lambda **_updates: (_ for _ in ()).throw(OSError("state write unavailable"))
        raise exc

    worker._ensure_job_containers_stopped = fail_teardown
    published = []
    worker._publish_terminal = lambda *_args, **_kwargs: published.append("released")
    worker.waiter = lambda _seconds: (_ for _ in ()).throw(StopRetry("pre-lane retry"))
    try:
        with pytest.raises(StopRetry, match="pre-lane retry"):
            worker._finish_unstarted(int(ExitCode.REFUSAL), "pre-lane failure")
        assert published == []
        assert not (worker.job_dir / "result.json").exists()
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


@pytest.mark.parametrize("failure,expected", [
    (AdmissionError(ExitCode.REFUSAL, "request rejected"), int(ExitCode.REFUSAL)),
    (RuntimeError("unexpected worker error"), int(ExitCode.RUNNER_FAILURE)),
])
def test_worker_run_uses_closed_refusal_when_durable_state_cannot_be_read(tmp_path, failure, expected):
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: (_ for _ in ()).throw(failure)
    worker._state = lambda: (_ for _ in ()).throw(AdmissionError(ExitCode.QUEUED_WITHDRAWN, "state unreadable"))
    worker._finish_unstarted = lambda exit_code, _reason: int(exit_code)
    assert worker.run() == expected


def test_seed_extract_rejects_a_negative_member_size(tmp_path, monkeypatch):
    root = tmp_path / "seed-root"
    root.mkdir()
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    body = b"archive descriptor"
    input_fd = _pipe_with(body)

    class _Member:
        name = "store/value"
        size = -1

        def isdir(self):
            return False

        def isfile(self):
            return True

    class _Archive:
        def __init__(self):
            self.done = False

        def next(self):
            if self.done:
                return None
            self.done = True
            return _Member()

        def close(self):
            pass

    monkeypatch.setattr(executor_worker_module.tarfile, "open", lambda **_kwargs: _Archive())
    try:
        with pytest.raises(ValueError, match="invalid-size"):
            _extract_seed(
                root_fd, input_fd, "store", hashlib.sha256(body).hexdigest(), len(body), 128,
            )
    finally:
        os.close(input_fd)
        os.close(root_fd)


def test_run_lane_continues_waiting_after_cancel_stop_refusal(tmp_path):
    class _Process:
        pid = 5202

        def __init__(self):
            self.statuses = [None, 0]

        def poll(self):
            return self.statuses.pop(0)

    process = _Process()

    class _Commands:
        def start(self, *_args, **_kwargs):
            worker._save_state(cancel_requested=True, cancel_reason="cancel requested")
            return process

    request = _submit()
    request.update(project=".", lane="r0-r1", repo="vbpub")
    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path, _Commands(), request=request)
    worker._helper = lambda *_args, **_kwargs: CommandResult(0)
    worker._environment = lambda: {"PATH": "/usr/bin"}
    worker._follow_lane_events = lambda **_kwargs: None
    stop_attempts = []

    def refuse_stop(_process):
        stop_attempts.append(1)
        raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "guard changed during cancel")

    worker._request_worker_stop = refuse_stop
    os.close(worker.project_fd)
    worker.project_fd = -1
    try:
        assert worker._run_lane("run-gate", "host", {"runner_name": None}, None) == 0
        assert stop_attempts == [1]
        assert worker._state()["lane_process_status"] == 0
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


_FDS3_CID = "7" * 64
_FDS3_EPHEMERAL_CONFIG = (
    "[lanes.r0-r1]\nenvironment = 'tester'\n\n"
    "[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n"
)
_FDS3_EXEC_CONFIG = (
    "[lanes.r0-r1]\nenvironment = 'tester'\n\n"
    "[environments.tester]\nmode = 'exec'\ncontainer_name = 'persistent-runner'\n"
)


class _StopRetry(BaseException):
    """Abort the finalizer once a negative case has recorded its own attempt."""


class _FinalizeDocker:
    """Append every Docker call the finalizer makes, in order, to one shared log."""

    def __init__(self, log, *, present=True, running=False, label_job=None, mount_source=None,
                 rm_error=False, query_always_empty=False):
        self.log = log
        self.worker = None
        self.present = present
        self.running = running
        self.label_job = label_job
        self.mount_source = mount_source
        self.rm_error = rm_error
        self.query_always_empty = query_always_empty

    def inspect(self, target):
        self.log.append(("inspect", target))
        if not self.present:
            return None
        source = self.mount_source if self.mount_source is not None else str(
            self.worker.repo_root / self.worker.checkout_rel
        )
        job = self.worker.job_id if self.label_job is None else self.label_job
        return {
            "Id": _FDS3_CID,
            "Name": "/persistent-runner",
            "State": {"Running": self.running},
            "Mounts": [{"Type": "bind", "Source": source, "Destination": "/workspace"}],
            "Config": {"Labels": {
                "run-gate.repo": "vbpub",
                "run-gate.project": ".",
                "run-gate.lane": "r0-r1",
                "run-gate.commit": SHA,
                "run-gate.name-schema": "2",
                "run-gate.started": "2026-11-27T00:00:00Z",
                "run-gate.job": job,
            }},
        }

    def job_containers(self, job_id):
        assert job_id == self.worker.job_id
        self.log.append(("ps",))
        if self.query_always_empty or not self.present:
            return ()
        return (_FDS3_CID,)

    def remove_stopped(self, target):
        self.log.append(("rm", target))
        if self.rm_error:
            raise AdmissionError(
                ExitCode.QUEUED_WITHDRAWN, "Docker could not remove stopped container",
            )
        self.present = False


def _finalize_scenario(tmp_path, *, retain, mode="ephemeral", present=True, running=False,
                       label_job=None, mount_source=None, rm_error=False,
                       query_always_empty=False, stop_on_wait=False):
    log = []
    docker = _FinalizeDocker(
        log, present=present, running=running, label_job=label_job,
        mount_source=mount_source, rm_error=rm_error, query_always_empty=query_always_empty,
    )
    worker, _runner, job_dir, checkout = _ready_worker(tmp_path, docker=docker)
    docker.worker = worker
    worker.request.update(sha=SHA, project=".", lane="r0-r1")
    worker.runner_identity = RunnerIdentity("test-runner", os.getuid(), os.getgid(), (os.getgid(),))
    (checkout / "run-gate.toml").write_text(
        _FDS3_EXEC_CONFIG if mode == "exec" else _FDS3_EPHEMERAL_CONFIG, encoding="utf-8",
    )
    worker._save_state(
        lane_mode=mode, runner_name="persistent-runner" if mode == "exec" else None,
        checkout={"ready": True, "sha": SHA},
    )
    (job_dir / "job.log").write_text(
        f"2026-11-27T00:00:00Z checkout {worker.repo_root / worker.checkout_rel} at {SHA}\n",
        encoding="utf-8",
    )
    (job_dir / "lane.log").write_text(
        "run-gate: lane 'r0-r1' verdict PASS; exit_code 0\n", encoding="utf-8",
    )
    event_dir = worker.repo_root.parent / ".fleetd-events" / "vbpub"
    event_dir.mkdir(parents=True)
    event_path = event_dir / f"{worker.job_id}.jsonl"
    event_path.write_text(
        json.dumps({
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-started",
            "lane": "r0-r1", "container_id": _FDS3_CID, "image_id": None,
            "adopted": False, "retain": retain,
        }) + "\n" + json.dumps({
            "api": "fleet-host-agent/1", "job_id": worker.job_id, "event": "lane-verdict",
            "lane": "r0-r1", "verdict": "PASS", "exit_code": 0, "lane_exit_code": 0,
        }) + "\n",
        encoding="utf-8",
    )
    event_path.chmod(0o600)
    worker.event_rel = f".fleetd-events/vbpub/{worker.job_id}.jsonl"
    worker.scope_process_reader = lambda _unit: log.append(("scope",)) or (os.getpid(),)

    def collect():
        log.append(("collect",))
        return worker._save_state(collection={"collected_at": "2026-11-27T00:00:00Z"})

    def helper(name, *_args, **_kwargs):
        log.append(("helper", name))
        return CommandResult(0, b"", b"")

    def waiter(_seconds):
        log.append(("wait",))
        if stop_on_wait:
            raise _StopRetry()

    worker._collect = collect
    worker._helper = helper
    worker._complete_admission = lambda terminal: log.append(("release", terminal["verdict"]))
    worker.waiter = waiter
    return worker, job_dir, checkout, docker, log


def _close_worker_fds(worker):
    for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            os.close(fd)


@pytest.mark.parametrize("verb", ["submit", "status"])
def test_job_reply_projects_the_state_document_a_real_worker_finished(tmp_path, verb):
    from test_agent_verbs import _admit_real_controller_job, _fresh_service

    worker_root = tmp_path / "worker"
    worker_root.mkdir()
    worker, job_dir, _checkout, _docker, _log = _finalize_scenario(worker_root, retain=True)
    try:
        assert worker._finalize_lane(0) == 0
    finally:
        _close_worker_fds(worker)
    written = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    assert written["state"] == "done"
    assert written["lane_event_observations"] and written["container_bindings"] and written["collection"]

    (worker.state_dir / "jobs").chmod(0o700)
    job_dir.chmod(0o700)
    service, identity = _fresh_service(tmp_path, "service")
    service.executor = HostJobExecutor(worker.state_dir, service.policy, policy_path=tmp_path / "agent.toml")
    held = None
    if verb == "submit":
        # The idempotent path, so the reply comes from the real executor state reader.
        service.admission.book.submit = lambda *_args, **_kwargs: AdmissionResult(
            {"schema": "fleet-admission/1", "job_id": worker.job_id}, None, True,
        )
        request = _submit()
    else:
        held = _admit_real_controller_job(service, identity)
        request = {"verb": verb, "job_id": worker.job_id}
    try:
        reply = service.handle(request, identity)
    finally:
        if held is not None:
            held.handle.close()

    copied = (
        "job_id", "state", "cancel_requested", "exit_code", "verdict", "result_sha256", "result_size",
        "lane", "api", "collected_at", "ended_utc",
    )
    assert reply.document == {
        "schema": "fleet-host-agent/1", "agent_version": "1.0.0",
        **{name: written[name] for name in copied},
    }
    assert {"scope", "guard", "checkout", "lane_event_observations", "container_bindings", "collection"} <= (
        set(written) - set(reply.document)
    )


def test_live_worker_removes_a_retained_container_before_releasing_admission(tmp_path):
    worker, job_dir, _checkout, _docker, log = _finalize_scenario(tmp_path, retain=True)
    try:
        assert worker._finalize_lane(0) == 0
        assert log == [
            ("inspect", _FDS3_CID), ("scope",), ("ps",), ("inspect", _FDS3_CID),
            ("collect",), ("inspect", _FDS3_CID), ("rm", _FDS3_CID), ("ps",), ("scope",),
            ("helper", "remove-tree"), ("scope",), ("ps",), ("release", "PASS"),
        ]
        result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "PASS"
        assert result["containers"][0]["status"] == "verified"
        assert result["containers"][0]["id"] == _FDS3_CID
    finally:
        _close_worker_fds(worker)


def test_label_sweep_removes_an_unverified_retained_container_before_releasing_admission(tmp_path):
    worker, job_dir, _checkout, _docker, log = _finalize_scenario(
        tmp_path, retain=True, mount_source="/elsewhere",
    )
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert log == [
            ("inspect", _FDS3_CID), ("scope",), ("ps",), ("inspect", _FDS3_CID),
            ("collect",), ("ps",), ("inspect", _FDS3_CID), ("rm", _FDS3_CID), ("wait",),
            ("ps",), ("scope",), ("helper", "remove-tree"), ("scope",), ("ps",),
            ("release", "ERROR"),
        ]
        result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
        assert result["containers"][0]["status"] == "inspection-error"
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("case", ["rm-fails", "still-running", "foreign-label"])
def test_live_worker_keeps_the_charge_while_a_retained_container_is_not_proven_removed(
    tmp_path, case,
):
    arguments = {
        "rm-fails": {"rm_error": True},
        "still-running": {"running": True},
        "foreign-label": {"label_job": "controller-run-2"},
    }[case]
    worker, job_dir, _checkout, _docker, log = _finalize_scenario(
        tmp_path, retain=True, stop_on_wait=True, **arguments,
    )
    try:
        with pytest.raises(_StopRetry):
            worker._finalize_lane(0)
        if case == "rm-fails":
            assert log == [
                ("inspect", _FDS3_CID), ("scope",), ("ps",), ("inspect", _FDS3_CID),
                ("collect",), ("inspect", _FDS3_CID), ("rm", _FDS3_CID), ("wait",),
            ]
        else:
            assert log == [
                ("inspect", _FDS3_CID), ("scope",), ("ps",), ("inspect", _FDS3_CID),
                ("wait",),
            ]
        assert not (job_dir / "result.json").exists()
        assert not any(entry[0] == "release" for entry in log)
        state = worker._state()
        assert state["state"] == "stopping"
        if case == "rm-fails":
            assert "could not remove" in state["reason"]
            assert (job_dir / "terminal-pending.json").is_file()
        elif case == "still-running":
            assert state["live_containers"] == [_FDS3_CID]
        else:
            assert "does not carry run-gate.job" in state["reason"]
    finally:
        _close_worker_fds(worker)


@pytest.mark.parametrize("retain", [False, True])
def test_container_gone_at_observation_is_error_with_or_without_retain(tmp_path, retain):
    worker, job_dir, _checkout, _docker, log = _finalize_scenario(
        tmp_path, retain=retain, present=False,
    )
    try:
        assert worker._finalize_lane(0) == int(ExitCode.IDENTITY_OR_TRANSPORT)
        assert log == [
            ("inspect", _FDS3_CID), ("scope",), ("ps",), ("collect",), ("ps",),
            ("scope",), ("helper", "remove-tree"), ("scope",), ("ps",),
            ("release", "ERROR"),
        ]
        result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
        assert any("gone at observation" in reason for reason in result["binding"]["reasons"])
    finally:
        _close_worker_fds(worker)


def test_exec_lane_finalization_requests_no_removal(tmp_path):
    worker, job_dir, _checkout, _docker, log = _finalize_scenario(
        tmp_path, retain=False, mode="exec", running=True, query_always_empty=True, stop_on_wait=True,
    )
    try:
        assert worker._finalize_lane(0) == 0
        assert log == [
            ("inspect", _FDS3_CID), ("inspect", "persistent-runner"), ("scope",), ("ps",),
            ("collect",), ("ps",), ("scope",), ("helper", "remove-tree"), ("scope",),
            ("ps",), ("release", "PASS"),
        ]
        assert ("rm", _FDS3_CID) not in log
        result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "PASS"
        assert result["containers"][0]["mode"] == "exec"
        assert result["containers"][0]["status"] == "verified"
    finally:
        _close_worker_fds(worker)


def _default_modes_worker(tmp_path, *, docker=None):
    """A ready worker built WITHOUT the lane-mode keyword, so it runs the production default."""

    policy, _checkout = _policy(tmp_path)
    request = dict(_submit())
    state_dir = tmp_path / "worker-state"
    job_dir = state_dir / "jobs" / request["job_id"]
    job_dir.mkdir(parents=True)
    (job_dir / "start.lock").touch(mode=0o600)
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "start_confirmed": True, "cancel_requested": False,
        "scope": f"fleetd-job-{request['job_id']}.scope",
        "guard": {"present": False, "reason": "thrashguard-absent"},
    }), encoding="utf-8")
    runner = _VersionRunner({})
    worker = HostJobWorker(
        state_dir, policy, request["job_id"], 9,
        user_resolver=lambda name: RunnerIdentity(name, 1001, 1001, (1001,), str(tmp_path)),
        runner_factory=lambda _identity: runner, docker=docker, waiter=lambda _seconds: None,
        run_gate_finder=lambda _name: "/usr/bin/run-gate",
        gate_cgroup_parent="test-gates.slice", gate_unit_loaded=lambda _unit: True,
    )
    worker.request = request
    worker.group = "controller"
    worker.request_digest = "a" * 64
    worker.runner_identity = RunnerIdentity("runner", 1001, 1001, (1001,), str(tmp_path))
    worker.runner = runner
    worker.repo_root = policy.repo_roots[request["repo"]]
    worker.repo_root.mkdir(parents=True, exist_ok=True)
    worker.repo_root_fd = os.open(worker.repo_root, os.O_RDONLY | os.O_DIRECTORY)
    worker.checkout_rel = f".fleetd-worktrees/{request['job_id']}"
    checkout = worker.repo_root / worker.checkout_rel
    checkout.mkdir(parents=True)
    worker.checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    project = request.get("project", ".")
    worker.project_fd = os.dup(worker.checkout_fd) if project == "." else -1
    return worker, runner, job_dir, checkout


def test_default_modes_worker_uses_the_production_lane_mode_default(tmp_path):
    worker, _runner, _job_dir, _checkout = _default_modes_worker(tmp_path)
    try:
        assert worker.allowed_lane_modes == frozenset({"ephemeral"})
    finally:
        _close_worker_fds(worker)


class _LaneModeDocker:
    """Records teardown queries and refuses to inspect any container id."""

    def __init__(self):
        self.calls = []

    def job_containers(self, job_id):
        self.calls.append(("job_containers", job_id))
        return ()

    def inspect(self, target):
        self.calls.append(("inspect", target))
        raise AssertionError(f"no container ids were returned; inspect reached for {target!r}")

    def remove_stopped(self, container_id):
        self.calls.append(("remove_stopped", container_id))
        return None


def _assert_lane_mode_refused(
    tmp_path, *, lane, config_text, expected_code, marker, files=None, request_update=None,
):
    docker = _LaneModeDocker()
    worker, _runner, job_dir, checkout = _default_modes_worker(tmp_path, docker=docker)
    (checkout / "run-gate.toml").write_text(config_text, encoding="utf-8")
    for relative, text in (files or {}).items():
        path = checkout / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    worker.request["lane"] = lane
    worker.request["project"] = "."
    worker.request.update(request_update or {})
    worker.scope_process_reader = lambda _unit: (os.getpid(),)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: None
    worker._check_run_gate = lambda: None
    worker.run_gate_selection = ("run-gate", "25.11.0")
    worker._select_run_gate = lambda: ("run-gate", "25.11.0")
    worker._create_checkout = lambda: None
    worker._collect = lambda: None
    worker._remove_checkout = lambda: None
    worker._run_lane = lambda *_args: pytest.fail("lane runner must not start")
    completions = []
    worker._complete_admission = lambda details: completions.append(dict(details))
    try:
        status = worker.run()
        state = worker._state()
    finally:
        worker.project_fd = worker.checkout_fd = worker.repo_root_fd = -1
    assert status == expected_code
    assert len(completions) == 1
    result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
    assert result["verdict"] == "ERROR"
    assert state["state"] == "failed"
    assert state.get("lane_pid") is None and state.get("lane_may_be_live") is not True
    assert marker in state["reason"]
    assert any(marker in reason for reason in result["binding"]["reasons"])
    assert [call for call in docker.calls if call[0] == "inspect"] == []
    assert all(call[1] != "persistent-runner" for call in docker.calls)


@pytest.mark.parametrize(
    ("lane", "config_text", "expected_code", "marker"),
    [
        (
            "r0-r1",
            "[lanes.r0-r1]\nenvironment = 'host'\n\n[environments.host]\nmode = 'host'\n",
            int(ExitCode.REFUSAL),
            "resolves to mode 'host'",
        ),
        (
            "r0-r1",
            "[lanes.r0-r1]\nenvironment = 'exec'\n\n"
            "[environments.exec]\nmode = 'exec'\ncontainer_name = 'fleet-exec-runner'\n",
            int(ExitCode.REFUSAL),
            "resolves to mode 'exec'",
        ),
        (
            "r0-r1",
            "[lanes.r0-r1]\nenvironment = 'eph'\n"
            "argv = [\"bash\", \"-c\", \"run-gate selftest && run-gate assay-r3\"]\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n",
            int(ExitCode.REFUSAL),
            "invokes run-gate itself",
        ),
        (
            "seq",
            "[lanes.seq]\nkind = 'sequence'\n",
            int(ExitCode.PREREQUISITE_MISSING),
            "has no environment",
        ),
        (
            "r0-r1",
            "[lanes.r0-r1]\nenvironment = 'broken'\n\n[environments.broken]\nimage = 'x:local'\n",
            int(ExitCode.PREREQUISITE_MISSING),
            "no valid mode",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\nassay_command = [\"run-gate\", \"x\"]\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n",
            int(ExitCode.REFUSAL),
            "invokes run-gate itself",
        ),
    ],
    ids=["host", "exec", "nested-run-gate", "no-environment", "no-mode", "nested-run-gate-assay-command"],
)
def test_worker_refuses_a_lane_it_cannot_start_before_runner_start(
    tmp_path, lane, config_text, expected_code, marker,
):
    _assert_lane_mode_refused(
        tmp_path, lane=lane, config_text=config_text, expected_code=expected_code, marker=marker,
    )


def test_worker_main_cannot_widen_the_lane_mode_default(tmp_path, monkeypatch):
    _policy(tmp_path)  # writes a valid enabled agent.toml
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    lock_fd = os.open(state_dir / "admission.lock", os.O_CREAT | os.O_RDWR, 0o600)
    read_fd, write_fd = os.pipe()
    seen = []

    def run(self):
        seen.append(self.allowed_lane_modes)
        return 0

    monkeypatch.setattr(executor_worker_module.HostJobWorker, "run", run)
    try:
        status = worker_main([
            "worker", "--state-dir", str(state_dir), "--policy", str(tmp_path / "agent.toml"),
            "--job-id", "controller-run-1", "--lock-fd", str(lock_fd), "--handshake-fd", str(write_fd),
        ])
        assert os.read(read_fd, 64) == f"{os.getpid()}\n".encode()
        assert status == 0
        assert seen == [frozenset({"ephemeral"})]
    finally:
        for fd in (lock_fd, read_fd, write_fd):
            try:
                os.close(fd)
            except OSError:
                pass


def test_agent_policy_refuses_an_allowed_lane_modes_key(tmp_path):
    _policy(tmp_path)  # writes a valid enabled agent.toml
    path = tmp_path / "agent.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "max_connections = 4\n",
            'max_connections = 4\nallowed_lane_modes = ["host", "exec", "ephemeral"]\n',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ContractError, match="unknown key.*allowed_lane_modes"):
        load_agent_policy(path)


@pytest.mark.parametrize(
    ("argv", "refused"),
    [
        (["pytest", "tests"], False),
        (["ls", "/tmp/run-gate/lanes"], False),
        (["x", "run-gate-project/run-gate.toml"], False),
        (["run-gate", "r1"], True),
        (["bash", "-c", "true\nrun-gate r1"], True),
        (["/usr/bin/run-gate", "r1"], True),
        (["python3", "run_gate.py", "r1"], True),
        (["python3", "-m", "run_gate", "r1"], True),
        (["python3", "-m", "run_gate_helpers"], False),
        (["python3", "-m", "run_gate.helpers"], True),
    ],
    ids=[
        "pytest", "path-segment", "project-file", "bare", "script-line", "absolute",
        "python-script", "python-module", "python-module-other", "python-submodule",
    ],
)
def test_require_enabled_lane_mode_detects_only_nested_run_gate_invocations(argv, refused):
    worker = executor_worker_module.HostJobWorker.__new__(executor_worker_module.HostJobWorker)
    worker.allowed_lane_modes = executor_worker_module._DEFAULT_LANE_MODES
    if refused:
        with pytest.raises(AdmissionError, match="invokes run-gate itself"):
            worker._require_enabled_lane_mode("r1", {"argv": argv}, "ephemeral")
    else:
        worker._require_enabled_lane_mode("r1", {"argv": argv}, "ephemeral")


@pytest.mark.parametrize(
    ("lane", "config_text", "files", "request_update", "marker"),
    [
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"extra_argv": ["--worktree", "/elsewhere"]},
            "can relocate the config Run-Gate loads",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"extra_argv": ["--workt=/elsewhere"]},
            "can relocate the config Run-Gate loads",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"extra_argv": ["--project", "x"]},
            "can relocate the config Run-Gate loads",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"env": {"LD_PRELOAD": "/x"}},
            "can change the code or git view of Run-Gate",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"env": {"GIT_DIR": "/x"}},
            "can change the code or git view of Run-Gate",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"env": {"PYTHONPATH": "/x"}},
            "can change the code or git view of Run-Gate",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"env": {"HOME": "/x"}},
            "can change the code or git view of Run-Gate",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            {
                "a/b/run-gate.toml":
                    "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
                "a/run-gate.root.toml": "[lanes.elsewhere]\nenvironment = 'eph'\n",
            },
            {"project": "a/b"},
            "not the checkout-root config",
        ),
        (
            "eph",
            "[lanes.other]\nkind = 'sequence'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            {"run-gate.root.toml": "[lanes.eph]\nenvironment = 'eph'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n",
            {
                "run-gate.root.toml":
                    "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            },
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n",
            {"run-gate.root.toml": "[environments.eph]\nmode = 'ephemeral'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "[environments.eph]\nmode = 'ephemeral'\n",
            {"run-gate.root.toml": "[lanes.eph]\nenvironment = 'eph'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'other'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            {"run-gate.root.toml": "[environments.other]\nmode = 'ephemeral'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "lanes = ['x']\n\n[environments.eph]\nmode = 'ephemeral'\n",
            {"run-gate.root.toml": "[lanes.eph]\nenvironment = 'eph'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "eph",
            "environments = 'x'\n\n[lanes.eph]\nenvironment = 'eph'\n",
            {"run-gate.root.toml": "[environments.eph]\nmode = 'ephemeral'\n"},
            None,
            "does not declare the lane and its environment",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n\n"
            "[assay]\ncommand = [\"run-gate\", \"x\"]\n",
            None,
            None,
            "inherits an [assay] command that invokes run-gate",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n",
            {
                "run-gate.root.toml": "[assay]\ncommand = [\"run-gate\", \"x\"]\n",
                "a/b/run-gate.toml":
                    "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
                    "[environments.eph]\nmode = 'ephemeral'\n",
            },
            {"project": "a/b"},
            "inherits an [assay] command that invokes run-gate",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n\n"
            "[assay]\ncommand = 'run-gate x'\n",
            None,
            None,
            "inherits an [assay] command that invokes run-gate",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n",
            {"run-gate.root.toml": "[assay]\ncommand = [\"assay\", \"run\"]\n"},
            None,
            "could inherit an [assay] command from above the checkout",
        ),
        (
            "assay",
            "[lanes.assay]\nkind = 'assay'\nenvironment = 'eph'\n\n"
            "[environments.eph]\nmode = 'ephemeral'\n\n[assay]\n",
            None,
            None,
            "could inherit an [assay] command from above the checkout",
        ),
        (
            "eph",
            "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n",
            None,
            {"env": {"PATH": "/x"}},
            "can change the code or git view of Run-Gate",
        ),
    ],
    ids=[
        "worktree", "worktree-abbreviated", "project-flag", "ld-preload", "git-dir", "pythonpath", "home",
        "intermediate-root-config", "project-dot-lane-in-root",
        "project-dot-lane-declared-environment-in-root-too", "project-dot-environment-in-root",
        "project-dot-lanes-in-root", "project-dot-lane-environment-not-declared",
        "project-dot-lanes-not-mapping", "project-dot-environments-not-mapping",
        "inherited-assay-command", "inherited-root-assay-command", "inherited-assay-string-command",
        "project-dot-assay-command-from-above", "project-dot-assay-table-without-command", "path",
    ],
)
def test_worker_refuses_a_request_or_layout_run_gate_could_resolve_elsewhere(
    tmp_path, lane, config_text, files, request_update, marker,
):
    _assert_lane_mode_refused(
        tmp_path, lane=lane, config_text=config_text, expected_code=int(ExitCode.REFUSAL),
        marker=marker, files=files, request_update=request_update,
    )


@pytest.mark.parametrize(
    ("project", "lane", "files", "request_update", "modes"),
    [
        ("a/b", {}, {}, {"extra_argv": ["--workers", "3"]}, None),
        ("a/b", {}, {}, {"extra_argv": ["--base", "x"]}, None),
        ("a/b", {}, {}, {"extra_argv": ["--"]}, None),
        ("a/b", {}, {}, {"env": {"RUN_GATE_HOST_IMAGE": "x"}}, None),
        ("a/b", {}, {"run-gate.root.toml": "[assay]\ncommand = ['assay', 'run']\n"}, None, None),
        (
            "a/b", {"kind": "assay"}, {"run-gate.root.toml": "[assay]\ncommand = ['assay', 'run']\n"},
            None, None,
        ),
        (
            "a/b", {"kind": "assay"}, {"run-gate.root.toml": "[assay]\ncommand = 'assay run'\n"},
            None, None,
        ),
        (
            "a/b", {"kind": "assay"}, {}, None, None),
        (
            "a/b", {"kind": "assay"}, {"a/b/run-gate.toml": "[assay]\n"}, None, None),
        (
            "a/b", {"kind": "assay"}, {"a/b/run-gate.toml": "[assay]\ncommand = ['assay', 'run']\n"},
            None, None,
        ),
        (
            "a/b", {"kind": "assay"},
            {"run-gate.root.toml": "[assay]\ncommand = ['assay', 'run']\n", "a/b/run-gate.toml": "assay = 'x'\n"},
            None, None,
        ),
        (
            ".", {"environment": "eph"},
            {"run-gate.toml": "[lanes.eph]\nenvironment = 'eph'\n\n[environments.eph]\nmode = 'ephemeral'\n"},
            None, None),
        (
            ".", {"kind": "assay", "environment": "eph"},
            {
                "run-gate.toml":
                    "[lanes.eph]\nkind = 'assay'\nenvironment = 'eph'\n\n"
                    "[environments.eph]\nmode = 'ephemeral'\n\n"
                    "[assay]\ncommand = ['assay', 'run']\n",
            },
            None, None,
        ),
        (
            ".", {"kind": "assay", "environment": "eph", "assay_command": ["assay", "run"]},
            {
                "run-gate.toml":
                    "[lanes.eph]\nkind = 'assay'\nenvironment = 'eph'\nassay_command = ['assay', 'run']\n\n"
                    "[environments.eph]\nmode = 'ephemeral'\n",
            },
            None, None,
        ),
        (
            "a/b", {"kind": "assay"}, {"a/b/run-gate.toml": "[assay]\ncommand = 'assay run'\n"},
            None, None,
        ),
        ("a/b", {}, {}, {"extra_argv": "--worktree /x"}, None),
        ("a/b", {}, {}, {"env": "not-a-mapping"}, None),
        ("a/b", {"kind": "assay", "assay_command": ["assay", "run"]}, {}, None, None),
        ("a/b", {}, {}, {"extra_argv": ["--worktree", "/x"]}, frozenset({"host", "exec", "ephemeral"})),
    ],
    ids=[
        "workers", "base", "separator", "host-image-env", "root-config-without-assay-lane",
        "inherited-assay-argv", "inherited-assay-string", "no-assay-table", "empty-assay-table",
        "project-assay-table", "non-mapping-assay-table", "project-dot-declared",
        "project-dot-assay-table-command", "project-dot-own-assay-command",
        "project-assay-string", "non-list-extra-argv", "non-mapping-env",
        "own-assay-command", "all-modes-enabled",
    ],
)
def test_require_checkout_resolution_accepts_unhostile_requests(
    tmp_path, project, lane, files, request_update, modes,
):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    for relative, text in files.items():
        path = checkout / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    worker = executor_worker_module.HostJobWorker.__new__(executor_worker_module.HostJobWorker)
    worker.allowed_lane_modes = modes or executor_worker_module._DEFAULT_LANE_MODES
    worker.request = {"project": project, **(request_update or {})}
    checkout_fd = os.open(checkout, os.O_RDONLY | os.O_DIRECTORY)
    worker.checkout_fd = checkout_fd
    try:
        worker._require_checkout_resolution(project, "eph", dict(lane))
    finally:
        os.close(checkout_fd)


def test_require_enabled_lane_mode_skips_the_scan_when_every_mode_is_enabled():
    worker = executor_worker_module.HostJobWorker.__new__(executor_worker_module.HostJobWorker)
    worker.allowed_lane_modes = frozenset({"host", "exec", "ephemeral"})
    worker._require_enabled_lane_mode("r0-r1", {"argv": ["run-gate", "r1"]}, "host")


@pytest.mark.parametrize(
    ("modes", "mode"),
    [
        (frozenset({"ephemeral"}), "ephemeral"),
        (frozenset({"host", "exec", "ephemeral"}), "host"),
    ],
    ids=["default-modes", "all-modes-enabled"],
)
def test_worker_refuses_a_double_dash_in_extra_argv_before_the_lane_starts(tmp_path, modes, mode):
    docker = _LaneModeDocker()
    worker, _runner, job_dir, checkout = _default_modes_worker(tmp_path, docker=docker)
    (checkout / "run-gate.toml").write_text(
        f"[lanes.gate]\nenvironment = 'env'\n\n[environments.env]\nmode = '{mode}'\nimage = 'x:local'\n",
        encoding="utf-8",
    )
    worker.allowed_lane_modes = modes
    worker.request.update(lane="gate", project=".", base=None, extra_argv=["--"])
    worker.scope_process_reader = lambda _unit: (os.getpid(),)
    worker._await_scope_confirmation = lambda: True
    worker._read_request = lambda: None
    worker._check_run_gate = lambda: None
    worker.run_gate_selection = ("run-gate", "25.11.0")
    worker._create_checkout = lambda: None
    worker._collect = lambda: None
    worker._remove_checkout = lambda: None
    # A worker that accepts the request goes on to these and reports status 0.
    started = []
    worker._wait_for_psi = lambda: None
    worker._seed_stores = lambda: None
    worker._memory_admission = lambda: None
    worker._run_lane = lambda *args: started.append(args) or 0
    worker._finalize_lane_with_retry = lambda status: status
    completions = []
    worker._complete_admission = lambda details: completions.append(dict(details))
    try:
        status = worker.run()
        state = worker._state()
    finally:
        worker.project_fd = worker.checkout_fd = worker.repo_root_fd = -1

    assert status == int(ExitCode.REFUSAL)
    assert started == []
    assert len(completions) == 1
    result = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
    assert result["verdict"] == "ERROR"
    assert state["state"] == "failed"
    assert state.get("lane_pid") is None and state.get("lane_may_be_live") is not True
    assert "extra_argv may not contain '--'" in state["reason"]
    assert [call for call in docker.calls if call[0] == "inspect"] == []


def _runner_query_failure(cause):
    """An AdmissionError raised `from` a runner failure, as SubprocessRunnerCommands.run does."""

    failure = AdmissionError(ExitCode.QUEUED_WITHDRAWN, f"runner query failed: {cause}")
    failure.__cause__ = cause
    return failure


@pytest.mark.parametrize("cause", [
    OSError("executable disappeared"),
    subprocess.TimeoutExpired(["run-gate", "--version"], 5),
    DockerInspectionError("Docker inspect exceeded query_timeout_s"),
])
def test_run_gate_selection_falls_back_when_the_version_query_raises_an_admission_error(tmp_path, cause):
    from fleetd.executor_worker import _RG_FALLBACK

    runner = _VersionRunner({
        "/usr/bin/run-gate": _runner_query_failure(cause),
        _RG_FALLBACK: CommandResult(0, b"run-gate 25.11.0\n"),
    })
    worker = _worker(tmp_path, runner)
    try:
        assert worker._select_run_gate() == (_RG_FALLBACK, "25.11.0")
        assert [call[0] for call in runner.calls] == ["/usr/bin/run-gate", _RG_FALLBACK]
    finally:
        os.close(worker.repo_root_fd)


def test_run_gate_selection_reports_prerequisite_missing_when_every_query_fails_that_way(tmp_path):
    from fleetd.executor_worker import _RG_FALLBACK

    runner = _VersionRunner({
        "/usr/bin/run-gate": _runner_query_failure(OSError("first executable disappeared")),
        _RG_FALLBACK: _runner_query_failure(DockerInspectionError("fallback query timed out")),
    })
    worker = _worker(tmp_path, runner)
    try:
        with pytest.raises(AdmissionError, match="no usable run-gate") as raised:
            worker._select_run_gate()
        assert raised.value.exit_code == ExitCode.PREREQUISITE_MISSING
        assert [call[0] for call in runner.calls] == ["/usr/bin/run-gate", _RG_FALLBACK]
        assert "runner query failed: first executable disappeared" in raised.value.reason
    finally:
        os.close(worker.repo_root_fd)


@pytest.mark.parametrize("cause", [None, ValueError("not a version")])
def test_run_gate_selection_reraises_an_admission_error_without_a_query_cause(tmp_path, cause):
    from fleetd.executor_worker import _RG_FALLBACK

    failure = AdmissionError(ExitCode.REFUSAL, "agent.toml refused the query environment")
    if cause is not None:
        failure.__cause__ = cause
    runner = _VersionRunner({
        "/usr/bin/run-gate": failure,
        _RG_FALLBACK: CommandResult(0, b"run-gate 25.11.0\n"),
    })
    worker = _worker(tmp_path, runner)
    try:
        with pytest.raises(AdmissionError) as raised:
            worker._select_run_gate()
        assert raised.value is failure
        assert raised.value.exit_code == ExitCode.REFUSAL
        assert runner.calls == [["/usr/bin/run-gate", "--version"]]
    finally:
        os.close(worker.repo_root_fd)


def test_run_gate_selection_falls_back_through_the_real_subprocess_runner(tmp_path):
    from fleetd.executor_worker import _RG_FALLBACK

    bounded_calls = []

    def bounded(argv, timeout_s, **kwargs):
        bounded_calls.append(list(argv))
        if argv[0] == "/usr/bin/run-gate":
            raise DockerInspectionError("Docker inspect exceeded query_timeout_s")
        if list(argv[1:]) == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, b"run-gate 25.11.0\n", b"")
        return subprocess.CompletedProcess(
            argv, 2, b"",
            b"run-gate: --retain-lane-container requires --event-file and --job-id\n",
        )

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1002, (1002,)), bounded_runner=bounded,
    )
    worker = _worker(tmp_path, runner)
    worker.run_gate_finder = lambda _name: "/usr/bin/run-gate"
    try:
        assert worker._select_run_gate() == (_RG_FALLBACK, "25.11.0")
        assert bounded_calls == [
            ["/usr/bin/run-gate", "--version"], [_RG_FALLBACK, "--version"],
            [_RG_FALLBACK, "--retain-lane-container"],
        ]
    finally:
        os.close(worker.repo_root_fd)


def test_run_gate_selection_reports_prerequisite_missing_through_the_real_subprocess_runner(tmp_path):
    from fleetd.executor_worker import _RG_FALLBACK

    bounded_calls = []

    def bounded(argv, timeout_s, **kwargs):
        bounded_calls.append((list(argv), timeout_s))
        raise DockerInspectionError("Docker inspect exceeded query_timeout_s")

    runner = SubprocessRunnerCommands(
        RunnerIdentity("runner", 1001, 1002, (1002,)), bounded_runner=bounded,
    )
    worker = _worker(tmp_path, runner)
    worker.run_gate_finder = lambda _name: "/usr/bin/run-gate"
    worker._require_retain_probe = lambda _binary: pytest.fail("a rejected query must probe nothing")
    try:
        with pytest.raises(AdmissionError, match="no usable run-gate") as raised:
            worker._select_run_gate()
        assert raised.value.exit_code == ExitCode.PREREQUISITE_MISSING
        assert [call[0] for call in bounded_calls] == [
            ["/usr/bin/run-gate", "--version"], [_RG_FALLBACK, "--version"],
        ]
        assert "/usr/bin/run-gate" in raised.value.reason and _RG_FALLBACK in raised.value.reason
    finally:
        os.close(worker.repo_root_fd)


_OPS_IDENTITIES = '''[[identities]]
transport = "peer"
principal = "ops"
group = "ops"
uid = 1000
gid = 100
'''

_QUEUE_LEVELS = ("merge-gate", "dev", "gate", "campaign")
_RG2 = "/usr/bin/run-gate"


def _ops_capacity(identity):
    base = _capacity()
    return dataclasses.replace(base, policy=dataclasses.replace(
        base.policy, priority_classes_by_principal=Fact.known({identity.group: _QUEUE_LEVELS}),
    ))


def _seed_commit(tmp_path, *, lane="r0-r1", lane_body=None):
    """A seed repository whose only content is the host-mode Run-Gate lane (FD-105)."""

    source = tmp_path / "seed-source"
    source.mkdir()
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(source)], check=True)
    body = "environment = 'host'\n" if lane_body is None else lane_body
    (source / "run-gate.toml").write_text(
        f"[lanes.{lane}]\n{body}\n[environments.host]\nmode = 'host'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(source), "add", "run-gate.toml"], check=True)
    subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--quiet", "-m", "seed",
    ], check=True)
    return subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()


def _admitted_lane_job(
    tmp_path, *, verdict="PASS", events=True, kind="lane", lane_body=None, base=None, cancel=False,
    start_requested=True, waiter_hook=None, lane_started=None, docker=None,
    gate_cgroup_parent=None, gate_unit_loaded=None, default_lane_modes=False,
    policy_edit=None, run_observer=None, thrashguard_client=None,
    process_factory=None, process_signals=None, lane_preamble=None,
):
    """A really admitted lane job whose real job lock the worker holds (FD-105)."""

    policy, _checkout = _policy(tmp_path, identities=_OPS_IDENTITIES)
    if policy_edit is not None:
        policy = policy_edit(policy)
    identity = policy.resolve_peer(1000, 100)
    sha = _seed_commit(tmp_path, lane_body=lane_body)
    request = dict(_submit())
    request["job_id"] = f"{identity.group}-fd105-run-1"
    request["sha"] = sha
    request["kind"] = kind
    request["base"] = base
    state_dir = tmp_path / "worker-state"
    agent = AgentAdmission(state_dir, policy, lambda: {})
    admitted = agent.book.submit(
        agent.request_model(request), authenticated_group=identity.group,
        capacity_provider=lambda: _ops_capacity(identity), legacy_jobs_provider=lambda: (), wait_s=0,
    )
    assert admitted.handle is not None and admitted.handle.live
    if start_requested:
        agent.book.mark_start_requested(admitted.handle)
    job_dir = state_dir / "jobs" / request["job_id"]
    job_dir.mkdir(parents=True, mode=0o700)
    job_dir.parent.chmod(0o700)
    job_dir.chmod(0o700)
    (job_dir / "start.lock").touch(mode=0o600)
    (job_dir / "request.json").write_text(json.dumps({
        "schema": "fleet-host-job-request/1", "group": identity.group,
        "digest": agent.request_model(request).digest(), "request": request,
    }), encoding="utf-8")
    (job_dir / "state.json").write_text(json.dumps({
        "schema": "fleet-host-job-state/1", "job_id": request["job_id"],
        "state": "running", "start_confirmed": True, "cancel_requested": cancel,
        "scope": f"fleetd-job-{request['job_id']}.scope",
        "guard": {"present": False, "reason": "thrashguard-absent"},
    }), encoding="utf-8")
    host_seed = policy.repo_roots["vbpub"] / sha
    shutil.copytree(tmp_path / "seed-source", host_seed)
    waits = []
    stuck = []
    settled = threading.Event()
    calls = []

    class _Runner:
        def __init__(self):
            self.artifact_attempts = 0

        def run(self, argv, *, cwd_fd, env, timeout=None):
            if argv[0] == _RG2:
                if argv[1:] == ["--retain-lane-container"]:
                    return _RETAIN_PROBE
                return CommandResult(0, b"run-gate 25.11.0\n", b"")
            if argv[0] == "git":
                answer = subprocess.run(argv, capture_output=True, check=False)
                return CommandResult(answer.returncode, answer.stdout, answer.stderr)
            if len(argv) > 6 and argv[1:4] == ["-I", "-P", "-c"]:
                return _helper(argv, cwd_fd)
            return CommandResult(127, b"", b"unhandled fake runner command")

        def run_with_input(self, argv, *, cwd_fd, env, source_fd, timeout=None):
            return CommandResult(127, b"", b"unexpected input stream")

        def run_to_fd(self, argv, *, cwd_fd, env, output_fd):
            mode = next(value for value in argv if value in {"archive-artifacts", "archive-store"})
            if mode == "archive-artifacts":
                self.artifact_attempts += 1
                if self.artifact_attempts == 1:
                    return CommandResult(1, b"", b"transient archive helper failure")
            return _helper(argv, cwd_fd)

        def start(self, argv, *, cwd_fd, env, output_fd):
            self.start_env = dict(env)
            event_path = Path(argv[argv.index("--event-file") + 1])
            code = 0 if verdict == "PASS" else 2
            documents = []
            if lane_started is not None:
                documents.append({
                    "api": "fleet-host-agent/1", "job_id": request["job_id"],
                    "event": "lane-started", "lane": request["lane"],
                    "container_id": lane_started, "image_id": None,
                    "adopted": False, "retain": True,
                })
            if events:
                documents.append({
                    "api": "fleet-host-agent/1", "job_id": request["job_id"],
                    "event": "lane-verdict", "lane": request["lane"],
                    "verdict": verdict, "exit_code": code, "lane_exit_code": code,
                })
            if documents:
                event_path.write_text(
                    "".join(json.dumps(document) + "\n" for document in documents),
                    encoding="utf-8",
                )
            lane_output = (lane_preamble or "") + (
                f"run-gate: lane '{request['lane']}' verdict {verdict}; exit_code {code}; log lane.log\n"
            )
            if process_factory is not None:
                # The factory owns the lane's stdout pipe, so the worker's own
                # lane-log drain and ceiling apply to it (FD-129 F3).
                return process_factory(lane_output)
            os.write(output_fd, lane_output.encode())
            return _Process(code)

    def _helper(argv, cwd_fd):
        helper_args = argv[6:]
        saved = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        stdout, stderr = io.StringIO(), io.StringIO()
        try:
            os.fchdir(cwd_fd)
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = worker_main(helper_args)
        finally:
            os.fchdir(saved)
            os.close(saved)
        return CommandResult(status, stdout.getvalue().encode(), stderr.getvalue().encode())

    class _Process:
        pid = 734

        def __init__(self, status):
            self.status = status

        def poll(self):
            return self.status

        def wait(self):
            return self.status

    class _Docker:
        def job_containers(self, _job_id):
            return ()

        def inspect(self, _target):
            return None

        def remove_stopped(self, _container_id):
            return None

    class _Signals:
        def terminate_group(self, pid):
            pytest.fail("a job whose lane never starts must not signal a process group")


    def waiter(duration):
        waits.append(duration)
        calls.append(duration)
        if waiter_hook is not None:
            waiter_hook(len(calls), job_dir)
        if len(calls) == 200:
            stuck.append(_reason(state_dir / "jobs" / request["job_id"]))
            settled.set()
            threading.Event().wait()

    lock_fd = os.dup(admitted.handle.fileno())
    admitted.handle.handoff()
    runner = _Runner()
    # The event file is written by the runner-user child in production, so this
    # process's own identity is the identity the fake runner's writes carry.
    runner_identity = RunnerIdentity("tester", os.getuid(), os.getgid(), (os.getgid(),), str(tmp_path))
    worker = HostJobWorker(
        state_dir, policy, request["job_id"], lock_fd,
        user_resolver=lambda _name: runner_identity,
        runner_factory=lambda _identity: runner,
        docker=docker if docker is not None else _Docker(),
        gate_cgroup_parent=gate_cgroup_parent, gate_unit_loaded=gate_unit_loaded,
        pressure_reader=lambda _path: (
            "some avg10=0.00 avg60=0.00 total=0\nfull avg10=0.00 avg60=0.00 total=0\n"
        ),
        waiter=waiter,
        run_gate_finder=lambda _name: _RG2,
        scope_process_reader=lambda _unit: (os.getpid(),),
        process_signals=process_signals if process_signals is not None else _Signals(),
        thrashguard_client=thrashguard_client,
        allowed_lane_modes=(
            executor_worker_module._DEFAULT_LANE_MODES if default_lane_modes
            else frozenset({"host", "exec", "ephemeral"})
        ),
    )
    if run_observer is not None:
        run_observer(worker)
    outcome = {}

    def drive():
        try:
            outcome["status"] = worker.run()
        except BaseException as exc:  # noqa: BLE001 - the drive helper reports it
            outcome["error"] = exc
        finally:
            settled.set()

    return SimpleNamespace(
        worker=worker, agent=agent, identity=identity, policy=policy, request=request,
        job_dir=job_dir, state_dir=state_dir, book=agent.book, runner=runner, docker=docker,
        thread=threading.Thread(target=drive, daemon=True),
        settled=settled, stuck=stuck, waits=waits, outcome=outcome,
    )


def _reason(job_dir):
    try:
        state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state.get("reason")


def _close_chains(context):
    worker = context.worker
    for fd in (worker.lock_fd, worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass


def _diagnosis(context):
    """Every durable record the test can read, for an assertion message."""

    parts = [f"outcome={context.outcome!r}"]
    for name in ("state.json", "result-pending.json", "result.json", "job.log", "lane.log"):
        path = context.job_dir / name
        try:
            parts.append(f"{name}={path.read_text(encoding='utf-8')[-4000:]!r}")
        except OSError as exc:
            parts.append(f"{name}=<{exc}>")
    return " | ".join(parts)


def _terminal_fields(record):
    return set(record) - {
        "schema", "job_id", "group", "digest", "state", "completed_at",
    }


def _assert_completed(context, *, verdict, exit_code, final_state, reasons=None, interrupted=None):
    """The one durable outcome every real-book completion must leave behind (FD-105)."""

    job_id = context.request["job_id"]
    context.thread.start()
    assert context.settled.wait(600), "worker.run() never returned or never reached its wait loop"
    assert context.stuck == [], (
        "run() looped instead of completing; the job state reason is: "
        + repr(context.stuck or context.outcome)
    )
    if interrupted is None:
        assert "error" not in context.outcome, context.outcome["error"]
        assert context.outcome["status"] == exit_code, _diagnosis(context)
    else:
        # A non-`Exception` stays a live interrupt: the worker settles the job and
        # re-raises it, it never swallows it (FD-105 L-C).
        assert isinstance(context.outcome.get("error"), interrupted), context.outcome
        if "status" in context.outcome:
            assert context.outcome["status"] == exit_code, _diagnosis(context)
    terminal = context.book.status(job_id, context.identity.group)
    assert terminal["schema"] == "fleet-admission-terminal/1", terminal
    assert terminal["state"] == "completed"
    assert _terminal_fields(terminal) == {
        "verdict", "exit_code", "lane", "api", "collected_at", "result_sha256", "result_size",
    }, sorted(_terminal_fields(terminal))
    assert terminal["verdict"] == verdict and terminal["exit_code"] == exit_code
    assert not context.book._record_path(job_id).exists(), "the admitted record (the charge) survived completion"
    status = context.agent.status(job_id, context.identity, None)
    assert status["state"] == "completed" and status["verdict"] == verdict
    published = json.loads((context.job_dir / "result.json").read_text(encoding="utf-8"))
    assert published["verdict"] == verdict
    binding = published["binding"]["reasons"]
    assert isinstance(binding, list)
    if reasons is None:
        assert binding == [], binding
    else:
        for reason in reasons:
            assert any(reason in item for item in binding), (reason, binding)
    state = json.loads((context.job_dir / "state.json").read_text(encoding="utf-8"))
    assert state["state"] == final_state and state["verdict"] == verdict
    # The durable state record carries the job state schema only: a publication
    # argument such as `_published` must never leak into it (FD-105 M-A).
    assert "_published" not in state, sorted(state)
    if reasons is not None:
        assert any(reason in str(state.get("reason") or "") for reason in reasons), state.get("reason")
    return terminal, published, state


def test_a_really_admitted_job_whose_lane_finishes_pass_completes_through_run(tmp_path):
    """FD-105: a really admitted lane job that finishes PASS completes through run()."""

    context = _admitted_lane_job(tmp_path)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
    finally:
        _close_chains(context)


def test_a_really_admitted_job_whose_binding_fails_completes_as_error_with_its_reasons(tmp_path):
    """FD-105: a finished lane whose binding is refused still completes, and keeps its reasons."""

    context = _admitted_lane_job(tmp_path, events=False)
    try:
        _assert_completed(
            context, verdict="ERROR", exit_code=int(ExitCode.IDENTITY_OR_TRANSPORT),
            final_state="failed", reasons=["expected exactly one lane-verdict event"],
        )
    finally:
        _close_chains(context)


def test_a_really_admitted_job_refused_before_the_lane_completes_as_error(tmp_path):
    """FD-105: a pre-lane refusal (a request kind outside the lane executor) completes as ERROR."""

    context = _admitted_lane_job(tmp_path, kind="dev")
    try:
        _terminal, _published, state = _assert_completed(
            context, verdict="ERROR", exit_code=int(ExitCode.REFUSAL), final_state="failed",
            reasons=["kind=dev is outside the C3b-1 lane executor"],
        )
        assert state.get("lane_pid") is None
    finally:
        _close_chains(context)


def test_a_really_admitted_job_that_fails_setup_before_the_lane_completes_as_not_run(tmp_path):
    """FD-105: a setup failure before any lane process completes as NOT_RUN."""

    context = _admitted_lane_job(tmp_path, base="b" * 40)
    try:
        terminal, published, state = _assert_completed(
            context, verdict="NOT_RUN", exit_code=int(ExitCode.CHECKOUT_FAILURE), final_state="failed",
            reasons=["no verified in.bundle upload contains the requested commit"],
        )
        assert terminal["result_size"] > 0 and published["binding"]["status"] != "verified"
        assert state.get("lane_pid") is None and state.get("lane_may_be_live") is not True
    finally:
        _close_chains(context)


def test_a_really_admitted_job_cancelled_before_its_lane_completes_as_cancelled(tmp_path):
    """FD-105: a cancel requested with guard presence false completes as CANCELLED."""

    context = _admitted_lane_job(tmp_path, cancel=True)
    try:
        _assert_completed(
            context, verdict="CANCELLED", exit_code=int(ExitCode.CANCELLED), final_state="cancelled",
            reasons=["cancelled before lane start"],
        )
    finally:
        _close_chains(context)


class _CeilingProcess:
    """A lane still running when its ceiling fires, which then ends on its own (FD-129 F3).

    Its stdout is a real pipe, so the worker's own drain thread applies the lane
    log ceiling to it. `poll` answers `None` until the ceiling has fired, so that
    reason reaches the worker's own stop path, and then the lane ends by itself,
    as a Run-Gate lane whose verdict is already written does.
    """

    pid = 917

    def __init__(self, observed, lane_output):
        self.observed = observed
        self.polls = 0
        read_fd, write_fd = os.pipe()
        os.write(write_fd, lane_output.encode())
        os.close(write_fd)
        self.stdout = os.fdopen(read_fd, "rb", buffering=0)

    def poll(self):
        self.polls += 1
        if self.observed.get("termed") or self.polls > 3:
            # A stop request that reaches `terminate_group` ends the lane there;
            # a refused one leaves it to end on its own.
            self.observed["ended"] = self.polls
            return 0
        return None

    def wait(self):
        return self.poll()


class _CeilingSignals:
    def __init__(self, observed):
        self.observed = observed

    def terminate_group(self, pid):
        self.observed["termed"] = pid


class _CeilingDocker:
    """Only the Docker facts an ephemeral lane's prerequisites need."""

    def image(self, image):
        assert image == "tester:local", image
        return {"Config": {"User": "root"}}

    def check_passwd(self, *_args, **_kwargs):
        pytest.fail("an image whose lane user is root needs no passwd lookup")

    def job_containers(self, _job_id):
        return ()

    def inspect(self, _target):
        return None

    def remove_stopped(self, _container_id):
        return None


class _GuardRecorder:
    """A thrashguard client stand-in that records every call it receives."""

    def __init__(self, observed):
        self.observed = observed

    def deregister(self, job_id):
        self.observed.setdefault("deregisters", []).append(job_id)


def _ceiling_stopped_lane_job(tmp_path, *, ceiling, guard_present, observed, thrashguard_client=None):
    """A really admitted ephemeral lane job whose only stop request is a ceiling.

    No cancel is ever recorded: the worker's own `_check_lane_log_limit` reaches
    `_request_worker_stop`, which is also where a cancel's guard deferral lives.
    The default `thrashguard_client` is the production wiring (`None`): the
    worker's own `Main` builds `HostJobWorker` without a client
    (`executor_worker.py:4731`), so a deregister request exists only for a
    presence-true job that a test wires one into.
    """

    observed.setdefault("stops", [])
    observed.setdefault("deregisters", [])

    def policy_edit(policy):
        # The two checkout ceilings are a bound on the checkout, never a stop
        # request: a generous pair leaves the lane-log ceiling as the only one.
        return dataclasses.replace(
            policy, lane_log_max_bytes=ceiling,
            checkout_max_bytes=1099511627776, checkout_max_entries=16000000,
        )

    context = _admitted_lane_job(
        tmp_path,
        lane_body=_EPHEMERAL_LANE_BODY,
        lane_started=_FDS3_CID,
        docker=_CeilingDocker(),
        gate_cgroup_parent="dev-gates.slice",
        gate_unit_loaded=lambda _unit: True,
        default_lane_modes=True,
        policy_edit=policy_edit,
        run_observer=lambda worker: _observe_ceiling_stop(worker, observed),
        thrashguard_client=thrashguard_client,
        lane_preamble="run-gate: lane 'r0-r1' passing, still running\n" * 40,
        process_factory=lambda lane_output: _CeilingProcess(observed, lane_output),
        process_signals=_CeilingSignals(observed),
    )
    state_path = context.job_dir / "state.json"
    seeded = json.loads(state_path.read_text(encoding="utf-8"))
    seeded["cancel_requested"] = False
    seeded["guard"] = {"present": guard_present}
    state_path.write_text(json.dumps(seeded), encoding="utf-8")
    return context


def _observe_ceiling_stop(worker, observed):
    """Record the state the worker's own stop request saw."""

    original = worker._request_worker_stop

    def record(process):
        try:
            cancel = worker._state().get("cancel_requested")
        except AdmissionError:
            cancel = "unreadable"
        observed.setdefault("stops", []).append(
            {"cancel_requested": cancel, "lane_error": worker.lane_error},
        )
        return original(process)

    worker._request_worker_stop = record


@pytest.mark.parametrize("guard_present", [None, True])
def test_a_really_admitted_job_stopped_at_a_ceiling_completes_as_error(tmp_path, guard_present):
    """FD-129 F3: a ceiling stop alone is not a cancel, so finalization is never deferred.

    The only stop request in this job is the worker's own response to a lane-log
    ceiling: no cancel is ever recorded. The lane runs on to its own verdict, the
    job finalizes as ERROR with the ceiling reason, and the real book removes the
    admitted record and its charge.
    """

    ceiling = 24
    observed = {}
    context = _ceiling_stopped_lane_job(
        tmp_path, ceiling=ceiling, guard_present=guard_present, observed=observed,
    )
    try:
        terminal, published, state = _assert_completed(
            context, verdict="ERROR", exit_code=int(ExitCode.IDENTITY_OR_TRANSPORT),
            final_state="failed", reasons=["lane-log-limit-exceeded"],
        )
        job_id = context.request["job_id"]
        assert state["guard"]["present"] is guard_present, state["guard"]
        assert state.get("cancel_requested") is False, state
        # The ceiling stop is the only stop request, and it is not a cancel: the
        # terminal record is the ERROR one, never a `stopping` deferral.
        assert observed["stops"] == [
            {"cancel_requested": False, "lane_error": "lane-log-limit-exceeded"},
        ], observed["stops"]
        # The production wiring has no thrashguard client (`executor_worker.py:4731`),
        # so with presence true the stop is refused rather than deregistering and
        # TERMing the lane: nothing is deregistered and nothing is signalled, in
        # either presence case.
        assert observed.get("termed") is None, observed
        assert observed["deregisters"] == [], observed["deregisters"]
        assert observed.get("ended", 0) >= 1, observed
        assert not context.book._record_path(job_id).exists(), "the admitted record (the charge) survived"
        assert context.book.is_live(job_id) is not True
        assert terminal["verdict"] == "ERROR" and published["verdict"] == "ERROR"
    finally:
        _close_chains(context)


def test_a_terminal_write_that_fails_keeps_the_charge_and_completes_exactly_once(tmp_path, monkeypatch):
    """FD-105: a deferred terminal write keeps the charge, then completes once when it heals.

    The fault is the book's own durable terminal write. The worker's waiter is
    where the deformation becomes visible: the first call that sees the
    deferred-persistence reason snapshots every durable record and then removes
    the fault, so the same run() finishes its single completion.
    """

    real_new_json = admission_module._atomic_new_json
    fault = {"enabled": True}
    completed_writes = []
    observed = {}
    holder = {}

    def failing_new_json(path, value):
        if holder.get("completed_dir") is not None and path.parent == holder["completed_dir"]:
            if fault["enabled"]:
                raise AdmissionError(
                    ExitCode.QUEUED_WITHDRAWN,
                    "cannot atomically write admission record: simulated terminal fault",
                )
            completed_writes.append(path.name)
        return real_new_json(path, value)

    def heal_when_the_reason_is_visible(calls, job_dir):
        if observed:
            return
        reason = _reason(job_dir) or ""
        if "terminal record persistence deferred" not in reason:
            return
        book, job_id = holder["book"], holder["job_id"]
        observed.update(
            calls=calls, reason=reason,
            charge=book._record_path(job_id).exists(),
            terminal=book._terminal_path(job_id).exists(),
            live=book.is_live(job_id),
        )
        fault["enabled"] = False

    monkeypatch.setattr(admission_module, "_atomic_new_json", failing_new_json)
    context = _admitted_lane_job(tmp_path, waiter_hook=heal_when_the_reason_is_visible)
    holder["book"], holder["job_id"] = context.book, context.request["job_id"]
    holder["completed_dir"] = context.book.completed_dir
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert observed, "the durable terminal write was never deferred: " + _diagnosis(context)
        assert observed["reason"].startswith("terminal record persistence deferred"), observed["reason"]
        assert observed["charge"] is True, "the charge was released before a terminal result existed"
        assert observed["terminal"] is False, "a terminal record existed while its write was failing"
        assert observed["live"] is True, "the job lock was released before a terminal result existed"
        assert completed_writes == [f"{holder['job_id']}.json"], completed_writes
        assert [path.name for path in context.book.completed_dir.iterdir()] == [f"{holder['job_id']}.json"], (
            "the healed run wrote the terminal record more than once: " + _diagnosis(context)
        )
    finally:
        _close_chains(context)


def test_a_cancel_and_a_recovery_pass_release_nothing_while_the_worker_holds_the_lock(tmp_path):
    """FD-105: with a false start marker, cancel and recovery reach the release path and release nothing."""

    context = _admitted_lane_job(tmp_path, start_requested=False)
    job_id = context.request["job_id"]
    book = context.book
    admitted_bytes = book._record_path(job_id).read_bytes()
    executor = HostJobExecutor(context.state_dir, context.policy, policy_path=tmp_path / "agent.toml")
    entered = []
    real_release = AgentAdmission._release_never_started

    def recording_release(asked, identity):
        outcome, record = real_release(context.agent, asked, identity)
        entered.append((outcome, dict(record or {}).get("start_requested")))
        return outcome, record

    context.agent._release_never_started = recording_release
    try:
        assert json.loads(admitted_bytes)["start_requested"] is False
        assert book.is_live(job_id) is True, "the worker does not hold the job lock"
        outcomes = JobRecovery(book, context.state_dir, context.policy).recover_jobs()
        assert [outcome["status"] for outcome in outcomes] == ["skipped"], outcomes
        assert "live owner or terminal record" in outcomes[0]["reason"], outcomes[0]
        assert book._record_path(job_id).read_bytes() == admitted_bytes, "recovery released a held charge"
        assert not book._terminal_path(job_id).exists()
        cancelled = context.agent.cancel(job_id, "operator request", context.identity, executor)
        assert entered == [("live", False)], entered
        assert cancelled["job_id"] == job_id and cancelled["cancel_requested"] is True, cancelled
        assert book._record_path(job_id).read_bytes() == admitted_bytes, "a cancel released a held charge"
        assert not book._terminal_path(job_id).exists()
        assert book.is_live(job_id) is True
    finally:
        _close_chains(context)


def test_a_second_completion_of_a_finished_job_refuses_and_changes_nothing(tmp_path):
    """FD-105: a completion after the job's own terminal record refuses and changes nothing."""

    context = _admitted_lane_job(tmp_path)
    job_id = context.request["job_id"]
    try:
        terminal, _published, _state = _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        durable = context.book._terminal_path(job_id).read_bytes()
        assert context.worker.lock_fd == -1
        with pytest.raises(AdmissionError, match="no inherited live admission lock") as refused:
            context.worker._complete_admission(terminal)
        assert refused.value.exit_code == ExitCode.QUEUED_WITHDRAWN
        assert context.book._terminal_path(job_id).read_bytes() == durable
        assert not context.book._record_path(job_id).exists()
        assert [path.name for path in context.book.completed_dir.iterdir()] == [f"{job_id}.json"]
    finally:
        _close_chains(context)


def test_an_unexpected_exception_before_the_lane_keeps_its_pre_lane_final_state(tmp_path, monkeypatch):
    """FD-105 L1: a fault of an unexpected type after the pre-lane completion keeps `failed`."""

    context = _admitted_lane_job(tmp_path, kind="dev")
    worker = context.worker
    job_id = context.request["job_id"]
    real_save_state = worker._save_state
    faults = []

    def failing_save_state(**updates):
        terminal = context.book.status(job_id, context.identity.group) or {}
        if (
            not faults
            and terminal.get("schema") == "fleet-admission-terminal/1"
            and updates.get("state") in {"failed", "cancelled"}
        ):
            faults.append(updates)
            raise RuntimeError("simulated host boundary failure after the pre-lane terminal")
        return real_save_state(**updates)

    monkeypatch.setattr(worker, "_save_state", failing_save_state)
    try:
        context.thread.start()
        assert context.settled.wait(600), "worker.run() never returned or never reached its wait loop"
        assert faults, _diagnosis(context)
        assert isinstance(context.outcome.get("error"), RuntimeError), context.outcome
        state = json.loads((context.job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["state"] == "failed", _diagnosis(context)
        assert state["retry_required"] is False, state.get("reason")
        assert state.get("verdict") == "ERROR"
        terminal = context.book.status(job_id, context.identity.group)
        assert terminal["schema"] == "fleet-admission-terminal/1" and terminal["verdict"] == "ERROR"
        assert not context.book._record_path(job_id).exists()
        assert context.worker.lock_fd == -1
        status = context.agent.status(job_id, context.identity, None)
        assert status["state"] == "completed"
    finally:
        _close_chains(context)


def test_a_completion_whose_unlock_raises_finishes_on_its_durable_terminal_record(tmp_path, monkeypatch):
    """FD-105 L5: a closed admission descriptor is never reused after `complete` raises."""

    real_close = admission_module.AdmissionHandle.close
    faults = []
    holder = {}

    def failing_close(handle):
        real_close(handle)
        if not faults and handle.record.get("job_id") == holder.get("job_id"):
            faults.append(handle.record.get("job_id"))
            raise OSError(errno.EIO, "simulated unlock failure after the admission lock closed")

    monkeypatch.setattr(admission_module.AdmissionHandle, "close", failing_close)
    context = _admitted_lane_job(tmp_path)
    holder["job_id"] = context.request["job_id"]
    job_id = context.request["job_id"]
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert faults == [job_id], faults
        # The stranded descriptor number must never be used again: a later use would
        # unlock and close whatever the process opened after the completion.
        assert context.worker.lock_fd == -1
        terminal = context.book.status(job_id, context.identity.group)
        assert terminal["digest"] == context.agent.request_model(context.request).digest()
        assert not context.book._record_path(job_id).exists()
    finally:
        _close_chains(context)


def test_completion_durable_requires_this_jobs_own_terminal_record(tmp_path, monkeypatch):
    """FD-105 L5: the readback accepts only this job's terminal record, and refuses on any doubt."""

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    try:
        worker.request_digest = "d" * 64
        worker.group = ""
        assert worker._completion_durable() is False, "an identity-less worker must not claim a completion"
        worker.group = "controller"
        assert worker._completion_durable() is False, "an absent terminal record must not count"
        real_status = admission_module.AdmissionBook.status

        def unreadable(*_args, **_kwargs):
            raise AdmissionError(ExitCode.QUEUED_WITHDRAWN, "admission queue is unreadable")

        monkeypatch.setattr(admission_module.AdmissionBook, "status", unreadable)
        assert worker._completion_durable() is False, "an unreadable record must not count as a completion"
        monkeypatch.setattr(admission_module.AdmissionBook, "status", real_status)
        terminal_path = admission_module.AdmissionBook(
            worker.state_dir, clock=time.time, waiter=time.sleep,
        )._terminal_path(worker.job_id)
        terminal_path.write_text(json.dumps({
            "schema": "fleet-admission-terminal/1", "job_id": worker.job_id,
            "group": "controller", "digest": "e" * 64, "state": "completed", "completed_at": 0,
        }), encoding="utf-8")
        assert worker._completion_durable() is False, "another digest must not count as this completion"
        terminal_path.write_text(json.dumps({
            "schema": "fleet-admission-terminal/1", "job_id": worker.job_id,
            "group": "controller", "digest": worker.request_digest, "state": "completed", "completed_at": 0,
        }), encoding="utf-8")
        assert worker._completion_durable() is True
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_a_completion_whose_handle_closed_without_a_record_keeps_its_refusal(tmp_path, monkeypatch):
    """FD-105 L5: a closed handle with no readable terminal record keeps today's refusal."""

    worker, _runner, _job_dir, _checkout = _ready_worker(tmp_path)
    lock_path = tmp_path / "stranded-lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    worker.lock_fd = lock_fd
    worker.request_digest = "d" * 64
    worker.group = "controller"

    def closing_complete(_book, handle, *, terminal_details=None):
        handle.close()
        raise OSError(errno.EIO, "simulated unlock failure after the close")

    monkeypatch.setattr(admission_module.AdmissionBook, "complete", closing_complete)
    try:
        with pytest.raises(AdmissionError, match="no durable terminal record reads back") as refused:
            worker._complete_admission({})
        assert refused.value.exit_code == int(ExitCode.QUEUED_WITHDRAWN)
        assert "simulated unlock failure" in refused.value.reason
        assert worker.lock_fd == -1, "a closed descriptor number must never be reused"
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_a_completion_whose_readback_fails_once_completes_after_it_heals(tmp_path, monkeypatch):
    """FD-105 L-A: a readback that fails once after the book closed the handle is retried."""

    real_close = admission_module.AdmissionHandle.close
    real_status = admission_module.AdmissionBook.status
    faults = {"close": 1, "status": 1}
    holder = {}

    def failing_close(handle):
        real_close(handle)
        if faults["close"] and handle.record.get("job_id") == holder.get("job_id"):
            faults["close"] -= 1
            raise OSError(errno.EIO, "simulated unlock failure after the admission lock closed")

    def failing_status(book, job_id, authenticated_group):
        if faults["status"] and holder.get("armed") and job_id == holder.get("job_id"):
            faults["status"] -= 1
            raise OSError(errno.EIO, "simulated admission queue read failure")
        return real_status(book, job_id, authenticated_group)

    monkeypatch.setattr(admission_module.AdmissionHandle, "close", failing_close)
    monkeypatch.setattr(admission_module.AdmissionBook, "status", failing_status)
    context = _admitted_lane_job(tmp_path)
    holder.update(job_id=context.request["job_id"], armed=True)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert faults == {"close": 0, "status": 0}, ("a fault never ran: " + _diagnosis(context), faults)
        # The stranded descriptor number is never reused, and the readback is
        # what finishes the job once it can read the book's terminal record.
        assert context.worker.lock_fd == -1
        assert context.book._terminal_path(holder["job_id"]).is_file()
        assert not context.book._record_path(holder["job_id"]).exists()
    finally:
        _close_chains(context)


def test_a_completion_whose_close_is_interrupted_completes_and_keeps_the_interrupt(tmp_path, monkeypatch):
    """FD-105 L-C: an interrupt from the book's close is recorded and re-raised, never swallowed."""

    real_close = admission_module.AdmissionHandle.close
    faults = []
    holder = {}

    def interrupted_close(handle):
        real_close(handle)
        if not faults and handle.record.get("job_id") == holder.get("job_id"):
            faults.append(handle.record.get("job_id"))
            raise KeyboardInterrupt("simulated interrupt after the admission lock closed")

    monkeypatch.setattr(admission_module.AdmissionHandle, "close", interrupted_close)
    context = _admitted_lane_job(tmp_path)
    holder["job_id"] = context.request["job_id"]
    recorded = []
    real_post_start = context.worker._save_post_start_retry

    def recording_post_start(reason):
        recorded.append(reason)
        return real_post_start(reason)

    context.worker._save_post_start_retry = recording_post_start
    try:
        _assert_completed(
            context, verdict="PASS", exit_code=0, final_state="done", interrupted=KeyboardInterrupt,
        )
        assert faults == [context.request["job_id"]], faults
        assert context.worker.interruption_settled is True
        assert any("worker interrupted: KeyboardInterrupt" in reason for reason in recorded), recorded
        assert context.worker.lock_fd == -1
    finally:
        _close_chains(context)


def test_a_terminal_write_that_raises_oserror_before_the_close_keeps_the_charge(tmp_path, monkeypatch):
    """FD-105 L-C: an `OSError` before the book closes the handle keeps the charge and the reason.

    The fault is the book's own terminal-record write, raised before `handle.close`
    and before the admitted record is unlinked, so the descriptor, the charge and
    the retry ownership all stay with this worker.
    """

    real_new_json = admission_module._atomic_new_json
    fault = {"left": 1}
    completed = []
    observed = {}
    holder = {}
    terminal_path = {}

    def failing_new_json(path, value):
        # The handle keeps its descriptor: this is an `OSError` raised before the
        # book released the lock, so the charge and the lock both survive it.
        if fault["left"] and terminal_path.get("path") is not None and path == terminal_path["path"]:
            fault["left"] -= 1
            raise OSError(errno.EIO, "simulated terminal write failure before the close")
        written = real_new_json(path, value)
        if path == terminal_path.get("path"):
            completed.append(path)
        return written

    def worker_lock_fd():
        return holder["context"].worker.lock_fd >= 0

    def snapshot_when_the_reason_is_visible(_calls, job_dir):
        if observed:
            return
        book, job_id = holder["book"], holder["job_id"]
        reason = _reason(job_dir) or ""
        if "simulated terminal write failure before the close" not in reason:
            return
        observed.update(
            reason=reason,
            charge=book._record_path(job_id).exists(),
            terminal=book._terminal_path(job_id).exists(),
            # The descriptor this worker still owns is the live charge holder.
            live=worker_lock_fd(),
            completions=len(completed),
        )

    monkeypatch.setattr(admission_module, "_atomic_new_json", failing_new_json)
    context = _admitted_lane_job(tmp_path, waiter_hook=snapshot_when_the_reason_is_visible)
    job_id = context.request["job_id"]
    holder.update(book=context.book, job_id=job_id, context=context)
    terminal_path["path"] = context.book._terminal_path(job_id)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert observed, "the terminal write fault never ran: " + _diagnosis(context)
        assert observed["reason"].startswith("lane finalization deferred"), observed["reason"]
        assert "simulated terminal write failure before the close" in observed["reason"], observed["reason"]
        assert observed["terminal"] is False, "a terminal record existed while its write was failing"
        assert observed["completions"] == 0, "the completion had already run when the reason was visible"
        # The charge is still held: the admitted record is still in place and the
        # job lock this worker owns is live, so the admission was never released
        # by the faulting completion attempt.
        assert observed["charge"] is True, "the admitted record (the charge) was released by a failed write"
        assert observed["live"] is True, "the job lock was released while the completion was failing"
        assert fault["left"] == 0, "the pre-close fault never ran"
        assert len(completed) == 1, f"the job's terminal record was written {len(completed)} times"
        terminal = context.book.status(job_id, context.identity.group)
        assert terminal["schema"] == "fleet-admission-terminal/1" and terminal["verdict"] == "PASS"
        assert not context.book._record_path(job_id).exists()
    finally:
        _close_chains(context)


def _after_the_result_rename(path):
    """True for the job directory once the pending result has become result.json (FD-105)."""

    directory = Path(path)
    return (directory / "result.json").is_file() and not (directory / "result-pending.json").exists()


def test_a_finished_lane_job_completes_when_the_directory_fsync_after_the_rename_fails_once(
    tmp_path, monkeypatch,
):
    """FD-105 M1: a completed admission finishes even if a step after the result rename fails once."""

    real_fsync_dir = executor_worker_module._fsync_dir
    faults = []

    def failing_fsync_dir(path):
        if not faults and _after_the_result_rename(path):
            faults.append(path)
            raise OSError(errno.EIO, "simulated directory fsync failure after the result rename")
        return real_fsync_dir(path)

    monkeypatch.setattr(executor_worker_module, "_fsync_dir", failing_fsync_dir)
    context = _admitted_lane_job(tmp_path)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert faults, "the directory fsync after the result rename never ran: " + _diagnosis(context)
        assert not (context.job_dir / "terminal-pending.json").exists(), _diagnosis(context)
        assert context.worker.lock_fd == -1
    finally:
        _close_chains(context)


def _completion_publication_fault(tmp_path, monkeypatch, *, failures):
    """A real-book lane job whose post-completion publication fails `failures` times.

    The fault is the worker's own directory fsync after the result rename, which
    runs on every publication retry. Inside the fault the test snapshots the
    durable state record, so a retry note written over the completed outcome is
    caught.
    """

    real_fsync_dir = executor_worker_module._fsync_dir
    fault = {"left": failures}
    snapshots = []

    def failing_fsync_dir(path):
        if fault["left"] > 0 and _after_the_result_rename(path):
            fault["left"] -= 1
            job_dir = Path(path)
            # The record a retry note would overwrite, read at the moment the
            # publication fails: every retry must see the very same one.
            state = json.loads((job_dir / "state.json").read_text(encoding="utf-8"))
            snapshots.append((state.get("state"), state.get("reason"), state.get("exit_code")))
            raise OSError(errno.EIO, "simulated directory fsync failure after the result rename")
        return real_fsync_dir(path)

    monkeypatch.setattr(executor_worker_module, "_fsync_dir", failing_fsync_dir)
    context = _admitted_lane_job(tmp_path)
    return context, fault, snapshots


def _publication_deferrals():
    """Every `job.log` reason the worker wrote for a deferred publication."""

    lines = []
    real_log = HostJobWorker._log

    def recording_log(worker, message):
        lines.append(str(message))
        return real_log(worker, message)

    return lines, recording_log


def test_a_publication_that_keeps_failing_logs_its_reason_and_keeps_the_completed_state(
    tmp_path, monkeypatch,
):
    """FD-105 M-B: a persistent publication failure leaves a reason, not a rewritten state.

    The completed state record must stay exactly as the publication first wrote
    it: a retry note may not replace the job's real outcome (FD-105 M1/L1), and
    the reason for the deferred publication must be visible in `job.log` once for
    every distinct reason.
    """

    deferrals, recording_log = _publication_deferrals()
    monkeypatch.setattr(HostJobWorker, "_log", recording_log)
    context, fault, snapshots = _completion_publication_fault(tmp_path, monkeypatch, failures=3)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert fault["left"] == 0, "the publication fsync never failed: " + _diagnosis(context)
        assert snapshots, "the fault never saw a published result: " + _diagnosis(context)
        # Every retry reads the same state, reason and exit code: a retry note over
        # the completed record would change at least one of them.
        assert len(snapshots) == 3, snapshots
        assert snapshots.count(snapshots[0]) == 3, snapshots
        reasons = [line for line in deferrals if line.startswith("publication deferred: ")]
        assert len(reasons) == 1, (reasons, _diagnosis(context))
        assert "simulated directory fsync failure" in reasons[0], reasons[0]
        state = json.loads((context.job_dir / "state.json").read_text(encoding="utf-8"))
        assert state["state"] == "done" and state.get("reason") in (None, ""), state
        # The final state is saved only after a successful publication fsync: every
        # completed save during this re-run sees the renamed result (the fsync
        # makes result.json present, and the pending terminal is already gone).
        saved = []
        real_save_state = context.worker._save_state

        def recording_save_state(**updates):
            saved.append((updates.get("state"), _after_the_result_rename(context.job_dir)))
            return real_save_state(**updates)

        context.worker._save_state = recording_save_state
        try:
            context.worker._publish_terminal(
                {"verdict": "PASS", "exit_code": 0}, final_state="done", reason=None,
            )
        finally:
            context.worker._save_state = real_save_state
        assert saved and all(after_fsync for _state, after_fsync in saved), saved
    finally:
        _close_chains(context)


def _state_record(job_dir):
    """The durable state record, for an assertion message."""

    try:
        return json.loads((Path(job_dir) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def test_the_pre_lane_retry_does_not_rewrite_a_completed_state(tmp_path):
    """FD-105 M-B: `_save_post_start_retry` leaves a completed admission's state alone.

    A retry on the pre-lane path used to write `stopping` over the completed state
    record. The state, its reason and its exit code stay as the publication wrote
    them, and the retry reason is visible once in `job.log` (FD-105 M-B).
    """

    worker, _runner, job_dir, _checkout = _ready_worker(tmp_path)
    try:
        worker._retry_state_save(state="done", verdict="PASS", exit_code=0, retry_required=False)
        worker.terminal_completed = True
        worker.terminal_record = {"verdict": "PASS", "exit_code": 0}
        before = (job_dir / "state.json").read_bytes()
        worker._save_post_start_retry("a post-start step failed again")
        assert (job_dir / "state.json").read_bytes() == before, _state_record(job_dir)
        log = (job_dir / "job.log").read_text(encoding="utf-8")
        assert "post-start retry required: a post-start step failed again" in log, log
        worker._save_post_start_retry("a post-start step failed again")
        assert log.count("post-start retry required") == 1, "the same reason was logged twice"
        # A log that cannot be written leaves the state alone too: the reason stays
        # unrecorded rather than the completed record rewritten.
        real_log = worker._log

        def failing_log(_message):
            raise OSError(errno.EIO, "simulated job.log failure")

        worker._log = failing_log
        try:
            worker._save_post_start_retry("the log itself fails")
        finally:
            worker._log = real_log
        assert (job_dir / "state.json").read_bytes() == before, _state_record(job_dir)
    finally:
        for fd in (worker.project_fd, worker.checkout_fd, worker.repo_root_fd):
            if fd >= 0:
                os.close(fd)


def test_a_pre_lane_final_state_save_that_fails_once_does_not_republish_the_result(tmp_path, monkeypatch):
    """FD-105 L-B: a retried pre-lane finalization keeps the published result bytes.

    The fault is the final state save that carries `ended_utc` on the publication
    path; a raw `OSError` there is absorbed by the worker's own `_retry_state_save`,
    so the only way a final state save reaches the outer retry loop is the
    permanent record-limit refusal it raises. The retry must then publish the
    recorded terminal, never recompute the result, rerun teardown or collect a
    second time (FD-105 L-B).
    """

    context = _admitted_lane_job(tmp_path, kind="dev")
    worker = context.worker
    real_save_state = worker._save_state
    faults = []
    collected = []
    removed = []
    real_collect = worker._collect
    real_remove_checkout = worker._remove_checkout

    def failing_save_state(**updates):
        if not faults and "ended_utc" in updates:
            faults.append(dict(updates))
            # The final state save runs *after* `_publish_completed_result`, so the
            # result is already renamed when this raises; the fault is still raised
            # independently of whether that rename happened.
            raise AdmissionError(ExitCode.RUNNER_FAILURE, "executor JSON record exceeds 1048576 bytes")
        return real_save_state(**updates)

    def recording_collect(*args, **kwargs):
        # The fixture's own transient archive failure makes `_collect` run twice
        # before the fault; what this records is whether it runs again after it.
        collected.append(bool(faults))
        return real_collect(*args, **kwargs)

    def recording_remove_checkout(*args, **kwargs):
        removed.append(bool(faults))
        return real_remove_checkout(*args, **kwargs)

    monkeypatch.setattr(worker, "_save_state", failing_save_state)
    monkeypatch.setattr(worker, "_collect", recording_collect)
    monkeypatch.setattr(worker, "_remove_checkout", recording_remove_checkout)
    try:
        terminal, _published, _state = _assert_completed(
            context, verdict="ERROR", exit_code=int(ExitCode.REFUSAL), final_state="failed",
            reasons=["outside the C3b-1 lane executor"],
        )
        assert faults, "the final state save fault never ran: " + _diagnosis(context)
        result = (context.job_dir / "result.json").read_bytes()
        assert hashlib.sha256(result).hexdigest() == terminal["result_sha256"], _diagnosis(context)
        assert len(result) == terminal["result_size"], len(result)
        assert not any(collected), ("collection ran again after the publication: " + _diagnosis(context), collected)
        assert not any(removed), ("checkout removal ran again after the publication: " + _diagnosis(context), removed)
        assert not (context.job_dir / "terminal-pending.json").exists(), _diagnosis(context)
    finally:
        _close_chains(context)


def test_a_finished_lane_job_completes_when_the_terminal_pending_unlink_fails_once(tmp_path, monkeypatch):
    """FD-105 M1: the same completion also finishes when the terminal-pending unlink fails once."""

    real_unlink = Path.unlink
    faults = []

    def failing_unlink(self, *args, **kwargs):
        if not faults and self.name == "terminal-pending.json":
            faults.append(self)
            raise OSError(errno.EIO, "simulated terminal-pending unlink failure")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", failing_unlink)
    context = _admitted_lane_job(tmp_path)
    try:
        _assert_completed(context, verdict="PASS", exit_code=0, final_state="done")
        assert faults, "the terminal-pending unlink never ran: " + _diagnosis(context)
        assert not (context.job_dir / "terminal-pending.json").exists(), _diagnosis(context)
        assert context.worker.lock_fd == -1
    finally:
        _close_chains(context)


_EPHEMERAL_LANE_BODY = (
    "environment = 'tester'\n[environments.tester]\nmode = 'ephemeral'\nimage = 'tester:local'\n"
)


def test_an_ephemeral_lane_job_tears_its_container_down_before_the_release(tmp_path):
    """FD-105 L2: the enabled lane mode (ephemeral) completes through run(), after real teardown.

    Only the Docker, runner, scope and cgroup facts are faked: the retained
    container's teardown is the worker's own `_teardown_containers`, and it must
    really run before the admission charge is released.
    """

    order = []
    holder = {}

    class _EphemeralDocker:
        def __init__(self):
            self.present = True

        def image(self, image):
            order.append(("image", image))
            assert image == "tester:local", image
            return {"Config": {"User": "root"}}

        def check_passwd(self, *_args, **_kwargs):
            pytest.fail("an image whose lane user is root needs no passwd lookup")

        def job_containers(self, job_id):
            order.append(("ps", job_id))
            assert job_id == holder["job_id"], job_id
            return (_FDS3_CID,) if self.present else ()

        def inspect(self, target):
            order.append(("inspect", target))
            if not self.present or target != _FDS3_CID:
                return None
            worker = holder["worker"]
            return {
                "Id": _FDS3_CID,
                "Name": "/retained-lane",
                "State": {"Running": False},
                "Mounts": [{
                    "Type": "bind", "Source": str(worker.repo_root / worker.checkout_rel),
                    "Destination": "/workspace",
                }],
                "Config": {"Labels": {
                    "run-gate.repo": "vbpub",
                    "run-gate.project": ".",
                    "run-gate.lane": "r0-r1",
                    "run-gate.commit": holder["sha"],
                    "run-gate.name-schema": "2",
                    "run-gate.started": "2026-11-30T00:00:00Z",
                    "run-gate.job": holder["job_id"],
                }},
            }

        def remove_stopped(self, container_id):
            order.append(("remove", container_id, holder["book"]._terminal_path(holder["job_id"]).exists()))
            assert container_id == _FDS3_CID, container_id
            self.present = False

    docker = _EphemeralDocker()
    context = _admitted_lane_job(
        tmp_path, lane_body=_EPHEMERAL_LANE_BODY, lane_started=_FDS3_CID, docker=docker,
        gate_cgroup_parent="dev-gates.slice", gate_unit_loaded=lambda _unit: True,
        default_lane_modes=True,
    )
    holder.update(
        worker=context.worker, book=context.book, job_id=context.request["job_id"],
        sha=context.request["sha"],
    )
    try:
        _terminal, published, state = _assert_completed(
            context, verdict="PASS", exit_code=0, final_state="done",
        )
        removals = [item for item in order if item[0] == "remove"]
        assert removals, order
        # The order that matters is read AFTER the run, outside the worker thread
        # where a failed assertion would be swallowed by the finalization retry:
        # the retained container was gone before the book held a terminal record.
        assert all(item[2] is False for item in removals), (
            "the admission was released before the retained container was removed: " + repr(removals)
        )
        assert all(item[1] == _FDS3_CID for item in removals), removals
        assert docker.present is False, "the retained container was not removed"
        bindings = state.get("container_bindings") or []
        assert bindings and all(item.get("status") == "verified" for item in bindings), bindings
        assert bindings[0]["id"] == _FDS3_CID and bindings[0]["mode"] == "ephemeral", bindings[0]
        assert bindings[0]["labels"]["run-gate.commit"] == context.request["sha"], bindings[0]
        assert bindings[0]["labels"]["run-gate.job"] == context.request["job_id"], bindings[0]
        assert published["containers"][0]["status"] == "verified", published["containers"]
        assert state.get("live_containers") == [], state.get("live_containers")
        assert context.runner.start_env["CGROUP_PARENT_DEV_GATES"] == "dev-gates.slice"
        assert context.runner.start_env["RUN_GATE_TESTER_UNIFIED_IMAGE"] == "tester:local"
    finally:
        _close_chains(context)


def test_a_really_admitted_job_cancelled_before_its_lane_keeps_the_operator_cancel_reason(tmp_path):
    """FD-105: a seeded cancel reason survives the pre-lane CANCELLED completion."""

    context = _admitted_lane_job(tmp_path, cancel=True)
    state_path = context.job_dir / "state.json"
    seeded = json.loads(state_path.read_text(encoding="utf-8"))
    seeded["cancel_reason"] = "operator cancelled the job"
    state_path.write_text(json.dumps(seeded), encoding="utf-8")
    try:
        _terminal, published, state = _assert_completed(
            context, verdict="CANCELLED", exit_code=int(ExitCode.CANCELLED), final_state="cancelled",
            reasons=["operator cancelled the job"],
        )
        assert published["binding"]["reasons"] == ["operator cancelled the job"], published["binding"]
        assert state.get("reason") == "operator cancelled the job", state.get("reason")
    finally:
        _close_chains(context)
