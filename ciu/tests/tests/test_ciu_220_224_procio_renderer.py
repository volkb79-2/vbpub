"""CIU-220/CIU-224 behavioral contracts for shared rendering and process I/O."""
from __future__ import annotations

import ast
import io
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ciu import engine, output, procutil  # noqa: E402
from ciu.output import SeverityStream  # noqa: E402
from ciu.procutil import run_cmd  # noqa: E402
from cli_extended import line_stream  # noqa: E402
from cli_extended.line_stream import LineStreamRenderer  # noqa: E402
from cli_extended.procio import run_capture, run_streaming  # noqa: E402


_INFO = "\033[32m[INFO]\033[0m"
_WARN = "\033[33m[WARN]\033[0m"
_ERROR = "\033[31m[ERROR]\033[0m"

class _TTY(io.StringIO):
    def isatty(self) -> bool:
        return True

def _render(text: str, *, time_short: bool, colour: bool) -> str:
    target = io.StringIO()
    stream = SeverityStream(target, time_short=time_short, colour=colour)
    stream.write(text)
    stream.flush()
    return target.getvalue()

def test_multiline_severity_writes_use_the_shared_renderer_for_each_line():
    rendered = _render(
        "[INFO] first\n[WARN] second\n[ERROR] third\n",
        time_short=False,
        colour=True,
    )

    assert rendered == f"{_INFO} first\n{_WARN} second\n{_ERROR} third\n"

def test_colour_off_sanitises_hostile_input_before_severity_recognition():
    rendered = _render(
        "\x1b[31m[ERROR] forged\x1b[0m\n"
        "\x1b]8;;https://example.invalid\x07[INFO] safe\x1b]8;;\x07\n",
        time_short=False,
        colour=False,
    )

    assert rendered == "[ERROR] forged\n[INFO] safe\n"
    assert "\x1b" not in rendered
    assert "\x07" not in rendered

def test_plain_adapter_removes_every_renderer_sgr_and_keeps_the_time_prefix(
    monkeypatch,
):
    monkeypatch.setitem(line_stream._SEVERITY_COLOUR, "[INFO]", "\033[1;36m")

    class _FixedDatetime:
        @classmethod
        def now(cls, _timezone=None):
            return datetime(2026, 11, 24, 12, 34, 56)

    monkeypatch.setattr(output, "datetime", _FixedDatetime)
    rendered = _render("[INFO] first\n[WARN] second\n[ERROR] third\n",
                       time_short=True, colour=False)
    assert rendered == (
        "12:34:56 [INFO] first\n"
        "12:34:56 [WARN] second\n"
        "12:34:56 [ERROR] third\n"
    )
    assert "\x1b" not in rendered

@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({"TERM": "xterm", "NO_COLOR": ""}, True),
        ({"TERM": "xterm", "NO_COLOR": "1"}, False),
        ({"TERM": "dumb", "NO_COLOR": ""}, False),
    ],
)
def test_auto_colour_policy_is_tty_no_color_and_dumb_term_aware(
    monkeypatch, environment, expected
):
    class _BrokenTTY:
        def isatty(self) -> bool:
            raise OSError("terminal disappeared")

    monkeypatch.delenv("NO_COLOR", raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    assert output._colour_enabled(_TTY()) is expected
    assert output._colour_enabled(io.StringIO()) is False
    assert output._colour_enabled(object()) is False
    assert output._colour_enabled(_BrokenTTY()) is False

@pytest.mark.parametrize(
    ("colour", "expected"),
    [
        (False, "12:34:56 [INFO] ready\n12:34:57 [WARN] waiting\n"),
        (
            True,
            "\033[32m12:34:56 [INFO]\033[0m ready\n"
            "\033[33m12:34:57 [WARN]\033[0m waiting\n",
        ),
    ],
)
def test_short_time_prefix_decorates_each_shared_renderer_line(
    monkeypatch, colour, expected
):
    moments = iter((
        datetime(2026, 11, 24, 12, 34, 56),
        datetime(2026, 11, 24, 12, 34, 57),
    ))

    class _FixedDatetime:
        @classmethod
        def now(cls, _timezone=None):
            return next(moments)

    monkeypatch.setattr(output, "datetime", _FixedDatetime)

    assert _render("[INFO] ready\n[WARN] waiting\n", time_short=True, colour=colour) == expected

def test_cli_extended_floor_carries_the_shared_renderer_and_procio():
    project = Path(__file__).resolve().parents[2]
    pyproject = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))

    dependencies = pyproject["project"]["dependencies"]
    # The floor VALUE is pyproject's policy (CLI-EXT-51 raised it to 0.8.1);
    # this oracle judges the property — the declared floor is at least the
    # release that carries the shared renderer and procio. A literal here
    # went stale the moment the floor moved and turned the whole lane red on a
    # correct tree.
    floors = [
        dep for dep in dependencies
        if dep.split(">=")[0].split("[")[0] == "cli-extended"
    ]
    assert floors, "cli-extended is a real wheel dependency (CX-D1), never vendored"
    minimum = tuple(int(part) for part in floors[0].split(">=")[1].split("."))
    assert minimum >= (0, 8, 0), floors[0]
    assert LineStreamRenderer is not None
    assert callable(run_capture) and callable(run_streaming)
    assert engine.COMPOSE_UP_NO_PROGRESS_SECONDS == 1800
    assert engine.COMPOSE_UP_DRAIN_SECONDS == 2.0

