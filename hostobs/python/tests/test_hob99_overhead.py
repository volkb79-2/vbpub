#!/usr/bin/env python3
"""The HOB-99 block's parser and verdict layer: every fact is read, or the block is refused.

No process is started here. The transcripts are assembled by hand so each case can remove or
corrupt exactly one field and show that the refusal names it — the live run is the gate's
one-command recipe, not this test.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import signal
import sys
import tempfile
import unittest
from pathlib import Path

HOSTOBS = Path(__file__).resolve().parents[2]
SCRIPT = HOSTOBS / "tools" / "hob99-overhead.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("hostobs_hob99_overhead", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # `exec_module` does not register the module, and `dataclass(frozen=True)` resolves its own
    # module through `sys.modules[cls.__module__]`; without this line the import fails with
    # `AttributeError: 'NoneType' object has no attribute '__dict__'` (the conformance lane's
    # collection error, 2026-12-10) instead of running a single case.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TOOL = load_tool()
DEMO = TOOL.DEMO


def tick(seq: int, cpu_usec: int, skipped: int = 0) -> str:
    return "\n".join(
        (
            f"tick\tseq={seq}\tentity=/\tmetric=cpu.usage_usec"
            f"\tvalue=U64({cpu_usec})\tquality=ok",
            f"tick\tseq={seq}\tentity=/\tmetric=probe.ticks_skipped"
            f"\tvalue=U64({skipped})\tquality=ok",
        )
    )


def transcript(
    *,
    ticks: int = 2,
    skipped: int = 0,
    status: str | None = None,
    proc_last: str | None = None,
    identity: str | None = None,
    probe_exit: int = 0,
    decoy: str | None = None,
    probe_binary: list[str] | None = None,
) -> str:
    """A transcript that passes live-demo's assess() for `ticks + 1` observe blocks."""
    blocks = ticks + 1
    observe: list[str] = []
    for seq in range(2, 2 + blocks):
        observe.append(tick(seq, 100 + 100 * (seq - 2), skipped))
        if decoy is None:
            continue
        # One extra entity inside every block, so the row count stays constant and the tick
        # sequence stays increasing: `both` carries an ok value at both boundaries, `first-only`
        # loses its ok value at the last one.
        if decoy == "first-only" and seq == blocks + 1:
            observe.append(
                f"tick\tseq={seq}\tentity=/other\tmetric=cpu.usage_usec"
                "\tvalue=<not-measured>\tquality=absent"
            )
        else:
            observe.append(
                f"tick\tseq={seq}\tentity=/other\tmetric=cpu.usage_usec"
                "\tvalue=U64(7)\tquality=ok"
            )
    if status is None:
        status = json.dumps({"uptime_ms": 60, "tick": {"seq": blocks + 1, "scan_ms": 7}})
    if proc_last is None:
        proc_last = "last\tpid=4321\tutime=1010\tstime=2\thz=100\tmono_ns=60001000000"
    if identity is None:
        identity = (
            "identity\tpid=4321\tspawner=4321\tshape=exec-in-place"
            "\tobserved_argv0=sh\tattempts=2"
            "\tcmdline=/tmp/hostobs-probe --config /tmp/x.toml"
        )
    kind = "graceful SIGTERM" if probe_exit == 0 else "exit"
    if probe_binary is None:
        probe_binary = ["path=/tmp/hostobs-probe", "sha256=" + "a" * 64]
    return "\n".join(
        [
            TOOL.BINARY_SECTION,
            *probe_binary,
            DEMO.WATCH_OBSERVE,
            "hello\tlevel=observe\ttick_ms=1000\tmin_interval_ms=1000\tmax_rows=1024"
            "\tmax_block_bytes=1048576\tinterval_ms=1000",
            "\n".join(observe),
            f"closed\tblocks={blocks}\treason=unsubscribed",
            "watch exit: 0",
            DEMO.WATCH_OPERATOR,
            tick(blocks + 2, 900),
            "closed\tblocks=1\treason=unsubscribed",
            "watch exit: 0",
            TOOL.IDENTITY_SECTION,
            identity,
            TOOL.PROC_SECTION,
            "first\tpid=4321\tutime=10\tstime=2\thz=100\tmono_ns=1000000",
            proc_last,
            TOOL.STATUS_SECTION,
            status,
            "=== probe stderr ===",
            "",
            "=== probe exit ===",
            f"probe exit: {probe_exit} ({kind})",
            "",
        ]
    )


