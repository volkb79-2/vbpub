#!/usr/bin/env python3
"""Measure the hostobs probe's own CPU cost over a tick stream, and print it as one block.

HOB-99. This is the re-runnable recipe behind `docs/OBSERVED-OVERHEAD.md`: it starts an
activated probe over the **container's own cgroup-namespace root**, subscribes the release
`watch` example for `--ticks` one-second tick **intervals**, samples `/proc/<pid>/stat` (fields
14 and 15, `utime`+`stime`) when the first and the last tick block arrive, asks the probe for
`status` once, sends `SIGTERM`, and judges the transcript with `tools/live-demo.py`'s own
`assess()` rules (imported, never re-implemented and never loosened).

Why the container's own root: inside a container whose cgroup namespace is private,
`/sys/fs/cgroup` is that container's cgroup (`/proc/self/cgroup` says `0::/`), so the walk sees
one entity, `/`. Binding the host's tree instead produces a busy target whose row count changes
mid-run and whose verdict is a correct `FAIL` ("tick seq=N has ... rows where the first tick has
..."): the recipe must obtain a quiet tree, not explain a busy one away.

Why the block carries two CPU figures: on that root, the entity `/` is the *container cgroup*,
which holds the probe, the two clients and this tool, so a probe-reported `cpu.usage_usec` delta
is not the probe's cost. The probe's own cost is its process `(utime+stime)` delta, and that is
the figure HOB-99 asks for. Both are printed with their scope, and `status.tick.scan_ms` (the
status verb only; it is not in the tick stream) is printed beside them.

This sends `SIGTERM` to a child it started, so it runs only in the `tools/dev` container or a
lane container. The Rust gate/dev image marker is checked before any process starts, and the
gate's quiet-tree condition is checked before the probe is spawned. Every number is read; a
missing fact is a refusal that names it, never a zero and never a guess.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import select
import signal
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(__file__).resolve().parent

# The imports below load sibling source and the reference client from the mounted checkout; keep the
# judged tree bytecode-free however the tool is invoked (the lanes mount it read/write and check it
# stays clean).
sys.dont_write_bytecode = True

#: The Rust gate/dev image marker `tools/live-demo.py` checks; the same fact and message shape.
CONTAINER_MARKER = Path("/usr/local/share/hostobs-Cargo.lock.registry-sha256")
#: The proc filesystem the pid and stat readings come from; `--proc-root` overrides it (tests
#: pass a fixture tree).
DEFAULT_PROC_ROOT = Path("/proc")
#: Confirming the probe's pid is BOUNDED OBSERVATION, never one instantaneous read: live-demo's
#: spawner is `sh` and the `exec` that becomes the probe happens after `Popen` returns, so the
#: spawner pid may name `sh` for a moment and the probe may not be the spawner at all.
PROBE_PID_CONFIRM_MS = 2000
PROBE_PID_STEP_MS = 50
#: How deep the descendant scan goes when the spawner does not become the probe itself.
PROBE_PID_SCAN_DEPTH = 4
PROBE_PID_SHAPES = ("exec-in-place", "child-of-spawner")
WATCH_TIMEOUT_FLOOR_S = 20
PROBE_STOP_S = 10
#: The observe stream has to carry the probe's own counter as well as the cgroup CPU counter.
OBSERVE_SELECTION = (
    '{"entities":[{"all":true}],"metrics":["cpu.usage_usec","probe.ticks_skipped"]}'
)
STATUS_TIMEOUT_S = 10
STATUS_SECTION = "=== status ==="
PROC_SECTION = "=== proc stat ==="
IDENTITY_SECTION = "=== probe identity ==="
#: The probe file and its SHA-256, the fact that says which build this block measured.
BINARY_SECTION = "=== probe binary ==="


def load_live_demo():
    """Import the sibling harness; its `assess()` is the verdict rule, not a copy of it."""
    path = TOOLS / "live-demo.py"
    spec = importlib.util.spec_from_file_location("hostobs_live_demo", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DEMO = load_live_demo()


class Arguments:
    def __init__(
        self,
        probe: Path,
        watch: Path,
        ticks: int,
        cgroup_root: Path,
        proc_root: Path,
        out: Path | None,
    ):
        self.probe = probe
        self.watch = watch
        self.ticks = ticks
        self.cgroup_root = cgroup_root
        self.proc_root = proc_root
        self.out = out


@dataclass(frozen=True)
class Measurement:
    kernel: str
    cpu_model: str
    probe_path: str
    probe_sha256: str
    tick_ms: int
    ticks: int
    wall_s: float
    cgroup_cpu_usec: int
    proc_cpu_usec: int
    cpu_per_tick_us: int
    scan_ms: int
    status_seq: int
    skipped_values: list[int]
    scope: str


@dataclass(frozen=True)
class Refusal:
    reason: str


def usage_error(message: str) -> int:
    print(f"hob99-overhead: {message}", file=sys.stderr)
    return 2


def parse_args(argv: list[str]) -> Arguments | int:
    values: dict[str, str] = {}
    known = {"--probe", "--watch", "--ticks", "--cgroup-root", "--proc-root", "--out"}
    index = 0
    while index < len(argv):
        option = argv[index]
        if option not in known:
            return usage_error(f"unknown argument {option!r}")
        if option in values:
            return usage_error(f"{option} may be given once")
        index += 1
        if index >= len(argv):
            return usage_error(f"{option} requires a value")
        values[option] = argv[index]
        index += 1
    for required in ("--probe", "--watch"):
        if required not in values:
            return usage_error(f"{required} is required")
    raw_ticks = values.get("--ticks", "60")
    try:
        ticks = int(raw_ticks)
    except ValueError:
        return usage_error(f"invalid tick count {raw_ticks!r}")
    if ticks <= 0:
        return usage_error("--ticks must be greater than zero")
    probe = Path(values["--probe"]).resolve()
    watch = Path(values["--watch"]).resolve()
    for label, path in (("probe", probe), ("watch", watch)):
        if not path.is_file() or not os.access(path, os.X_OK):
            return usage_error(f"--{label} must name an executable file: {path}")
    cgroup_root = Path(values.get("--cgroup-root", "/sys/fs/cgroup"))
    if not cgroup_root.is_absolute() or not cgroup_root.is_dir():
        return usage_error(f"--cgroup-root must name an existing absolute directory: {cgroup_root}")
    proc_root = Path(values.get("--proc-root", str(DEFAULT_PROC_ROOT)))
    if not proc_root.is_absolute() or not proc_root.is_dir():
        return usage_error(f"--proc-root must name an existing absolute directory: {proc_root}")
    out = Path(values["--out"]) if "--out" in values else None
    return Arguments(probe, watch, ticks, cgroup_root, proc_root, out)


def self_cgroup(proc_root: Path = DEFAULT_PROC_ROOT) -> str | None:
    """The run's cgroup v2 membership path from `<proc_root>/self/cgroup`, or None."""
    try:
        text = (proc_root / "self" / "cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            return line[3:]
    return None


def quiet_tree_refusal(proc_root: Path = DEFAULT_PROC_ROOT) -> str | None:
    """The gate's own-tree condition, checked before any probe process exists.

    A container with a private cgroup namespace reports `0::/`, and its `/sys/fs/cgroup` is that
    container's cgroup: one entity, constant row counts. Anything else is a busy or shared tree
    whose row count can change mid-run; live-demo's assess() would then (correctly) fail it, so
    this refuses to start rather than measuring a tree the recipe says it does not measure.
    """
    found = self_cgroup(proc_root)
    if found is None:
        return (
            f"cannot read {proc_root / 'self' / 'cgroup'}, so the cgroup-namespace root is "
            "unknown; bind /sys/fs/cgroup only inside a container whose own root is the target"
        )
    if found != "/":
        return (
            f"{proc_root / 'self' / 'cgroup'} says 0::{found}, not 0::/; the measurement needs "
            "the container's own cgroup-namespace root as a quiet tree (one entity), and a "
            "shared tree's row count changes mid-run"
        )
    return None


def file_sha256(path: Path) -> str:
    """The SHA-256 of a file's bytes, in lowercase hex; an unreadable file raises OSError."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stream_observe(
    watch: Path,
    path: Path,
    blocks: int,
    timeout_s: int,
    on_block,
) -> tuple[list[str], str, int, bool]:
    """Run `watch` for `blocks` observe blocks, calling `on_block(index, seq)` at each boundary."""
    command = [
        str(watch),
        "--socket",
        str(path),
        "--level",
        "observe",
        "--ticks",
        str(blocks),
        "--selection",
        OBSERVE_SELECTION,
    ]
    child = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    stderr_chunks: list[bytes] = []

    def drain(pipe) -> None:
        while True:
            chunk = pipe.read(65536)
            if not chunk:
                return
            stderr_chunks.append(chunk)

    thread = threading.Thread(target=drain, args=(child.stderr,), daemon=True)
    thread.start()
    lines: list[str] = []
    seen: set[str] = set()
    buffer = b""
    timed_out = False
    deadline = time.monotonic() + timeout_s
    fd = child.stdout.fileno()

    def handle(line: str) -> None:
        lines.append(line)
        if not line.startswith("tick\t"):
            return
        seq = DEMO.field(line, "seq")
        if seq is None or seq in seen:
            return
        seen.add(seq)
        on_block(len(seen), seq)

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break
        ready, _, _ = select.select([fd], [], [], remaining)
        if not ready:
            timed_out = True
            break
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        buffer += chunk
        while b"\n" in buffer:
            raw, _, buffer = buffer.partition(b"\n")
            handle(raw.decode("utf-8", "replace"))
    if buffer:
        handle(buffer.decode("utf-8", "replace"))
    try:
        child.wait(timeout=max(1.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        child.terminate()
        try:
            child.wait(timeout=PROBE_STOP_S)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        timed_out = True
    thread.join(timeout=PROBE_STOP_S)
    stderr = b"".join(stderr_chunks).decode("utf-8", "replace")
    if timed_out:
        stderr += f"watch timed out after {timeout_s}s\n"
    return lines, stderr, child.returncode, timed_out


def sample_proc(pid: int, proc_root: Path = DEFAULT_PROC_ROOT) -> dict[str, object]:
    """`<proc_root>/<pid>/stat` field 14 (`utime`) and 15 (`stime`), in clock ticks."""
    stat = proc_root / str(pid) / "stat"
    try:
        text = stat.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return {"error": f"cannot read {stat}: {error}"}
    close = text.rfind(")")
    if close < 0:
        return {"error": f"{stat} has no comm field: {text[:80]!r}"}
    rest = text[close + 2 :].split()
    if len(rest) < 13:
        return {"error": f"{stat} has {len(rest)} fields after comm, expected 13+"}
    try:
        utime = int(rest[11])
        stime = int(rest[12])
    except ValueError:
        return {"error": f"{stat} carries non-integer utime/stime: {rest[11:13]!r}"}
    try:
        hz = int(os.sysconf("SC_CLK_TCK"))
    except (ValueError, OSError) as error:
        return {"error": f"cannot read the clock ticks per second (SC_CLK_TCK): {error}"}
    if hz <= 0:
        return {"error": f"SC_CLK_TCK is {hz}, not a positive tick rate"}
    return {
        "pid": pid,
        "utime": utime,
        "stime": stime,
        "hz": hz,
        "mono_ns": time.monotonic_ns(),
    }


def proc_line(label: str, sample: dict[str, object]) -> str:
    if "error" in sample:
        return f"{label}\terror={sample['error']}"
    return (
        f"{label}\tpid={sample['pid']}\tutime={sample['utime']}\tstime={sample['stime']}"
        f"\thz={sample['hz']}\tmono_ns={sample['mono_ns']}"
    )


@dataclass(frozen=True)
class PidResolution:
    """The confirmed probe pid, the shape that produced it, and the facts that proved it."""

    pid: int
    shape: str
    spawner: int
    #: The **first** `argv[0]` read from the spawner, which is the raced value (`sh` when the
    #: shell has not exec'd yet). It is the evidence that the confirmation saw a race at all; the
    #: confirmed pid's own cmdline is the fact that proves the shape.
    observed_argv0: str | None
    #: What the first read produced: `read`, `empty` (the kernel's in-exec window) or `unread`.
    #: `observed_argv0` is None for the last two, and the block names which one it was.
    observed_state: str
    cmdline: str
    attempts: int


def read_argv(pid: int, proc_root: Path = DEFAULT_PROC_ROOT) -> list[str] | None:
    """One pid's argv from `<proc_root>/<pid>/cmdline`, or None when it cannot be read."""
    try:
        raw = (proc_root / str(pid) / "cmdline").read_bytes()
    except OSError:
        return None
    argv = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
    return argv or None


def read_argv_detail(pid: int, proc_root: Path = DEFAULT_PROC_ROOT) -> tuple[list[str] | None, str]:
    """One pid's argv plus what the read produced.

    `read` is a non-empty argv, `empty` is a `cmdline` that was read and carries no argument
    (the kernel's own in-exec window, before the new image is installed), and `unread` is a
    file that could not be read at all. Folding the first two together would report a
    successful read of nothing as a failed read.
    """
    try:
        raw = (proc_root / str(pid) / "cmdline").read_bytes()
    except OSError:
        return None, "unread"
    argv = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
    return (argv, "read") if argv else (None, "empty")


def observed_token(resolution: "PidResolution") -> str:
    """The block's `observed_argv0` value: the read argv, or which read produced nothing.

    `<empty>` is a `cmdline` that was read during the kernel's in-exec window and carried no
    argument; `<unread>` is a file that could not be read. Reporting both as unread would claim
    a failed read that did not happen, and reporting `<empty>` as a value would invent one.
    """
    if resolution.observed_argv0 is not None:
        return shlex.quote(resolution.observed_argv0)
    return "<empty>" if resolution.observed_state == "empty" else "<unread>"


def names_probe(argv: list[str] | None, probe: Path) -> bool:
    """Whether an argv is this probe: its argv[0] resolves to the `--probe` path."""
    return bool(argv) and Path(argv[0]).resolve() == probe


def descendants(proc_root: Path, pid: int) -> tuple[list[int], bool]:
    """The pids in this pid's `task/<tid>/children` files, and whether any file was readable."""
    task = proc_root / str(pid) / "task"
    try:
        tids = sorted(os.listdir(task))
    except OSError:
        return [], False
    out: list[int] = []
    readable = False
    for tid in tids:
        if not str(tid).isdigit():
            continue
        try:
            text = (task / tid / "children").read_text(encoding="utf-8")
        except OSError:
            continue
        readable = True
        for word in text.split():
            if word.isdigit():
                out.append(int(word))
    return out, readable


def resolve_probe_pid(
    spawner_pid: int,
    probe: Path,
    *,
    proc_root: Path = DEFAULT_PROC_ROOT,
    confirm_ms: int = PROBE_PID_CONFIRM_MS,
    wait=time.sleep,
) -> PidResolution | Refusal:
    """Confirm which pid is the probe, by bounded observation and then a descendant scan.

    `live-demo.py`'s spawner is `sh`, and its `exec` happens after `Popen` returns, so a single
    read of `<proc_root>/<spawner>/cmdline` races: it may name `sh` for a moment, or the shell
    may never replace itself and the probe is a child instead. This polls the spawner for
    `confirm_ms` in `PROBE_PID_STEP_MS` steps (`exec-in-place`), and only then walks the
    spawner's `task/<tid>/children` to `PROBE_PID_SCAN_DEPTH` levels (`child-of-spawner`). A
    shape is believed only when a cmdline names the probe; when neither does, the refusal names
    both facts the observation produced. `wait` is the polling wait (tests inject a rewrite of the
    fixture cmdline); `proc_root` defaults to the real `/proc`.
    """
    observed: str | None = None
    #: The first read is the fact that shows the race; the last read is what a refusal reports.
    first_observed: str | None = None
    first_state = "unread"
    attempts = 0
    deadline = time.monotonic() + confirm_ms / 1000
    while True:
        argv, state = read_argv_detail(spawner_pid, proc_root)
        observed = argv[0] if argv else None
        if attempts == 0:
            first_observed, first_state = observed, state
        attempts += 1
        if names_probe(argv, probe):
            return PidResolution(
                pid=spawner_pid,
                shape="exec-in-place",
                spawner=spawner_pid,
                observed_argv0=first_observed,
                observed_state=first_state,
                cmdline=" ".join(argv or []),
                attempts=attempts,
            )
        if time.monotonic() >= deadline:
            break
        wait(PROBE_PID_STEP_MS / 1000)

    queue = [(spawner_pid, 0)]
    seen = {spawner_pid}
    examined = 0
    unreadable: list[int] = []
    while queue:
        pid, depth = queue.pop(0)
        children, readable = descendants(proc_root, pid)
        if not readable:
            unreadable.append(pid)
        for child in children:
            if child in seen:
                continue
            seen.add(child)
            examined += 1
            argv = read_argv(child, proc_root)
            if names_probe(argv, probe):
                return PidResolution(
                    pid=child,
                    shape="child-of-spawner",
                    spawner=spawner_pid,
                    observed_argv0=first_observed,
                    observed_state=first_state,
                    cmdline=" ".join(argv or []),
                    attempts=attempts,
                )
            if depth + 1 < PROBE_PID_SCAN_DEPTH:
                queue.append((child, depth + 1))
    scan = (
        f"descendant scan examined {examined} descendant(s) to depth {PROBE_PID_SCAN_DEPTH}, "
        f"none names {probe}"
    )
    if unreadable:
        scan += f"; no readable task/<tid>/children under {', '.join(map(str, unreadable))}"
    # The scan's own unreadable window cannot be closed by another scan, so the re-read below is
    # only the last, cheap chance to see the exec land.
    # One re-read AFTER the scan: the exec can land between the last poll and the descendant scan,
    # and a refusal must not outrun a fact that has since become true.
    attempts += 1
    argv = read_argv(spawner_pid, proc_root)
    if names_probe(argv, probe):
        return PidResolution(
            pid=spawner_pid,
            shape="exec-in-place",
            spawner=spawner_pid,
            observed_argv0=first_observed,
            observed_state=first_state,
            cmdline=" ".join(argv or []),
            attempts=attempts,
        )
    observed = argv[0] if argv else observed
    return Refusal(
        f"cannot confirm the probe pid for spawner {spawner_pid}: argv[0] read as {observed!r} "
        f"after {attempts} attempt(s) in {confirm_ms} ms; {scan}"
    )


def probe_still_resolves(pid: int, probe: Path, proc_root: Path) -> bool:
    """Whether this pid still exists and its cmdline still names the probe."""
    return (proc_root / str(pid)).exists() and names_probe(read_argv(pid, proc_root), probe)


def stop_probe(
    spawner, probe_pid: int, probe: Path, proc_root: Path, shape: str
) -> tuple[int | None, bool, list[str]]:
    """SIGTERM the confirmed probe, reap the spawner, and report what the stop could prove.

    Both shapes are stopped by the pid the run confirmed, never by pattern: `exec-in-place`
    signals the `Popen` handle itself (which only signals a still-running child), and
    `child-of-spawner` signals the descendant after re-reading its cmdline, so a recycled pid is
    never signalled. The spawner is then reaped within `PROBE_STOP_S`; the probe pid gets
    `PROBE_STOP_S` to disappear and is SIGKILLed only if it does not (a refusal fact, never a
    silent leftover).
    """
    notes: list[str] = [f"probe shape={shape}"]
    sent_sigterm = False
    if probe_pid == spawner.pid:
        if spawner.poll() is None:
            spawner.send_signal(signal.SIGTERM)
            sent_sigterm = True
    elif probe_still_resolves(probe_pid, probe, proc_root):
        os.kill(probe_pid, signal.SIGTERM)
        sent_sigterm = True
    else:
        notes.append(f"probe pid {probe_pid} no longer names the probe; nothing was signalled")
    try:
        spawner.wait(timeout=PROBE_STOP_S)
    except subprocess.TimeoutExpired:
        spawner.kill()
        spawner.wait()
        notes.append(f"the spawner did not exit within {PROBE_STOP_S}s and was killed")
    if shape == "child-of-spawner":
        deadline = time.monotonic() + PROBE_STOP_S
        while probe_still_resolves(probe_pid, probe, proc_root):
            if time.monotonic() >= deadline:
                notes.append(
                    f"probe pid {probe_pid} still present {PROBE_STOP_S}s after SIGTERM; SIGKILLed"
                )
                try:
                    os.kill(probe_pid, signal.SIGKILL)
                except OSError as error:
                    notes.append(f"cannot SIGKILL probe pid {probe_pid}: {error}")
                break
            time.sleep(PROBE_PID_STEP_MS / 1000)
        notes.append("exit status is the spawner's report of its foreground child")
    return spawner.returncode, sent_sigterm, notes


def stop_unconfirmed(spawner, probe: Path, proc_root: Path) -> list[str]:
    """Stop a spawner whose pid shape was not confirmed, and say what the cleanup could prove.

    The refusal already says no descendant's cmdline named the probe, but a scan whose
    `task/<tid>/children` files were unreadable proves nothing: in the forking-shell shape the
    probe may be an unseen descendant, and this function signals only the spawner it started.
    It therefore reports, as notes for the transcript and the refusal, whether the descendant
    scan was readable and whether any remaining descendant names the probe. It never scans an
    arbitrary `/proc` for the probe path (that could signal another run's probe), and it never
    claims a descendant cannot exist when it could not read the files that would say so.
    """
    notes = [f"probe shape=unconfirmed spawner={spawner.pid}"]
    if spawner.poll() is None:
        children, readable = descendants(proc_root, spawner.pid)
        if not readable:
            notes.append(
                f"cannot rule out a probe descendant: {proc_root}/{spawner.pid}/task/<tid>/"
                "children was unreadable, so only the spawner was signalled"
            )
        else:
            named = [
                child
                for child in children
                if names_probe(read_argv(child, proc_root), probe)
            ]
            if named:
                notes.append(
                    f"descendant(s) {', '.join(map(str, named))} name the probe; only the "
                    "spawner was signalled"
                )
            else:
                notes.append(
                    "the descendant scan was readable and no descendant names the probe"
                )
        spawner.send_signal(signal.SIGTERM)
    else:
        notes.append("the spawner had already exited; its descendants were not scanned")
    try:
        spawner.wait(timeout=PROBE_STOP_S)
    except subprocess.TimeoutExpired:
        spawner.kill()
        spawner.wait()
        notes.append(f"the spawner did not exit within {PROBE_STOP_S}s and was killed")
    return notes


def cpu_model(proc_root: Path = DEFAULT_PROC_ROOT) -> str:
    """The CPU model line of `<proc_root>/cpuinfo`, in the kernel's own spelling."""
    try:
        text = (proc_root / "cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for key in ("model name", "Model", "Processor", "Hardware", "cpu model"):
        for line in text.splitlines():
            name, separator, value = line.partition(":")
            if separator and name.strip() == key and value.strip():
                return value.strip()
    return ""


def typed_int(value: str | None) -> int | None:
    """`watch` prints a typed value (`U64(123)`); accept only an integer payload."""
    found = DEMO.numeric_value(value or "")
    if found is None or not float(found).is_integer():
        return None
    return int(found)


def json_error(text: str) -> str:
    try:
        json.loads(text)
    except json.JSONDecodeError as error:
        return str(error)
    return ""


def measure(
    transcript: str,
    requested_ticks: int,
    proc_root: Path = DEFAULT_PROC_ROOT,
) -> Measurement | Refusal:
    """Read the block's facts out of a transcript; refuse by name when one was not read.

    The stream rules are `live-demo.py`'s own `assess()` (imported above): exactly
    `requested_ticks + 1` observe blocks with consecutive sequences, constant row counts, the
    quality vocabulary, a genuine `cpu.usage_usec` change, and a probe that exited 0 on
    `SIGTERM`. This function only adds the facts that transcript does not already judge.
    """
    passed, reason = DEMO.assess(transcript, requested_ticks + 1)
    if not passed:
        return Refusal(reason)

    observe = DEMO.section(transcript, DEMO.WATCH_OBSERVE)
    hello = next((line for line in observe if line.startswith("hello\t")), None)
    if hello is None:
        return Refusal("the observe stream carries no hello line, so tick_ms was not read")
    raw_tick_ms = DEMO.field(hello, "tick_ms")
    if raw_tick_ms is None or not raw_tick_ms.isdigit() or int(raw_tick_ms) <= 0:
        return Refusal(f"the observe hello line carries no positive tick_ms: {hello!r}")
    tick_ms = int(raw_tick_ms)

    rows, error = DEMO.tick_rows(observe)
    if error is not None:
        return Refusal(error)
    sequence = DEMO.tick_sequence(rows)
    first_seq = sequence[0][0]
    last_seq = sequence[-1][0]
    # assess() already required exactly `requested_ticks + 1` blocks with consecutive sequences,
    # so this window spans exactly the requested interval count; it is measured, not assumed.
    intervals = last_seq - first_seq

    cpu: dict[str, dict[int, int]] = {}
    for seq, entity, metric, value, quality in rows:
        if metric != "cpu.usage_usec" or quality != "ok" or entity is None:
            continue
        parsed = typed_int(value)
        if parsed is not None:
            cpu.setdefault(entity, {})[seq] = parsed
    # The probe walks from the mounted root, so its own row is the label `/`; a child entity that
    # also moved is not the block's entity.
    values = cpu.get("/", {})
    if first_seq not in values or last_seq not in values:
        return Refusal(
            "the probe reported no ok cpu.usage_usec for entity / at both the first and the last "
            "tick, so the probe-reported cgroup CPU delta was not read"
        )
    entity = "/"
    first_value = values[first_seq]
    last_value = values[last_seq]
    cgroup_delta = last_value - first_value
    if cgroup_delta <= 0:
        return Refusal(
            f"cpu.usage_usec for entity / did not increase across the window "
            f"({first_value} -> {last_value}), so the window measured no CPU"
        )

    #: Entities with an `ok cpu.usage_usec` at BOTH the first and the last tick block, which is
    #: what the cgroup delta is taken over; an entity that only appeared mid-run does not count.
    entities = sum(
        1 for per_seq in cpu.values() if first_seq in per_seq and last_seq in per_seq
    )

    skipped: list[int] = []
    for _, _, metric, value, quality in rows:
        if metric != "probe.ticks_skipped" or quality != "ok":
            continue
        parsed = typed_int(value)
        if parsed is not None:
            skipped.append(parsed)
    if not skipped:
        return Refusal(
            "no probe.ticks_skipped value was read (the observe selection did not return it)"
        )
    skipped_values = sorted(set(skipped))
    if skipped_values != [0]:
        return Refusal(
            f"probe.ticks_skipped is not a well-fed 0: {skipped_values}; a skipped tick means "
            "the per-tick figure does not describe a continuous one-second window"
        )

    identity_lines = DEMO.section(transcript, IDENTITY_SECTION)
    identity = next((line for line in identity_lines if line.startswith("identity\t")), None)
    raw_pid = DEMO.field(identity or "", "pid")
    if raw_pid is None or not raw_pid.isdigit():
        return Refusal("the probe pid was not read: the probe identity line carries no pid")
    probe_pid = int(raw_pid)
    shape = DEMO.field(identity or "", "shape")
    if shape not in PROBE_PID_SHAPES:
        return Refusal(
            f"the probe identity does not name a confirmed pid shape: {shape!r}; the run proves "
            "either exec-in-place or child-of-spawner from the cmdlines it read"
        )
    spawner = DEMO.field(identity or "", "spawner") or ""
    if not spawner.isdigit():
        return Refusal("the spawner pid was not read: the probe identity line carries none")
    observed_argv0 = DEMO.field(identity or "", "observed_argv0")
    if observed_argv0 is None:
        return Refusal(
            "the identity line carries no observed_argv0, so the block cannot show whether the "
            "first /proc read raced the spawner; the resolver recorded it"
        )
    raw_attempts = DEMO.field(identity or "", "attempts")
    if raw_attempts is None or not raw_attempts.isdigit() or int(raw_attempts) < 1:
        return Refusal(
            f"the identity line carries no positive attempt count: {raw_attempts!r}; the "
            "resolver's confirmation attempts are its evidence"
        )
    pid_attempts = int(raw_attempts)

    proc = DEMO.section(transcript, PROC_SECTION)
    samples: dict[str, dict[str, str]] = {}
    for label in ("first", "last"):
        line = next((item for item in proc if item.startswith(f"{label}\t")), None)
        if line is None:
            return Refusal(f"the {label} /proc/<pid>/stat sample was not read")
        failure = DEMO.field(line, "error")
        if failure is not None:
            return Refusal(f"the {label} /proc/<pid>/stat sample was not read: {failure}")
        samples[label] = {
            key: (DEMO.field(line, key) or "")
            for key in ("pid", "utime", "stime", "hz", "mono_ns")
        }
    for label, fields in samples.items():
        for key, value in fields.items():
            if not value.isdigit():
                return Refusal(
                    f"the {label} /proc/<pid>/stat sample carries no integer {key}: {value!r}"
                )
    first = samples["first"]
    last = samples["last"]
    if int(first["pid"]) != probe_pid or int(last["pid"]) != probe_pid:
        return Refusal(
            f"the proc samples are pid {first['pid']} and {last['pid']}, not the probe pid "
            f"{probe_pid}; a replaced process would make the delta meaningless"
        )
    hz = int(first["hz"])
    if int(last["hz"]) != hz:
        return Refusal(f"the two proc samples disagree on the tick rate: {first['hz']} vs {last['hz']}")
    proc_ticks = (int(last["utime"]) - int(first["utime"])) + (
        int(last["stime"]) - int(first["stime"])
    )
    if proc_ticks <= 0:
        return Refusal(
            f"the probe process (utime+stime) did not increase across the window "
            f"({first['utime']}+{first['stime']} -> {last['utime']}+{last['stime']})"
        )
    proc_cpu_usec = proc_ticks * 1_000_000 // hz
    wall_ns = int(last["mono_ns"]) - int(first["mono_ns"])
    if wall_ns <= 0:
        return Refusal(f"the window's monotonic clock did not advance: {wall_ns} ns")
    wall_s = wall_ns / 1_000_000_000
    cpu_per_tick_us = proc_cpu_usec // intervals

    status_lines = DEMO.section(transcript, STATUS_SECTION)
    status_text = "\n".join(status_lines).strip()
    if not status_text:
        return Refusal("the probe's status reply was not read: the status section is empty")
    if status_text.startswith("error:"):
        return Refusal(f"the probe's status reply was not read: {status_text}")
    invalid = json_error(status_text)
    if invalid:
        return Refusal(f"the probe's status reply was not read: not JSON ({invalid})")
    reply = json.loads(status_text)
    if not isinstance(reply, dict):
        return Refusal(f"the probe's status reply is not an object: {status_text!r}")
    reply = reply.get("result", reply)
    tick = reply.get("tick") if isinstance(reply, dict) else None
    scan_ms = tick.get("scan_ms") if isinstance(tick, dict) else None
    if type(scan_ms) is not int or scan_ms < 0:
        return Refusal(
            f"the status reply carries no status.tick.scan_ms: {json.dumps(reply)[:200]}"
        )
    status_seq = tick.get("seq") if isinstance(tick, dict) else None
    if type(status_seq) is not int or status_seq < 0:
        return Refusal(
            f"the status reply carries no status.tick.seq: {json.dumps(reply)[:200]}"
        )
    if not first_seq <= status_seq <= last_seq:
        return Refusal(
            f"the status reply is from tick seq {status_seq}, outside the measured window "
            f"{first_seq}..{last_seq}; status.tick.scan_ms is not the measured window's figure"
        )

    kernel = os.uname().release
    if not kernel:
        return Refusal("the running kernel release was not read (os.uname().release is empty)")
    model = cpu_model(proc_root)
    if not model:
        return Refusal("the CPU model was not read: /proc/cpuinfo carries no model line")

    binary = DEMO.section(transcript, BINARY_SECTION)
    binary_path = next((line[len("path="):] for line in binary if line.startswith("path=")), None)
    if not binary_path:
        return Refusal(
            "the probe binary path was not read: the probe binary section carries no path="
        )
    binary_sha = next(
        (line[len("sha256="):] for line in binary if line.startswith("sha256=")), None
    )
    if binary_sha is None or len(binary_sha) != 64 or any(
        character not in "0123456789abcdef" for character in binary_sha
    ):
        return Refusal(
            f"the probe binary's SHA-256 was not read (got {binary_sha!r}), so the block cannot "
            "say which build it measured"
        )

    sampled_cgroup = self_cgroup(proc_root)
    scope = (
        f"entity={entity}"
        f" entities={entities}"
        f" sampled-cgroup={shlex.quote(sampled_cgroup) if sampled_cgroup is not None else '<unreadable>'}"
        f" block-contents=not-enumerated"
        f" process=probe(pid={probe_pid})"
        f" pid-shape={shape} spawner={spawner}"
        f" observed_argv0={observed_argv0} attempts={pid_attempts}"
        f" cpu.usage_usec={first_value}@seq{first_seq}->{last_value}@seq{last_seq}"
        f" proc_utime_stime={first['utime']}+{first['stime']}"
        f"->{last['utime']}+{last['stime']}"
        f" proc_hz={hz}"
        f" status_seq={status_seq}"
        f" observe_blocks={len(sequence)} seq={first_seq}..{last_seq} intervals={intervals}"
        f" cgroup_samples=first-and-last-delivered-tick"
        f" proc_samples=first-and-last-delivered-tick"
    )
    return Measurement(
        kernel=kernel,
        cpu_model=model,
        probe_path=binary_path,
        probe_sha256=binary_sha,
        tick_ms=tick_ms,
        ticks=intervals,
        wall_s=wall_s,
        cgroup_cpu_usec=cgroup_delta,
        proc_cpu_usec=proc_cpu_usec,
        cpu_per_tick_us=cpu_per_tick_us,
        scan_ms=scan_ms,
        status_seq=status_seq,
        skipped_values=skipped_values,
        scope=scope,
    )


def render(result: Measurement | Refusal) -> list[str]:
    """The machine-readable block, or the one refusal line naming the fact that was not read."""
    if isinstance(result, Refusal):
        return [f"HOB99_VERDICT FAIL {result.reason}"]
    measurement = result
    return [
        f"HOB99_KERNEL={measurement.kernel}",
        f"HOB99_CPU_MODEL={measurement.cpu_model}",
        f"HOB99_PROBE_PATH={measurement.probe_path}",
        f"HOB99_PROBE_SHA256={measurement.probe_sha256}",
        f"HOB99_TICK_MS={measurement.tick_ms}",
        f"HOB99_TICKS={measurement.ticks}",
        f"HOB99_WALL_S={measurement.wall_s:.3f}",
        f"HOB99_ENTITY_CPU_USEC={measurement.cgroup_cpu_usec}",
        f"HOB99_PROBE_PROC_CPU_USEC={measurement.proc_cpu_usec}",
        f"HOB99_PROBE_CPU_PER_TICK_US={measurement.cpu_per_tick_us}",
        f"HOB99_SCAN_MS={measurement.scan_ms}",
        f"HOB99_STATUS_SEQ={measurement.status_seq}",
        f"HOB99_TICKS_SKIPPED_VALUES={json.dumps(measurement.skipped_values)}",
        f"HOB99_SCOPE={measurement.scope}",
        "HOB99_VERDICT PASS",
    ]


def main(argv: list[str]) -> int:
    parsed = parse_args(argv)
    if isinstance(parsed, int):
        return parsed
    if not CONTAINER_MARKER.is_file():
        return usage_error(
            f"refusing outside a dev/lane container: marker {CONTAINER_MARKER} is absent"
        )
    refusal = quiet_tree_refusal(parsed.proc_root)
    if refusal is not None:
        return usage_error(f"refusing: {refusal}")
    transcript: list[str] = []
    first_sample: dict[str, object] | None = None
    last_sample: dict[str, object] | None = None
    confirmed: PidResolution | None = None
    with tempfile.TemporaryDirectory(prefix="hostobs-hob99-") as temporary:
        directory = Path(temporary)
        config = directory / "hostobsd.toml"
        probe_stderr = directory / "probe.stderr"
        child = None
        observe = None
        operator = None
        tmpfs_tiers = None
        try:
            # Read before the spawn: an unreadable probe is "nothing measured", not a run.
            probe_digest = file_sha256(parsed.probe)
            tmpfs_tiers = tempfile.TemporaryDirectory(
                prefix="hostobs-hob99-tiers-", dir="/dev/shm"
            )
            config.write_text(
                DEMO.config_text(parsed.cgroup_root, directory / "store", Path(tmpfs_tiers.name)),
                encoding="utf-8",
            )
            observe, observe_path = DEMO.listener(directory, "observe")
            operator, operator_path = DEMO.listener(directory, "operator")
            child = DEMO.spawn_probe(parsed.probe, config, observe, operator, probe_stderr)
            spawner_pid = child.pid
            resolution = resolve_probe_pid(
                spawner_pid, parsed.probe, proc_root=parsed.proc_root
            )
            if isinstance(resolution, Refusal):
                cleanup_notes = stop_unconfirmed(child, parsed.probe, parsed.proc_root)
                for note in cleanup_notes:
                    print(f"hob99-overhead: cleanup: {note}", file=sys.stderr)
                print(
                    f"hob99-overhead: refusing: {resolution.reason}; cleanup: "
                    + "; ".join(cleanup_notes),
                    file=sys.stderr,
                )
                # It has been stopped and reported above; the finally block must not stop it twice.
                child = None
                return 2
            confirmed = resolution
            pid = confirmed.pid
            observed = observed_token(confirmed)
            transcript.extend(
                [
                    BINARY_SECTION,
                    f"path={parsed.probe}",
                    f"sha256={probe_digest}",
                    "=== probe argv ===",
                    f"{parsed.probe} --config {config}",
                    "=== probe env (LISTEN_*) ===",
                    "LISTEN_FDS=2",
                    "LISTEN_FDNAMES=observe:operator",
                    # LISTEN_PID is the spawner's `$$`, which the probe inherits.
                    f"LISTEN_PID={spawner_pid}",
                    "=== /proc/self/cgroup ===",
                ]
            )
            try:
                transcript.extend(
                    (parsed.proc_root / "self" / "cgroup")
                    .read_text(encoding="utf-8")
                    .rstrip("\n")
                    .splitlines()
                )
            except OSError as error:
                transcript.append(
                    f"<cannot read {parsed.proc_root / 'self' / 'cgroup'}: {error}>"
                )
            transcript.extend(["=== config ===", config.read_text(encoding="utf-8").rstrip("\n")])
            transcript.extend(
                [
                    IDENTITY_SECTION,
                    f"identity\tpid={pid}\tspawner={spawner_pid}\tshape={confirmed.shape}"
                    f"\tobserved_argv0={observed}\tattempts={confirmed.attempts}"
                    f"\tcmdline={confirmed.cmdline}",
                ]
            )
            blocks = parsed.ticks + 1
            timeout_s = max(WATCH_TIMEOUT_FLOOR_S, blocks * 2 + 10)

            def on_block(index: int, seq: str) -> None:
                nonlocal first_sample, last_sample
                if index == 1:
                    first_sample = sample_proc(pid, parsed.proc_root)
                elif index == blocks:
                    last_sample = sample_proc(pid, parsed.proc_root)

            observe_lines, observe_stderr, observe_status, _ = stream_observe(
                parsed.watch, observe_path, blocks, timeout_s, on_block
            )
            transcript.append(DEMO.WATCH_OBSERVE)
            transcript.extend(observe_lines)
            if observe_stderr:
                transcript.append("watch stderr:")
                transcript.extend(observe_stderr.rstrip("\n").splitlines())
            transcript.append(f"watch exit: {observe_status}")
            # The status request goes out immediately after the last observe block, before the
            # operator watch: the reply's tick.seq is then inside the measured window, and
            # `measure()` refuses it otherwise. A whole operator tick later would already be the
            # next tick and could not be tied to the window it is quoted beside.
            status_text = request_status(observe_path)
            transcript.extend([STATUS_SECTION])
            transcript.extend(status_text.splitlines())
            append_watch(
                transcript,
                DEMO.WATCH_OPERATOR,
                DEMO.run_watch(parsed.watch, operator_path, "operator", 1, timeout_s),
            )
            transcript.append(PROC_SECTION)
            transcript.append(
                proc_line("first", first_sample)
                if first_sample is not None
                else "first\terror=the first tick block never arrived"
            )
            transcript.append(
                proc_line("last", last_sample)
                if last_sample is not None
                else "last\terror=the last tick block never arrived"
            )
        except OSError as error:
            print(f"hob99-overhead: {type(error).__name__}: {error}", file=sys.stderr)
            return 2
        except Exception as error:  # noqa: BLE001 - "nothing measured" is exit 2, not 1
            print(f"hob99-overhead: {type(error).__name__}: {error}", file=sys.stderr)
            return 2
        finally:
            if observe is not None:
                observe.close()
            if operator is not None:
                operator.close()
            if child is not None and confirmed is not None:
                status, sent_sigterm, notes = stop_probe(
                    child, confirmed.pid, parsed.probe, parsed.proc_root, confirmed.shape
                )
                try:
                    stderr = probe_stderr.read_text(encoding="utf-8").rstrip("\n")
                except OSError as error:
                    stderr = f"<cannot read probe stderr: {error}>"
                transcript.extend(["=== probe stderr ===", stderr])
                if sent_sigterm and status == 0:
                    label = "graceful SIGTERM"
                elif status == -signal.SIGTERM:
                    label = "SIGTERM"
                else:
                    label = "exit"
                transcript.extend(
                    ["=== probe exit ===", f"probe exit: {status} ({label})"]
                    + [f"probe stop: {note}" for note in notes]
                )
            elif child is not None:
                # An exception path left the spawner running: stop it and report what that could
                # prove, the same as an unconfirmed shape.
                for note in stop_unconfirmed(child, parsed.probe, parsed.proc_root):
                    print(f"hob99-overhead: cleanup: {note}", file=sys.stderr)
            if tmpfs_tiers is not None:
                tmpfs_tiers.cleanup()

    rendered = "\n".join(transcript) + "\n"
    result = measure(rendered, parsed.ticks, parsed.proc_root)
    print("\n".join(render(result)))
    if parsed.out is not None:
        try:
            parsed.out.write_text(rendered, encoding="utf-8")
        except OSError as error:
            print(f"hob99-overhead: cannot write {parsed.out}: {error}", file=sys.stderr)
            return 1
        print(f"hob99-overhead: transcript written to {parsed.out}", file=sys.stderr)
    return 0 if isinstance(result, Measurement) else 1


def append_watch(lines: list[str], marker: str, output: tuple[str, str, int]) -> None:
    stdout, stderr, status = output
    lines.append(marker)
    lines.extend(stdout.rstrip("\n").splitlines())
    if stderr:
        lines.append("watch stderr:")
        lines.extend(stderr.rstrip("\n").splitlines())
    lines.append(f"watch exit: {status}")


def request_status(path: Path) -> str:
    """One `status` request over the observe socket; a failure is recorded, not invented."""
    sys.path.insert(0, str(TOOLS.parent / "python"))
    try:
        from hostobs_client import Connection  # noqa: PLC0415

        with Connection.open(
            str(path), "observe", client="hob99-overhead", timeout_s=STATUS_TIMEOUT_S
        ) as connection:
            return json.dumps(connection.request("status", {}), sort_keys=True)
    except Exception as error:  # noqa: BLE001 - every client failure is a recorded refusal
        return f"error: {type(error).__name__}: {error}"


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