def test_dependency_probe_spawn_failures_are_reported(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.delenv("SKIP_DEPENDENCY_CHECK", raising=False)
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))
    with pytest.raises(engine.DependencyError):
        engine.check_runtime_dependencies()
    output = capsys.readouterr().out
    assert "Docker Engine" in output and "Docker Compose v2" in output

def _write_executable(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path

def _fake_docker(tmp_path: Path, body: str) -> tuple[Path, dict[str, str]]:
    executable = _write_executable(tmp_path / "bin" / "docker", body)
    env = dict(os.environ)
    env["PATH"] = f"{executable.parent}:{env.get('PATH', '')}"
    return executable, env

@pytest.fixture
def pipe_holder_docker(tmp_path):
    pid_file = tmp_path / "holder.pid"
    docker, env = _fake_docker(
        tmp_path,
        '/bin/sleep 600 &\n'
        'holder=$!\n'
        'printf "%s\\n" "$holder" > "$HOLDER_PID_FILE"\n'
        'printf "compose finished\\n"\n'
        'exit 17',
    )
    env["HOLDER_PID_FILE"] = str(pid_file)
    yield docker, env, pid_file
    if pid_file.exists():
        _reap_pid(int(pid_file.read_text(encoding="utf-8")), signal_first=True)

def _pidfd_is_alive(pid: int) -> bool:
    pidfd = os.pidfd_open(pid)
    poller = select.poll()
    poller.register(pidfd, select.POLLIN)
    try:
        return poller.poll(0) == []
    finally:
        os.close(pidfd)

def _reap_pid(pid: int, *, signal_first: bool) -> bool:
    """Wait for exactly *pid*; return whether the test had to force-kill it."""
    try:
        pidfd = os.pidfd_open(pid)
    except ProcessLookupError:
        return False
    poller = select.poll()
    poller.register(pidfd, select.POLLIN)
    forced = False
    try:
        if signal_first:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        events = poller.poll(60_000)
        if not events:
            forced = True
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            events = poller.poll(60_000)
        assert events, f"pid {pid} did not exit"
        try:
            os.waitid(os.P_PID, pid, os.WEXITED)
        except ChildProcessError:
            pass
        return forced
    finally:
        os.close(pidfd)

@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "wall-time-assert",
    reason="the bound is the CIU-220 oracle; 60s is a generous failure ceiling, not a speed expectation",
    backlog="CIU-220",
)
def test_compose_child_exit_keeps_code_and_warns_once_about_pipe_holder(
    tmp_path, monkeypatch, capsys, pipe_holder_docker,
):
    _docker, env, pid_file = pipe_holder_docker
    monkeypatch.setattr(engine, "verify_workspace_runtime_network", lambda _root: None)

    started = time.monotonic()
    result = engine.execute_docker_compose_with_logs(
        ["-f", "ciu.compose.yml"], cwd=tmp_path, env=env,
        project="ciu-220-project", repo_root=tmp_path,
    )
    elapsed = time.monotonic() - started
    holder_pid = int(pid_file.read_text(encoding="utf-8"))
    warn_lines = [line for line in capsys.readouterr().out.splitlines()
                  if line.startswith("[WARN] ")]

    assert result["status"] == "error"
    assert result["message"] == "Docker compose failed with exit code 17"
    assert result["stdout"] == "compose finished\n"
    assert elapsed < 60
    assert len(warn_lines) == 1
    assert str(holder_pid) in warn_lines[0]
    assert _pidfd_is_alive(holder_pid)