class MeasurementBlock(unittest.TestCase):
    def test_a_complete_transcript_prints_every_line_in_order(self):
        result = TOOL.measure(transcript(), 2)
        self.assertIsInstance(result, TOOL.Measurement)
        lines = TOOL.render(result)
        self.assertEqual([line.split("=")[0] for line in lines[:14]], [
            "HOB99_KERNEL",
            "HOB99_CPU_MODEL",
            "HOB99_PROBE_PATH",
            "HOB99_PROBE_SHA256",
            "HOB99_TICK_MS",
            "HOB99_TICKS",
            "HOB99_WALL_S",
            "HOB99_ENTITY_CPU_USEC",
            "HOB99_PROBE_PROC_CPU_USEC",
            "HOB99_PROBE_CPU_PER_TICK_US",
            "HOB99_SCAN_MS",
            "HOB99_STATUS_SEQ",
            "HOB99_TICKS_SKIPPED_VALUES",
            "HOB99_SCOPE",
        ])
        self.assertEqual(lines[-1], "HOB99_VERDICT PASS")
        self.assertTrue(result.kernel)
        self.assertEqual(result.tick_ms, 1000)
        self.assertEqual(result.ticks, 2)
        self.assertEqual(result.wall_s, 60.0)
        # cpu.usage_usec delta from the first block (100) to the last (300).
        self.assertEqual(result.cgroup_cpu_usec, 200)
        # (1010-10 + 2-2) = 1000 ticks at 100 Hz = 10 s = 10,000,000 usec; 10,000,000 // 2 intervals.
        self.assertEqual(result.proc_cpu_usec, 10_000_000)
        self.assertEqual(result.cpu_per_tick_us, 5_000_000)
        self.assertEqual(result.scan_ms, 7)
        # The status reply's own tick seq is inside the window it is quoted beside.
        self.assertEqual(result.status_seq, 4)
        self.assertEqual(result.skipped_values, [0])
        self.assertIn("entity=/", result.scope)
        self.assertIn("entities=1", result.scope)
        self.assertIn("sampled-cgroup=", result.scope)
        self.assertIn("block-contents=not-enumerated", result.scope)
        self.assertIn("process=probe(pid=4321)", result.scope)
        self.assertIn("pid-shape=exec-in-place spawner=4321", result.scope)
        # The resolver's own evidence -- the first (raced) argv[0] and the attempt count -- is in
        # the scope, one shell-quoted token, so a passing run shows the confirmation saw the race.
        self.assertIn("observed_argv0=sh attempts=2", result.scope)
        self.assertIn("proc_utime_stime=10+2->1010+2 proc_hz=100", result.scope)
        # Every scope fact is one `key=value` token: `awk`/`cut`/shell loops split it
        # unambiguously, so no value may carry a space and none may be unkeyed.
        for token in result.scope.split(" "):
            self.assertIn("=", token)

    def test_entities_counts_only_entities_sampled_at_both_boundaries(self):
        """`entities=` is the set the cgroup delta is taken over, not any entity seen once."""
        both = TOOL.measure(transcript(decoy="both"), 2)
        self.assertIsInstance(both, TOOL.Measurement)
        self.assertIn("entities=2", both.scope)
        first_only = TOOL.measure(transcript(decoy="first-only"), 2)
        self.assertIsInstance(first_only, TOOL.Measurement)
        self.assertIn("entities=1", first_only.scope)


