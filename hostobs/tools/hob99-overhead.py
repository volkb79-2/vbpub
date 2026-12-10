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

import importlib.util
import json
import os
import select
import signal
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
        self, probe: Path, watch: Path, ticks: int, cgroup_root: Path, out: Path | None
    ):
        self.probe = probe
        self.watch = watch
        self.ticks = ticks
        self.cgroup_root = cgroup_root
        self.out = out


@dataclass(frozen=True)
class Measurement:
    kernel: str
    cpu_model: str
    tick_ms: int
    ticks: int
    wall_s: float
    cgroup_cpu_usec: int
    proc_cpu_usec: int
    cpu_per_tick_us: int
    scan_ms: int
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
    known = {"--probe", "--watch", "--ticks", "--cgroup-root", "--out"}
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
    out = Path(values["--out"]) if "--out" in values else None
    return Arguments(probe, watch, ticks, cgroup_root, out)


def self_cgroup() -> str | None:
    """The run's cgroup v2 membership path, or None when it cannot be read."""
    try:
        text = Path("/proc/self/cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            return line[3:]
    return None


def quiet_tree_refusal() -> str | None:
    """The gate's own-tree condition, checked before any probe process exists.

    A container with a private cgroup namespace reports `0::/`, and its `/sys/fs/cgroup` is that
    container's cgroup: one entity, constant row counts. Anything else is a busy or shared tree
    whose row count can change mid-run; live-demo's assess() would then (correctly) fail it, so
    this refuses to start rather than measuring a tree the recipe says it does not measure.
    """
    found = self_cgroup()
    if found is None:
        return (
            "cannot read /proc/self/cgroup, so the cgroup-namespace root is unknown; "
            "bind /sys/fs/cgroup only inside a container whose own root is the target"
        )
    if found != "/":
        return (
            f"/proc/self/cgroup says 0::{found}, not 0::/; the measurement needs the "
            "container's own cgroup-namespace root as a quiet tree (one entity), and a shared "
            "tree's row count changes mid-run"
        )
    return None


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


def sample_proc(pid: int) -> dict[str, object]:
    """`/proc/<pid>/stat` field 14 (`utime`) and 15 (`stime`), in clock ticks."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return {"error": f"cannot read /proc/{pid}/stat: {error}"}
    close = text.rfind(")")
    if close < 0:
        return {"error": f"/proc/{pid}/stat has no comm field: {text[:80]!r}"}
    rest = text[close + 2 :].split()
    if len(rest) < 13:
        return {"error": f"/proc/{pid}/stat has {len(rest)} fields after comm, expected 13+"}
    try:
        utime = int(rest[11])
        stime = int(rest[12])
    except ValueError:
        return {"error": f"/proc/{pid}/stat carries non-integer utime/stime: {rest[11:13]!r}"}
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


def probe_argv(pid: int) -> list[str] | None:
    """The started pid's argv, so the proc sample is known to be the probe and not a wrapper."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return None
    argv = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
    return argv or None


def cpu_model() -> str:
    """The CPU model line of `/proc/cpuinfo`, in the kernel's own spelling."""
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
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


def measure(transcript: str, requested_ticks: int) -> Measurement | Refusal:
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

    kernel = os.uname().release
    if not kernel:
        return Refusal("the running kernel release was not read (os.uname().release is empty)")
    model = cpu_model()
    if not model:
        return Refusal("the CPU model was not read: /proc/cpuinfo carries no model line")

    scope = (
        f"entity={entity}"
        f" block-cgroup=container(probe+clients+tool)"
        f" process-cgroup=probe-only(pid={probe_pid})"
        f" entities={len(cpu)}"
        f" cgroup-root={self_cgroup() or 'unknown'}"
        f" cpu.usage_usec={first_value}@seq{first_seq}->{last_value}@seq{last_seq}"
        f" proc=utime+stime {first['utime']}+{first['stime']}"
        f"->{last['utime']}+{last['stime']}@{hz}Hz"
        f" observe_blocks={len(sequence)} seq={first_seq}..{last_seq} intervals={intervals}"
        f" samples=cgroup@first-and-last-delivered-tick proc@first-and-last-delivered-tick"
    )
    return Measurement(
        kernel=kernel,
        cpu_model=model,
        tick_ms=tick_ms,
        ticks=intervals,
        wall_s=wall_s,
        cgroup_cpu_usec=cgroup_delta,
        proc_cpu_usec=proc_cpu_usec,
        cpu_per_tick_us=cpu_per_tick_us,
        scan_ms=scan_ms,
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
        f"HOB99_TICK_MS={measurement.tick_ms}",
        f"HOB99_TICKS={measurement.ticks}",
        f"HOB99_WALL_S={measurement.wall_s:.3f}",
        f"HOB99_PROBE_CGROUP_CPU_USEC={measurement.cgroup_cpu_usec}",
        f"HOB99_PROBE_PROC_CPU_USEC={measurement.proc_cpu_usec}",
        f"HOB99_PROBE_CPU_PER_TICK_US={measurement.cpu_per_tick_us}",
        f"HOB99_SCAN_MS={measurement.scan_ms}",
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
    refusal = quiet_tree_refusal()
    if refusal is not None:
        return usage_error(f"refusing: {refusal}")

    transcript: list[str] = []
    first_sample: dict[str, object] | None = None
    last_sample: dict[str, object] | None = None
    with tempfile.TemporaryDirectory(prefix="hostobs-hob99-") as temporary:
        directory = Path(temporary)
        config = directory / "hostobsd.toml"
        probe_stderr = directory / "probe.stderr"
        child = None
        observe = None
        operator = None
        tmpfs_tiers = None
        try:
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
            pid = child.pid
            argv = probe_argv(pid)
            argv0 = argv[0] if argv else None
            if argv0 is None or Path(argv0).resolve() != parsed.probe:
                print(
                    f"hob99-overhead: the started pid {pid} is not the probe "
                    f"(argv[0]={argv0!r})",
                    file=sys.stderr,
                )
                return 2
            transcript.extend(
                [
                    "=== probe argv ===",
                    f"{parsed.probe} --config {config}",
                    "=== probe env (LISTEN_*) ===",
                    "LISTEN_FDS=2",
                    "LISTEN_FDNAMES=observe:operator",
                    f"LISTEN_PID={pid}",
                    "=== /proc/self/cgroup ===",
                ]
            )
            try:
                transcript.extend(
                    Path("/proc/self/cgroup").read_text(encoding="utf-8").rstrip("\n").splitlines()
                )
            except OSError as error:
                transcript.append(f"<cannot read /proc/self/cgroup: {error}>")
            transcript.extend(["=== config ===", config.read_text(encoding="utf-8").rstrip("\n")])
            transcript.extend(
                [
                    IDENTITY_SECTION,
                    f"identity\tpid={pid}\tcmdline={' '.join(argv or [])}",
                ]
            )
            blocks = parsed.ticks + 1
            timeout_s = max(WATCH_TIMEOUT_FLOOR_S, blocks * 2 + 10)

            def on_block(index: int, seq: str) -> None:
                nonlocal first_sample, last_sample
                if index == 1:
                    first_sample = sample_proc(pid)
                elif index == blocks:
                    last_sample = sample_proc(pid)

            observe_lines, observe_stderr, observe_status, _ = stream_observe(
                parsed.watch, observe_path, blocks, timeout_s, on_block
            )
            transcript.append(DEMO.WATCH_OBSERVE)
            transcript.extend(observe_lines)
            if observe_stderr:
                transcript.append("watch stderr:")
                transcript.extend(observe_stderr.rstrip("\n").splitlines())
            transcript.append(f"watch exit: {observe_status}")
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
            status_text = request_status(observe_path)
            transcript.extend([STATUS_SECTION])
            transcript.extend(status_text.splitlines())
        except OSError as error:
            print(f"hob99-overhead: cannot start child: {error}", file=sys.stderr)
            return 1
        finally:
            if observe is not None:
                observe.close()
            if operator is not None:
                operator.close()
            if child is not None:
                status, sent_sigterm = DEMO.stop_probe(child)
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
                transcript.extend(["=== probe exit ===", f"probe exit: {status} ({label})"])
            if tmpfs_tiers is not None:
                tmpfs_tiers.cleanup()

    rendered = "\n".join(transcript) + "\n"
    result = measure(rendered, parsed.ticks)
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