@pytest.mark.requires_contained_cgroup
def test_run_cmd_warns_once_to_stderr_about_the_pipe_holder(
    pipe_holder_docker, capsys,
):
    _docker, env, pid_file = pipe_holder_docker

    result = run_cmd(["docker", "compose", "up"], env=env)
    holder_pid = int(pid_file.read_text(encoding="utf-8"))
    stderr_lines = capsys.readouterr().err.splitlines()

    assert result.returncode == 17
    assert result.stdout == "compose finished\n"
    assert len(stderr_lines) == 1
    assert stderr_lines[0].startswith("[WARN] ")
    assert str(holder_pid) in stderr_lines[0]
    assert _pidfd_is_alive(holder_pid)

@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the timeout is the CIU-220 oracle; 10s leaves startup headroom under arbitrary load",
    backlog="CIU-220",
)
@pytest.mark.parametrize("caller_signal_handler", [False, True])
def test_run_cmd_timeout_reaps_the_child_group_and_lingering_grandchild(
    tmp_path, caller_signal_handler,
):
    pid_file = tmp_path / "pids"
    executable = _write_executable(
        tmp_path / "lingering-child",
        'printf "%s\\n" "$$" > "$PID_FILE"\n'
        '/bin/sleep 600 &\n'
        'grandchild=$!\n'
        'printf "%s\\n" "$grandchild" >> "$PID_FILE"\n'
        'wait',
    )
    env = dict(os.environ)
    env["PID_FILE"] = str(pid_file)

    previous = None
    if caller_signal_handler:
        previous = signal.signal(signal.SIGTERM, lambda _signum, _frame: None)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            run_cmd([str(executable)], timeout=10, env=env)
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)

    leader_pid, grandchild_pid = (
        int(value)
        for value in pid_file.read_text(encoding="utf-8").splitlines()
    )
    forced = _reap_pid(grandchild_pid, signal_first=False)
    assert forced is False
    with pytest.raises(ProcessLookupError):
        os.killpg(leader_pid, 0)


_TERMINATION_HANDLER_TIMEOUT_SECONDS = 10


class _InterruptedByTheChildsSignal(Exception):
    """A caller's own SIGTERM handler that raises instead of merely recording it."""


# The child every interrupt arm shares. It publishes the leader's pid and the pid of a
# backgroundised grandchild -- the grandchild is what still holds BOTH pipes after the
# leader exits -- and then signals the Python process that supervises it: the leader
# itself unless LEADER_EXITS makes a helper do it, and nobody when SELF_SIGNAL is 0 (the
# arm where the TEST signals that process).
_INTERRUPTING_CHILD = (
    'printf "%s\\n" "$$" > "$PID_FILE"\n'
    '/bin/sleep 600 &\n'
    'grandchild=$!\n'
    'printf "%s\\n" "$grandchild" >> "$PID_FILE"\n'
    'if [ "$LEADER_EXITS" = "1" ]; then\n'
    '    TARGET=$PPID; export TARGET\n'
    '    /bin/sh -c \'sleep "$INTERRUPT_SETTLE_SECONDS"; '
    'kill -s "$INTERRUPT_SIGNAL" "$TARGET"\' &\n'
    '    printf "%s\\n" "$!" >> "$PID_FILE"\n'
    '    exit 0\n'
    'fi\n'
    'if [ "$SELF_SIGNAL" != "0" ]; then\n'
    '    sleep "$INTERRUPT_SETTLE_SECONDS"\n'
    '    kill -s "$INTERRUPT_SIGNAL" "$PPID"\n'
    'fi\n'
    'wait'
)

_CHILD_START_SECONDS = 30.0

# The real ciu process arm 2 signals: it captures a child exactly as a CIU verb does.
_CIU_CHILD_CAPTURE = (
    "import os, sys\n"
    "from ciu.procutil import run_cmd\n"
    "run_cmd([sys.argv[1]], timeout=60, env=dict(os.environ))\n"
    "raise SystemExit(0)\n"
)