class Refusals(unittest.TestCase):
    def assertRefused(self, result, message: str):
        self.assertIsInstance(result, TOOL.Refusal)
        self.assertIn(message, result.reason)
        lines = TOOL.render(result)
        self.assertEqual(lines, [f"HOB99_VERDICT FAIL {result.reason}"])
        self.assertFalse(any(line.startswith("HOB99_KERNEL") for line in lines))

    def test_a_missing_probe_binary_path_is_refused(self):
        self.assertRefused(
            TOOL.measure(transcript(probe_binary=[]), 2),
            "the probe binary path was not read",
        )

    def test_a_probe_binary_sha256_that_is_not_a_digest_is_refused(self):
        self.assertRefused(
            TOOL.measure(
                transcript(probe_binary=["path=/tmp/hostobs-probe", "sha256=deadbeef"]), 2
            ),
            "the probe binary's SHA-256 was not read",
        )

    def test_a_status_reply_from_outside_the_window_is_refused(self):
        status = json.dumps({"uptime_ms": 60, "tick": {"seq": 5, "scan_ms": 7}})
        self.assertRefused(
            TOOL.measure(transcript(status=status), 2), "outside the measured window 2..4"
        )

    def test_a_status_reply_without_its_tick_seq_is_refused(self):
        status = json.dumps({"uptime_ms": 60, "tick": {"scan_ms": 7}})
        self.assertRefused(
            TOOL.measure(transcript(status=status), 2), "no status.tick.seq"
        )

    def test_a_missing_scan_ms_is_refused_by_name(self):
        status = json.dumps({"uptime_ms": 60, "tick": {"seq": 4}})
        self.assertRefused(
            TOOL.measure(transcript(status=status), 2), "no status.tick.scan_ms"
        )

    def test_a_non_json_status_reply_is_refused(self):
        self.assertRefused(
            TOOL.measure(transcript(status="error: ConnectionLost: gone"), 2),
            "status reply was not read",
        )

    def test_a_non_zero_ticks_skipped_is_refused(self):
        self.assertRefused(
            TOOL.measure(transcript(skipped=1), 2), "probe.ticks_skipped is not a well-fed 0"
        )

    def test_a_missing_proc_sample_is_refused_by_name(self):
        self.assertRefused(
            TOOL.measure(transcript(proc_last="last\terror=cannot read /proc/4321/stat: gone"), 2),
            "the last /proc/<pid>/stat sample was not read",
        )

    def test_an_identity_without_the_resolver_evidence_is_refused(self):
        self.assertRefused(
            TOOL.measure(
                transcript(
                    identity="identity\tpid=4321\tspawner=4321\tshape=exec-in-place"
                    "\tcmdline=/tmp/hostobs-probe --config /tmp/x.toml"
                ),
                2,
            ),
            "no observed_argv0",
        )

    def test_a_missing_pid_is_refused(self):
        self.assertRefused(
            TOOL.measure(
                transcript(identity="identity\tcmdline=/tmp/hostobs-probe --config /tmp/x.toml"),
                2,
            ),
            "the probe pid was not read",
        )

    def test_a_proc_sample_from_another_pid_is_refused(self):
        self.assertRefused(
            TOOL.measure(
                transcript(
                    proc_last="last\tpid=999\tutime=1010\tstime=2\thz=100"
                    "\tmono_ns=60001000000"
                ),
                2,
            ),
            "not the probe pid 4321",
        )

    def test_a_probe_that_did_not_exit_zero_on_sigterm_is_refused(self):
        self.assertRefused(
            TOOL.measure(transcript(probe_exit=1), 2), "did not exit gracefully after SIGTERM"
        )

    def test_a_window_that_saw_no_process_cpu_is_refused(self):
        self.assertRefused(
            TOOL.measure(
                transcript(
                    proc_last="last\tpid=4321\tutime=10\tstime=2\thz=100"
                    "\tmono_ns=60001000000"
                ),
                2,
            ),
            "did not increase across the window",
        )


class ProbeBinary(unittest.TestCase):
    def test_the_block_hash_is_the_bytes_of_the_probe_file(self):
        with tempfile.TemporaryDirectory(prefix="hob99-hash-") as temporary:
            probe = Path(temporary) / "hostobs-probe"
            probe.write_bytes(b"release build bytes")
            self.assertEqual(
                TOOL.file_sha256(probe),
                hashlib.sha256(b"release build bytes").hexdigest(),
            )


def write_cmdline(root: Path, pid: int, argv: list[str]) -> None:
    """One fake `<root>/<pid>/cmdline`, NUL-separated like the real file."""
    directory = root / str(pid)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "cmdline").write_bytes(
        b"\0".join(part.encode("utf-8") for part in argv) + b"\0"
    )


def write_children(root: Path, pid: int, children: list[int]) -> None:
    """One fake `task/<tid>/children` file, the kernel's own children-of-a-task witness."""
    task = root / str(pid) / "task" / str(pid)
    task.mkdir(parents=True, exist_ok=True)
    (task / "children").write_text("".join(f"{child}" + " " for child in children), encoding="utf-8")


class ProbePidResolution(unittest.TestCase):
    """A single instantaneous `/proc/<pid>/cmdline` read races the spawner; observation does not."""

    def test_the_spawner_that_execs_in_place_is_confirmed_after_the_race(self):
        """(a) The spawner names `sh` first, then the same pid names the probe."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            write_cmdline(root, spawner, ["sh", "-c", 'exec 3<&"$2" && exec "$0"'])
            rewrites: list[bool] = []

            def wait(_seconds: float) -> None:
                if not rewrites:
                    rewrites.append(True)
                    write_cmdline(root, spawner, [str(probe), "--config", "/tmp/x.toml"])

            result = TOOL.resolve_probe_pid(
                spawner, probe, proc_root=root, confirm_ms=1000, wait=wait
            )
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertEqual((result.pid, result.shape, result.spawner), (spawner, "exec-in-place", spawner))
            # The fact read before the rewrite is kept: the race is named, not hidden.
            self.assertEqual(result.observed_argv0, "sh")
            self.assertEqual(result.attempts, 2)
            self.assertEqual(result.cmdline, f"{probe} --config /tmp/x.toml")

    def test_the_first_read_is_named_read_when_it_carried_the_raced_argv(self):
        """The state says which read produced the value, not only what the value was."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            write_cmdline(root, spawner, ["sh", "-c", 'exec "$0"'])
            rewrites: list[bool] = []

            def wait(_seconds: float) -> None:
                if not rewrites:
                    rewrites.append(True)
                    write_cmdline(root, spawner, [str(probe), "--config", "/tmp/x.toml"])

            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=1000, wait=wait)
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertEqual(result.observed_state, "read")
            self.assertEqual(TOOL.observed_token(result), "sh")

    def test_a_first_read_of_an_empty_cmdline_is_empty_not_unread(self):
        """The kernel's in-exec window leaves the cmdline empty; that is a read, not a failure."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            (root / str(spawner)).mkdir()
            (root / str(spawner) / "cmdline").write_bytes(b"")
            rewrites: list[bool] = []

            def wait(_seconds: float) -> None:
                if not rewrites:
                    rewrites.append(True)
                    write_cmdline(root, spawner, [str(probe), "--config", "/tmp/x.toml"])

            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=1000, wait=wait)
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertIsNone(result.observed_argv0)
            self.assertEqual(result.observed_state, "empty")
            self.assertEqual(TOOL.observed_token(result), "<empty>")

    def test_a_first_read_of_a_missing_cmdline_is_unread(self):
        """No `cmdline` at all is the only case that may be reported as unread."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            rewrites: list[bool] = []

            def wait(_seconds: float) -> None:
                if not rewrites:
                    rewrites.append(True)
                    write_cmdline(root, spawner, [str(probe), "--config", "/tmp/x.toml"])

            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=1000, wait=wait)
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertIsNone(result.observed_argv0)
            self.assertEqual(result.observed_state, "unread")
            self.assertEqual(TOOL.observed_token(result), "<unread>")

    def test_a_probe_that_is_a_child_of_the_spawner_is_confirmed(self):
        """(b) `sh` stays the spawner's argv and a child carries the probe."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            child = 4322
            write_cmdline(root, spawner, ["sh", "-c", 'exec "$0"'])
            write_children(root, spawner, [child])
            write_cmdline(root, child, [str(probe), "--config", "/tmp/x.toml"])
            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=0)
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertEqual((result.pid, result.shape, result.spawner), (child, "child-of-spawner", spawner))

    def test_the_scan_finds_a_probe_below_an_intermediate_child(self):
        """The descendant walk is recursive to `PROBE_PID_SCAN_DEPTH`, not one level deep."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner, middle, child = 4321, 4322, 4323
            write_cmdline(root, spawner, ["sh", "-c", 'exec "$0"'])
            write_children(root, spawner, [middle])
            write_cmdline(root, middle, ["sh", "-c", 'exec "$0"'])
            write_children(root, middle, [child])
            write_cmdline(root, child, [str(probe), "--config", "/tmp/x.toml"])
            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=0)
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertEqual(result.pid, child)

    def test_a_late_exec_between_the_poll_and_the_scan_is_still_confirmed(self):
        """The re-read after the descendant scan closes the exec-between-poll-and-scan window."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            write_cmdline(root, spawner, ["sh", "-c", 'exec "$0"'])
            write_children(root, spawner, [])
            real_descendants = TOOL.descendants
            rewrites: list[bool] = []

            def descendants_then_exec(proc_root, pid):
                if not rewrites:
                    rewrites.append(True)
                    write_cmdline(root, spawner, [str(probe), "--config", "/tmp/x.toml"])
                return real_descendants(proc_root, pid)

            TOOL.descendants = descendants_then_exec
            try:
                result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=0)
            finally:
                TOOL.descendants = real_descendants
            self.assertIsInstance(result, TOOL.PidResolution)
            self.assertEqual((result.pid, result.shape), (spawner, "exec-in-place"))
            self.assertEqual(result.observed_argv0, "sh")
            self.assertEqual(result.attempts, 2)

    def test_neither_shape_refuses_naming_both_facts(self):
        """(c) No pid names the probe: the refusal carries argv[0] and the scan's result."""
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            spawner = 4321
            write_cmdline(root, spawner, ["sh", "-c", 'exec "$0"'])
            write_children(root, spawner, [])
            result = TOOL.resolve_probe_pid(spawner, probe, proc_root=root, confirm_ms=0)
            self.assertIsInstance(result, TOOL.Refusal)
            self.assertIn("cannot confirm the probe pid", result.reason)
            self.assertIn("'sh'", result.reason)
            self.assertIn("descendant scan examined 0 descendant(s)", result.reason)
            self.assertIn(str(probe), result.reason)
            self.assertEqual(TOOL.render(result), [f"HOB99_VERDICT FAIL {result.reason}"])