def _interrupting_child(
    tmp_path: Path, *, signum: int, leader_exits: bool, self_signal: bool = True,
) -> tuple[Path, dict[str, str], Path]:
    """The signalling child, the environment it reads, and the pid file it publishes."""
    pid_file = tmp_path / "pids"
    executable = _write_executable(tmp_path / "interrupted-child", _INTERRUPTING_CHILD)
    env = dict(os.environ)
    env["PID_FILE"] = str(pid_file)
    env["INTERRUPT_SETTLE_SECONDS"] = "0.5"
    env["INTERRUPT_SIGNAL"] = signal.Signals(signum).name.removeprefix("SIG")
    env["LEADER_EXITS"] = "1" if leader_exits else "0"
    env["SELF_SIGNAL"] = "1" if self_signal else "0"
    return executable, env, pid_file


def _published_pids(pid_file: Path, count: int) -> list[int]:
    """Wait, bounded, for *count* published pids: a child that never publishes is a failure."""
    deadline = time.monotonic() + _CHILD_START_SECONDS
    published: list[int] = []
    while time.monotonic() < deadline:
        if pid_file.exists():
            published = [int(value) for value in pid_file.read_text(encoding="utf-8").split()]
            if len(published) >= count:
                return published
        time.sleep(0.02)
    raise AssertionError(
        f"the child published {len(published)} pids, not {count}, "
        f"within {_CHILD_START_SECONDS}s"
    )


def _assert_the_group_died_without_force(pid_file: Path) -> None:
    """Every pid the child published must exit ON ITS OWN: a forced kill is a survived interrupt.

    ``_reap_pid`` polls a pidfd, so this is a bounded wait for the death, never a fixed
    sleep, and it also collects the signalling helper and any zombie the container's PID 1
    has not taken. A killed grandchild stays a group MEMBER as a zombie until then, which
    is exactly what "gone" means here (it has exited and can run nothing).
    """
    written = _published_pids(pid_file, 2)
    assert _reap_pid(written[1], signal_first=False) is False, (
        "the interrupt left the group's grandchild running"
    )
    assert _reap_pid(written[0], signal_first=False) is False
    for pid in written[2:]:
        _reap_pid(pid, signal_first=False)


def test_run_cmd_captures_on_the_main_thread(monkeypatch):
    """The capture MUST be the main thread's: it is the only thread procio installs from.

    cli-extended 0.8.1's ``_SignalScope`` installs handlers from the main thread only, so
    the property this package relies on is not "a workaround exists" but "the call goes to
    the one thread that can honour a caller's handler" (CLI-EXT-51).

    A caller handler IS installed here on purpose: it is the shape CIU-234's branch keyed
    on, so restoring that branch makes this assertion the one that fails (the recorded
    thread is then a worker). Without it, a restored branch would simply not fire and this
    arm could never go red — a witness that cannot fail is not a witness.
    """
    seen: list[object] = []
    real = procutil.procio.run_capture

    def record(argv, **kwargs):
        seen.append(threading.current_thread())
        return real(argv, **kwargs)

    monkeypatch.setattr(procutil.procio, "run_capture", record)
    previous = signal.signal(signal.SIGTERM, lambda _signum, _frame: None)
    try:
        assert run_cmd(["sh", "-c", "printf ok"]).stdout == "ok"
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert seen == [threading.main_thread()]