class FakeSpawner:
    """A duck-typed spawner: `stop_unconfirmed` only polls, signals and reaps it."""

    def __init__(self, pid: int = 4321) -> None:
        self.pid = pid
        self.returncode = 0
        self.signalled: list[int] = []

    def poll(self):
        return None

    def send_signal(self, sig) -> None:
        self.signalled.append(sig)
        self.returncode = -sig

    def wait(self, timeout=None):
        return self.returncode

    def kill(self) -> None:
        self.signalled.append(signal.SIGKILL)


class UnconfirmedCleanup(unittest.TestCase):
    """The unconfirmed cleanup reports what it could read, and claims no more."""

    def test_an_unreadable_descendant_scan_says_a_probe_may_survive(self):
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            write_cmdline(root, 4321, ["sh", "-c", 'exec "$0"'])  # no task/<tid>/children
            spawner = FakeSpawner()
            notes = TOOL.stop_unconfirmed(spawner, probe, root)
            self.assertEqual(spawner.signalled, [signal.SIGTERM])
            self.assertTrue(
                any("cannot rule out a probe descendant" in note for note in notes), notes
            )

    def test_a_readable_scan_that_finds_no_probe_says_so(self):
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            probe = (root / "hostobs-probe").resolve()
            write_cmdline(root, 4321, ["sh", "-c", 'exec "$0"'])
            write_children(root, 4321, [])
            spawner = FakeSpawner()
            notes = TOOL.stop_unconfirmed(spawner, probe, root)
            self.assertTrue(
                any("no descendant names the probe" in note for note in notes), notes
            )
            self.assertFalse(
                any("cannot rule out" in note for note in notes), notes
            )