@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the command timeout is a deadlock failsafe; the child's own signal decides the assertion",
    backlog="CIU-234",
)
@pytest.mark.parametrize("leader_exits", [False, True])
def test_a_callers_raising_sigterm_handler_survives_and_the_child_dies(
    tmp_path, leader_exits,
):
    """Arm 1 (CIU-232): a caller's own RAISING SIGTERM handler survives, and the child dies.

    ``leader_exits`` is the descendant shape CIU-220 is about: the leader tears down the
    moment it has signalled, and only a backgroundised grandchild -- still holding both
    pipes -- is left in the group, so a reap that re-derived the group after the fact would
    signal nothing. The call runs on the MAIN thread, so procio leaves the caller's handler
    alone (CLI-EXT-51) and reaps the group in its own exception arm (CIU-234). ``received``
    is the proof the caller's handler ran; the pidfd oracle is the proof nothing outlived it.
    """
    executable, env, pid_file = _interrupting_child(
        tmp_path, signum=signal.SIGTERM, leader_exits=leader_exits,
    )
    received: list[int] = []

    def interrupt(signum, _frame):
        received.append(signum)
        raise _InterruptedByTheChildsSignal("the caller's own SIGTERM handler raised")

    previous = signal.signal(signal.SIGTERM, interrupt)
    try:
        with pytest.raises(_InterruptedByTheChildsSignal):
            run_cmd(
                [str(executable)], timeout=_TERMINATION_HANDLER_TIMEOUT_SECONDS, env=env
            )
    finally:
        signal.signal(signal.SIGTERM, previous)

    assert received == [signal.SIGTERM]
    _assert_the_group_died_without_force(pid_file)


@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the command timeout is a deadlock failsafe; the child's own signal decides the assertion",
    backlog="CIU-234",
)
@pytest.mark.parametrize("leader_exits", [False, True])
def test_a_keyboard_interrupt_mid_capture_leaves_no_child(tmp_path, leader_exits):
    """Arm 3 (CIU-234's exact symptom): a ``KeyboardInterrupt`` mid-capture leaves no child.

    No caller handler is installed, so SIGINT's DEFAULT disposition is procio's to take
    over: the scope raises the ``KeyboardInterrupt`` itself and reaps the group before it
    propagates. CIU-234's symptom needed a helper thread to exist at all; the capture is the
    main thread's now, and the pidfd oracle is what says the group still died.
    """
    executable, env, pid_file = _interrupting_child(
        tmp_path, signum=signal.SIGINT, leader_exits=leader_exits,
    )
    # Pinned explicitly: this arm is about the DEFAULT disposition, so a plugin that
    # installed its own SIGINT handler must not silently turn it into a different arm.
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            run_cmd(
                [str(executable)], timeout=_TERMINATION_HANDLER_TIMEOUT_SECONDS, env=env
            )
    finally:
        signal.signal(signal.SIGINT, previous)

    _assert_the_group_died_without_force(pid_file)


@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the command timeout is a deadlock failsafe; the child's own signal decides the assertion",
    backlog="CIU-234",
)
def test_a_no_handler_capture_still_reaps_on_the_default_disposition(tmp_path):
    """Arm 4: the common case -- no caller handler -- keeps procio's own disposition.

    A plain no-handler capture returning normally is witnessed by
    ``test_run_cmd_keeps_text_input_and_replacement_decoding``; this arm is the other half
    of "still works": with the DEFAULT disposition the scope takes SIGTERM over, the child
    group dies, and ciu ends like a step (143) exactly as it did before the workaround.
    """
    executable, env, pid_file = _interrupting_child(
        tmp_path, signum=signal.SIGTERM, leader_exits=False,
    )
    previous = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    try:
        with pytest.raises(SystemExit) as exited:
            run_cmd(
                [str(executable)], timeout=_TERMINATION_HANDLER_TIMEOUT_SECONDS, env=env
            )
    finally:
        signal.signal(signal.SIGTERM, previous)

    assert exited.value.code == 128 + signal.SIGTERM
    _assert_the_group_died_without_force(pid_file)


@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the 60s capture bound and the 30s wait are deadlock failsafes; the child's exit status decides the assertion",
    backlog="CIU-234",
)
def test_a_sigterm_to_ciu_during_a_capture_ends_ciu_like_a_step(tmp_path):
    """Arm 2: SIGTERM delivered TO ciu ends it like a step, and no child group outlives it.

    This is the CIU/CLI-EXT contract S8.1b pins, measured on a real ciu process rather
    than on the test's own thread: the default disposition becomes ``SystemExit(143)``
    inside ``run_capture``, the group is reaped, and the process exits 143 -- not 0, and
    not 143 with a surviving grandchild.
    """
    executable, env, pid_file = _interrupting_child(
        tmp_path, signum=signal.SIGTERM, leader_exits=False, self_signal=False,
    )
    env["PYTHONPATH"] = os.pathsep.join(
        filter(
            None,
            [str(Path(engine.__file__).resolve().parent.parent), env.get("PYTHONPATH")],
        )
    )
    captured = subprocess.Popen(
        [sys.executable, "-c", _CIU_CHILD_CAPTURE, str(executable)], env=env,
    )
    try:
        _published_pids(pid_file, 2)
        captured.send_signal(signal.SIGTERM)
        returncode = captured.wait(timeout=_CHILD_START_SECONDS)
    finally:
        if captured.poll() is None:  # a witnesses-only cleanup, never the happy path
            captured.kill()
            captured.wait()

    assert returncode == 128 + signal.SIGTERM
    _assert_the_group_died_without_force(pid_file)


def test_malformed_utf8_in_streamed_output_is_replacement_text_and_success(
    tmp_path, monkeypatch
):
    _docker, env = _fake_docker(
        tmp_path,
        "printf 'malformed: \\377\\n'\nexit 0",
    )
    monkeypatch.setattr(
        engine, "verify_workspace_runtime_network", lambda _root: None
    )

    result = engine.execute_docker_compose_with_logs(
        ["-f", "ciu.compose.yml"],
        cwd=tmp_path,
        env=env,
        project="ciu-220-project",
        repo_root=tmp_path,
    )

    assert result == {
        "status": "success",
        "message": "",
        "stdout": "malformed: \ufffd\n",
    }

def test_run_cmd_keeps_text_input_and_replacement_decoding():
    assert run_cmd(["cat"], input="hello").stdout == "hello"
    assert run_cmd(["sh", "-c", "printf '\\377'"]).stdout == "\ufffd"
    assert run_cmd(["sh", "-c", "printf 'a\\r\\nb\\rc\\n'"]).stdout == "a\nb\nc\n"
    assert procutil._decode_output(None) is None


def test_run_cmd_binary_returns_the_childs_exact_bytes():
    """`binary=True` is the arm a caller that judges BYTES must take.

    The text arm is what the committed-root marker grammar refuses to be
    subject to: a NUL byte survives a decode but invalid UTF-8 becomes U+FFFD,
    which would turn that grammar's hard refusal into acceptance.
    """
    result = run_cmd(["sh", "-c", "printf 'a\\000b\\377'"], binary=True)

    assert result.stdout == b"a\x00b\xff"
    assert isinstance(result.stderr, bytes)
    assert run_cmd(["sh", "-c", "printf 'a\\000b\\377'"]).stdout == "a\x00b\ufffd"


@pytest.mark.requires_contained_cgroup
@pytest.mark.estate_allow(
    "short-timeout",
    reason="the command timeout is a deadlock failsafe; the real-child signal handshake decides the assertion",
    backlog="CIU-232",
)
@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
def test_run_cmd_preserves_a_python_callers_termination_handler(signum):
    received: list[int] = []

    def record(signum, _frame):
        received.append(signum)

    previous = signal.signal(signum, record)
    signal_name = signal.Signals(signum).name.removeprefix("SIG")
    try:
        result = run_cmd(
            ["sh", "-c", f"kill -s {signal_name} $PPID; sleep 0.3; echo ok"],
            timeout=10,
        )
    finally:
        signal.signal(signum, previous)

    assert received == [signum]
    assert result.returncode == 0
    assert result.stdout == "ok\n"

def test_compose_watchdog_maps_to_error_and_prints_the_pre_signal_process_tree(
    tmp_path, monkeypatch, capsys
):
    report = engine.procio.WatchdogReport(
        "docker",
        engine.COMPOSE_UP_NO_PROGRESS_SECONDS,
        "waiting\n",
        (
            engine.procio.ProcessEntry(4321, 1, "S", 4321, "docker compose up -d"),
        ),
        (),
    )

    def timed_out(_argv, **_kwargs):
        return engine.procio.StreamResult(
            -15, "watchdog", (), None, "waiting\n", report,
        )

    monkeypatch.setattr(engine, "verify_workspace_runtime_network", lambda _root: None)
    monkeypatch.setattr(engine.procio, "run_streaming", timed_out)

    result = engine.execute_docker_compose_with_logs(
        ["-f", "ciu.compose.yml"],
        cwd=tmp_path,
        project="ciu-220-project",
        repo_root=tmp_path,
    )
    console = capsys.readouterr().out

    assert result["status"] == "error"
    assert result["message"] == report.render("COMPOSE_UP_NO_PROGRESS_SECONDS")
    assert f"  {report.tree_lines[0]}\n" in console