class ProcRootPlumbing(unittest.TestCase):
    """`--proc-root` reaches every reader, not only the resolver and the stat samples."""

    def test_self_cgroup_is_read_from_the_given_root(self):
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            (root / "self").mkdir()
            (root / "self" / "cgroup").write_text("0::/user.slice/x\n", encoding="utf-8")
            self.assertEqual(TOOL.self_cgroup(root), "/user.slice/x")

    def test_the_cpu_model_is_read_from_the_given_root(self):
        with tempfile.TemporaryDirectory(prefix="hob99-proc-") as temporary:
            root = Path(temporary)
            (root / "cpuinfo").write_text(
                "processor\t: 0\nmodel name\t: Fixture CPU\n", encoding="utf-8"
            )
            self.assertEqual(TOOL.cpu_model(root), "Fixture CPU")


class MainExitCodes(unittest.TestCase):
    """`main()` with a fixture root: the quiet-tree gate and the "nothing measured" code."""

    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory(prefix="hob99-main-")
        self.root = Path(self._temporary.name)
        self.proc = self.root / "proc"
        (self.proc / "self").mkdir(parents=True)
        self.cgroup_file = self.proc / "self" / "cgroup"
        self.cgroup_file.write_text("0::/\n", encoding="utf-8")
        (self.proc / "cpuinfo").write_text("model name\t: Fixture CPU\n", encoding="utf-8")
        self.marker = self.root / "hostobs-Cargo.lock.registry-sha256"
        self.marker.write_text("fixture\n", encoding="utf-8")
        self.cgroup_root = self.root / "cgroup"
        self.cgroup_root.mkdir()
        self.probe = self.root / "hostobs-probe"
        self.watch = self.root / "watch"
        for stub in (self.probe, self.watch):
            stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            stub.chmod(0o755)
        self.saved_marker = TOOL.CONTAINER_MARKER
        TOOL.CONTAINER_MARKER = self.marker

    def tearDown(self):
        TOOL.CONTAINER_MARKER = self.saved_marker
        self._temporary.cleanup()

    def argv(self) -> list[str]:
        return [
            "--probe", str(self.probe),
            "--watch", str(self.watch),
            "--proc-root", str(self.proc),
            "--cgroup-root", str(self.cgroup_root),
            "--ticks", "1",
        ]

    def test_a_shared_cgroup_tree_is_refused_before_anything_starts(self):
        self.cgroup_file.write_text("0::/user.slice/x\n", encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = TOOL.main(self.argv())
        self.assertEqual(code, 2)
        self.assertIn("says 0::/user.slice/x, not 0::/", stderr.getvalue())

    def test_an_exception_before_the_stream_is_exit_2_not_1(self):
        real = TOOL.file_sha256

        def fail(_path):
            raise ValueError("fixture failure")

        TOOL.file_sha256 = fail
        stderr = io.StringIO()
        try:
            with contextlib.redirect_stderr(stderr):
                code = TOOL.main(self.argv())
        finally:
            TOOL.file_sha256 = real
        self.assertEqual(code, 2)
        self.assertIn("ValueError: fixture failure", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