_UNBOUNDED_EXCEPTIONS = {
    ("cli.py", "_bake", "subprocess.call", 0): "Buildx's real build inherits terminal stdio, so there is no output pipe to drain.",
    ("dev.py", "run_dev", "subprocess.call", 0): "The HMR loop inherits terminal stdio so interactive input and output stay attached.",
    ("transport_ssh.py", "_ssh_exec_subprocess", "subprocess.run", 0): "SSH execution inherits terminal stdio so prompts and Ctrl-C stay attached.",
    ("transport_ssh.py", "_ssh_probe_subprocess", "subprocess.Popen", 0): "Popen has no timeout argument; this SSH probe streams empty stdin under an absolute deadline and enforces a combined output cap.",
    ("transport_ssh.py", "ssh_sync", "subprocess.run", 0): "rsync inherits terminal stdio for progress and terminal signal delivery.",
    ("transport_ssh.py", "scp_file", "subprocess.run", 0): "scp inherits terminal stdio for progress and terminal signal delivery.",
    ("worktree.py", "_generate_env_in", "subprocess.run", 0): "Env generation inherits terminal stdio to preserve the child verb's I/O contract.",
    ("worktree.py", "_run_cleanup_child", "subprocess.run", 0): "Non-JSON cleanup inherits terminal stdio so the child owns its visible output.",
    ("worktree.py", "_run_child", "subprocess.run", 0): "Worktree start inherits terminal stdio to preserve the child's signal and output contract.",
    ("workspace_env.py", "update_cert_permissions", "subprocess.run", 0): "Certificate updates inherit terminal stdio so the privileged child reports directly.",
    ("procutil.py", "popen", "subprocess.Popen", 0): "The long-lived run primitive exposes its streams to the caller; only procutil.run_cmd captures.",
}

_POPEN_CALL_SITES = {
    ("oneshot.py", "_run_foreground", "procutil.popen", 0): "stdout=<inherited>",
}

_BOUNDED_EXCEPTIONS = {
    ("deploy_pkg/health.py", "probe_image_tools", "subprocess.run", 0): "Image-config inspection uses the caller timeout (default 20 s).",
    ("deploy_pkg/health.py", "probe_image_tools", "subprocess.run", 1): "The image tool probe uses the caller timeout (default 20 s).",
    ("doctor.py", "_probe", "subprocess.run", 0): "Doctor probes use the explicit 20-second _PROBE_TIMEOUT_SECONDS bound.",
    ("governance.py", "detect_device", "subprocess.run", 0): "Filesystem device discovery has an explicit 5-second timeout.",
    ("governance.py", "check_slice_unit", "subprocess.run", 0): "The systemd slice preflight has an explicit 5-second timeout.",
    ("governance.py", "check_slice_memory_min", "subprocess.run", 0): "The MemoryMin preflight has an explicit 5-second timeout.",
    ("governance.py", "set_scope_memory_min", "subprocess.run", 0): "The runtime systemd update has an explicit 10-second timeout.",
    ("governance.py", "select_fio_engine", "subprocess.run", 0): "The fio capability probe has an explicit 10-second timeout.",
    ("governance.py", "run_iops_baseline", "subprocess.run", 0): "The fio baseline is bounded by measured runtime plus 120 seconds.",
    ("ksm.py", "build", "subprocess.run", 0): "The shim compiler uses the exported 300-second BUILD_TIMEOUT_SECONDS.",
    ("ksm.py", "build_wrapper", "subprocess.run", 0): "The wrapper compiler uses the exported 300-second BUILD_TIMEOUT_SECONDS.",
    ("ksm.py", "image_entrypoint", "subprocess.run", 0): "The image entrypoint query has an explicit 30-second timeout.",
    ("procutil.py", "run_cmd", "subprocess.run", 0): "capture=False preserves inherited terminal stdio, so there is no pipe to drain.",
}

def _enclosing_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    names: list[str] = []
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(current.name)
        current = parents.get(current)
    return ".".join(reversed(names)) or "<module>"

def _resolved_call_name(node: ast.expr, aliases: dict[str, str]) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(aliases.get(node.id, node.id))
    return ".".join(reversed(parts))

def _direct_subprocess_calls(
    src_root: Path,
) -> tuple[set[tuple[str, str, str, int]], set[tuple[str, str, str, int]]]:
    """Return ``(all_calls, calls_without_a_timeout_keyword)``."""
    names = {"run", "Popen", "call", "check_call", "check_output"}
    found: set[tuple[str, str, str, int]] = set()
    unbounded: set[tuple[str, str, str, int]] = set()
    for path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {
            child: parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }
        aliases: dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    if item.name == "subprocess":
                        aliases[item.asname or item.name] = "subprocess"
            elif isinstance(node, ast.ImportFrom) and node.module == "subprocess":
                for item in node.names:
                    aliases[item.asname or item.name] = f"subprocess.{item.name}"
        ordinals: Counter[tuple[str, str, str]] = Counter()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            resolved = _resolved_call_name(node.func, aliases)
            if resolved.startswith("subprocess.") and resolved.rsplit(".", 1)[-1] in names:
                callee = resolved
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "communicate":
                callee = "communicate"
            else:
                continue
            family = (
                str(path.relative_to(src_root)),
                _enclosing_name(node, parents),
                callee,
            )
            key = (*family, ordinals[family])
            found.add(key)
            if not any(keyword.arg == "timeout" for keyword in node.keywords):
                unbounded.add(key)
            ordinals[family] += 1
    return found, unbounded


def _procutil_popen_call_sites(
    src_root: Path,
) -> dict[tuple[str, str, str, int], str]:
    """Find every ``procutil.popen`` call and its ``stdout=`` value."""
    found: dict[tuple[str, str, str, int], str] = {}
    for path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: parent for parent in ast.walk(tree)
                   for child in ast.iter_child_nodes(parent)}
        ordinals: Counter[tuple[str, str, str]] = Counter()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            resolved = _resolved_call_name(node.func, {})
            if not resolved.endswith(".popen") and resolved != "popen":
                continue
            stdout = next(
                (keyword.value for keyword in node.keywords if keyword.arg == "stdout"), None,
            )
            family = (str(path.relative_to(src_root)), _enclosing_name(node, parents), resolved)
            key = (*family, ordinals[family])
            found[key] = ("stdout=<inherited>" if stdout is None
                          else f"stdout={ast.unparse(stdout)}")
            ordinals[family] += 1
    return found


def _run_cmd_subprocess_run_keywords(src_root: Path) -> list[set[str]]:
    """Return keyword names on each ``subprocess.run`` call inside ``run_cmd``."""
    tree = ast.parse((src_root / "procutil.py").read_text(encoding="utf-8"))
    run_cmd = next(node for node in tree.body if getattr(node, "name", None) == "run_cmd")
    return [
        {keyword.arg for keyword in node.keywords if keyword.arg is not None}
        for node in ast.walk(run_cmd)
        if isinstance(node, ast.Call) and _resolved_call_name(node.func, {}) == "subprocess.run"
    ]


def test_every_remaining_direct_subprocess_call_is_an_explicit_exception():
    src_root = Path(engine.__file__).resolve().parent
    found, unbounded = _direct_subprocess_calls(src_root)
    expected = set(_UNBOUNDED_EXCEPTIONS) | set(_BOUNDED_EXCEPTIONS)

    missing = sorted(found - expected)
    stale = sorted(expected - found)
    misclassified = sorted(unbounded ^ set(_UNBOUNDED_EXCEPTIONS))
    assert not missing, (
        "new direct subprocess call(s) need an explicit one-line justification: "
        f"{missing}"
    )
    assert not stale, (
        "guard exception(s) no longer describe a direct subprocess call: "
        f"{stale}"
    )
    assert not misclassified, (
        "direct calls are in the wrong bound exception table: "
        f"{misclassified}"
    )


def test_run_cmd_and_procutil_popen_keep_their_stream_contracts_structural():
    src_root = Path(engine.__file__).resolve().parent

    run_keywords = _run_cmd_subprocess_run_keywords(src_root)
    assert len(run_keywords) == 1
    assert "capture_output" not in run_keywords[0]
    assert "stdout" not in run_keywords[0]
    assert _procutil_popen_call_sites(src_root) == _POPEN_CALL_SITES
