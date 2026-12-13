#!/usr/bin/env python3
"""The real activated `hostobs-probe` process over one `AF_UNIX` listener.

This test sends `SIGTERM`, so run it only through `tools/dev` or the registered `conformance`
lane, whose containers have a private PID namespace. `HOSTOBS_PROBE_BIN` is required and a
missing or non-executable value is a failure, never a skip.
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hostobs_client.conn import Connection  # noqa: E402
from hostobs_client.wire import ConnectionLost, ServerError  # noqa: E402

HOSTOBS_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CGROUP = HOSTOBS_ROOT / "crates/kernel/tests/fixtures/cgroupfs"
SELECTION = {"entities": [{"all": True}], "metrics": ["cpu.usage_usec"]}
CHILD_WAIT_S = 30

#: The `[resource_limits]` table this real-probe test configures. The table and its five keys are
#: required by the shipped parser. The resolver program is deliberately one that cannot exist:
#: the tester image has no systemd, so this also pins that the probe STARTS on a host without a
#: systemd client, and refuses the `resource-limits` request rather than the start-up. The
#: fragment roots are never read here and only have to be absolute.
RESOLVER_PROGRAM = "/nonexistent/systemctl"
AUTHORED_ROOTS = ("/usr/lib/systemd/system", "/etc/systemd/system")
AUTHORED_ROOTS_TOML = "[" + ", ".join(f'"{root}"' for root in AUTHORED_ROOTS) + "]"


def import_reference():
    """The `python/reference/` decoders, with that directory on `sys.path`.

    They are deliberately not a package, so every caller that decodes persisted bytes reaches
    them here instead of repeating the path insert; `hostobs_wire_ref` is the one that names
    the event/1 kind and outcome codes.
    """
    reference = HOSTOBS_ROOT / "python" / "reference"
    if str(reference) not in sys.path:
        sys.path.insert(0, str(reference))
    import hostobs_segment_ref
    import hostobs_wire_ref

    return hostobs_segment_ref, hostobs_wire_ref


class RealProbeSocket(unittest.TestCase):
    def setUp(self) -> None:
        binary = os.environ.get("HOSTOBS_PROBE_BIN")
        if not binary or not os.path.isfile(binary) or not os.access(binary, os.X_OK):
            self.fail(
                "HOSTOBS_PROBE_BIN must name an executable hostobs-probe; "
                "the conformance lane builds it and exports that variable"
            )
        self.binary = os.path.abspath(binary)
        self.temp = tempfile.TemporaryDirectory(prefix="hostobs-p09-")
        self.addCleanup(self.temp.cleanup)
        self.tmpfs_dir = Path("/dev/shm") / (
            f"hostobs-conformance-{os.getpid()}-{time.monotonic_ns()}"
        )
        self.addCleanup(shutil.rmtree, self.tmpfs_dir, True)
        self.assert_dev_shm_tmpfs()
        self.store_dir = Path(self.temp.name) / "store"
        self.listener, self.address = self.listener_address()
        self.addCleanup(self.listener.close)
        self.config = Path(self.temp.name) / "hostobsd.toml"
        self.write_config(self.tmpfs_dir, self.store_dir)

    def assert_dev_shm_tmpfs(self) -> None:
        try:
            lines = Path("/proc/self/mounts").read_text(encoding="utf-8").splitlines()
        except OSError as error:
            self.fail(
                "/dev/shm must be verified as tmpfs for store.tmpfs_dir in the conformance lane; "
                f"cannot read /proc/self/mounts: {error}"
            )
        wanted = Path("/dev/shm")
        covering: list[tuple[int, int, str]] = []
        for index, line in enumerate(lines):
            fields = line.split()
            if len(fields) < 3:
                continue
            mountpoint = fields[1].replace("\\040", " ").replace("\\134", "\\")
            point = Path(mountpoint)
            if wanted == point or point in wanted.parents:
                covering.append((len(point.parts), index, fields[2]))
        if not covering or max(covering)[2] != "tmpfs":
            self.fail(
                "/dev/shm must be tmpfs for store.tmpfs_dir in the conformance lane; "
                "the real-probe test cannot use /tmp"
            )

    def write_config(self, tmpfs_dir: Path, store_dir: Path, *, level: str = "observe") -> None:
        self.config.write_text(
            "[probe]\n"
            f'levels = ["{level}"]\n'
            "tick_ms = 100\n"
            f'cgroup_root = "{FIXTURE_CGROUP}"\n'
            "\n"
            "[limits]\n"
            "max_rows = 1024\n"
            "annotate_rate_per_s = 50\n"
            "annotate_burst = 64\n"
            "\n"
            "[store]\n"
            f'dir = "{store_dir}"\n'
            f'tmpfs_dir = "{tmpfs_dir}"\n'
            "events_cap_bytes = 67108864\n"
            "events_ring_bytes = 4194304\n"
            "\n"
            "[resource_limits]\n"
            f"authored_fragment_roots = {AUTHORED_ROOTS_TOML}\n"
            f'systemctl_path = "{RESOLVER_PROGRAM}"\n'
            # The acquisition worker's publication-map bounds are required at start-up, so
            # every test configuration carries the deployed shape. Each value is inside the
            # parser's range and no test here exercises the map itself; that is the Rust tests'
            # subject. Declared once here rather than at each write_config call site.
            "facts_max_age_ms = 5000\n"
            "facts_max_entries = 256\n"
            "facts_max_bytes = 524288\n",
            encoding="utf-8",
        )

    def listener_address(self) -> tuple[socket.socket, str]:
        """A working abstract address, or a temporary filesystem socket path."""
        name = f"\0hostobs-p09-{os.getpid()}-{time.monotonic_ns()}"
        candidate = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            candidate.bind(name)
            candidate.listen(8)
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.settimeout(1)
                probe.connect(name)
            finally:
                probe.close()
            return candidate, name
        except OSError:
            candidate.close()

        path = os.path.join(self.temp.name, "observe.sock")
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        listener.listen(8)
        return listener, path

    def use_filesystem_socket(self) -> None:
        """Replace the activated listener with a path that a child process can receive in env."""
        self.listener.close()
        path = str(Path(self.temp.name) / "observer.sock")
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        listener.listen(8)
        self.listener = listener
        self.address = path
        self.addCleanup(listener.close)

    def spawn_probe(
        self,
        *,
        fdnames: str = "observe",
        with_config: bool = True,
        extra_listeners: tuple[socket.socket, ...] = (),
    ):
        """Spawn the shell shape from PROBE-PROCESS §(h), with the listener at fd 3."""
        descriptors = (self.listener, *extra_listeners)
        setup = " && ".join(
            f'exec {3 + index}<&"${2 + index}"' for index in range(len(descriptors))
        )
        command = f'{setup} && LISTEN_PID=$$ exec "$0" --config "$1"' if with_config else (
            f'{setup} && LISTEN_PID=$$ exec "$0"'
        )
        env = os.environ.copy()
        env.pop("LISTEN_PID", None)
        env["LISTEN_FDS"] = str(len(descriptors))
        env["LISTEN_FDNAMES"] = fdnames
        return subprocess.Popen(
            [
                "sh",
                "-c",
                command,
                self.binary,
                str(self.config),
                *(str(listener.fileno()) for listener in descriptors),
            ],
            pass_fds=tuple(listener.fileno() for listener in descriptors),
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

    def reap(self, child: subprocess.Popen[str]) -> tuple[str, str]:
        """Reap every child, killing only a test failure's still-running process."""
        try:
            return child.communicate(timeout=CHILD_WAIT_S)
        except subprocess.TimeoutExpired:
            child.kill()
            return child.communicate(timeout=CHILD_WAIT_S)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()

    def assert_one_stderr_line(self, stderr: str) -> None:
        lines = stderr.rstrip("\n").splitlines()
        self.assertEqual(len(lines), 1, stderr)
        self.assertTrue(lines[0])

    def wait_for_tick(self, connection: Connection) -> None:
        deadline = time.monotonic() + CHILD_WAIT_S
        while True:
            status = connection.request("status", {})
            if status["tick"]["seq"] > 0:
                return
            if time.monotonic() >= deadline:
                self.fail("the activated probe published no sampler tick within 30 s")
            time.sleep(0.01)

    def subscription_interval_ms(self, connection: Connection) -> int:
        tick_ms = connection.limits["tick_ms"]
        minimum = max(connection.limits["min_interval_ms"], tick_ms)
        if tick_ms <= 0:
            self.fail(f"block-level probe announced tick_ms={tick_ms}")
        interval_ms = ((minimum + tick_ms - 1) // tick_ms) * tick_ms
        self.assertLessEqual(interval_ms, 60_000)
        return interval_ms

    def test_hello_current_subscribe_then_graceful_sigterm(self) -> None:
        child = self.spawn_probe()
        connection = None
        subscription = None
        try:
            connection = Connection.open(
                self.address, "observe", client="p09-real-socket", timeout_s=CHILD_WAIT_S
            )
            self.assertEqual(connection.level, "observe")
            # The verbs this probe answers, in `crates/serve/src/verbs.rs`'s table order. The
            # shipped probe holds no history tier and no process reader, so `snapshot_at`,
            # `series_batch` and `procs` are absent rather than advertised and then refused
            # with the retryable `budget` (P-3, HOB-135).
            self.assertEqual(
                connection.verbs,
                [
                    "hello",
                    "status",
                    "current",
                    "subscribe",
                    "unsubscribe",
                    "events",
                    "spans",
                ],
            )
            self.assertEqual(connection.limits["tick_ms"], 100)
            self.assertEqual(connection.limits["min_interval_ms"], 1_000)
            self.assertEqual(connection.limits["max_rows"], 1024)
            self.wait_for_tick(connection)

            stream = connection.blocks("current", {"selection": SELECTION})
            blocks = list(stream)
            self.assertEqual(len(blocks), 1)
            self.assertGreater(blocks[0].header.seq, 0)
            self.assertGreater(blocks[0].header.n_rows, 0)
            self.assertEqual(stream.end["reason"], "complete")

            interval_ms = self.subscription_interval_ms(connection)
            subscription = connection.subscribe(SELECTION, interval_ms)
            first = next(subscription)
            second = next(subscription)
            self.assertGreater(first.header.seq, 0)
            self.assertGreater(second.header.seq, first.header.seq)

            # The shutdown contract is behavioural, not a wall-clock bound: a turn already
            # sealing a segment runs to its end before the loop sees the signal, so a load-bound
            # assertion would fail on a busy host without naming a signal-path defect. The
            # timeout here is only a hang guard.
            child.send_signal(signal.SIGTERM)
            try:
                child.wait(timeout=CHILD_WAIT_S)
            except subprocess.TimeoutExpired:
                self.fail(
                    f"probe did not exit at all after SIGTERM (hang guard {CHILD_WAIT_S}s); "
                    "this is a hang, not a load effect"
                )
            while True:
                try:
                    next(subscription)
                except ConnectionLost:
                    break
            self.assertEqual(connection.closing_reason, "shutting-down")
            _, stderr = child.communicate()
            self.assertEqual(child.returncode, 0)
            self.assertEqual(stderr, "")
        finally:
            if subscription is not None:
                subscription.close()
            if connection is not None:
                connection.close()
            self.reap(child)

    def test_observer_serves_annotate_and_hostobs_mark_persists_a_point(self) -> None:
        self.use_filesystem_socket()
        self.write_config(self.tmpfs_dir, self.store_dir, level="observer")
        child = self.spawn_probe(fdnames="observer")
        connection = None
        try:
            connection = Connection.open(
                self.address, "observer", client="m3-b5-annotate", timeout_s=CHILD_WAIT_S
            )
            self.assertEqual(connection.verbs, ["hello", "annotate", "resource-limits"])
            # WIRE 4.4: a level that serves no block verb reports the block keys as 0.
            self.assertEqual(connection.limits["max_rows"], 0)

            key = f"span-{os.getpid()}-{time.monotonic_ns()}"
            begin = connection.request(
                "annotate",
                {
                    "kind": "begin",
                    "name": "probe.conformance",
                    "key": key,
                    "ctx": {},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            self.assertEqual(set(begin), {"t_mono_ns", "span"})
            self.assertIsInstance(begin["t_mono_ns"], int)
            self.assertIsInstance(begin["span"], int)

            end = connection.request(
                "annotate",
                {
                    "kind": "end",
                    "name": "probe.conformance.done",
                    "key": key,
                    "ctx": {},
                    "outcome": "ok",
                    "code": None,
                    "attrs": {},
                },
            )
            self.assertEqual(set(end), {"t_mono_ns", "span"})
            self.assertEqual(end["span"], begin["span"])

            point = connection.request(
                "annotate",
                {
                    "kind": "point",
                    "name": "probe.conformance.point",
                    "key": f"direct-{os.getpid()}-{time.monotonic_ns()}",
                    "ctx": {},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            self.assertEqual(set(point), {"t_mono_ns", "span"})
            self.assertIsNone(point["span"])

            env = os.environ.copy()
            env["HOSTOBS_OBSERVER_SOCKET"] = self.address
            source = str(HOSTOBS_ROOT / "python")
            env["PYTHONPATH"] = os.pathsep.join(
                item for item in (source, env.get("PYTHONPATH", "")) if item
            )
            marked_key = f"mark-{os.getpid()}-{time.monotonic_ns()}"
            marked = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hostobs_client.mark",
                    "point",
                    "probe.mark",
                    "--key",
                    marked_key,
                ],
                capture_output=True,
                text=True,
                env=env,
                check=False,
                timeout=CHILD_WAIT_S,
            )
            self.assertEqual(marked.returncode, 0, marked.stderr)

            missing_env = env.copy()
            missing_env["HOSTOBS_OBSERVER_SOCKET"] = str(Path(self.temp.name) / "missing.sock")
            required = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "hostobs_client.mark",
                    "point",
                    "probe.missing",
                    "--require",
                ],
                capture_output=True,
                text=True,
                env=missing_env,
                check=False,
                timeout=CHILD_WAIT_S,
            )
            self.assertEqual(required.returncode, 1)

            event_dir = self.store_dir / "events"
            stored = [
                path.read_bytes()
                for path in event_dir.rglob("*")
                if path.is_file()
            ]
            self.assertTrue(
                any(marked_key.encode("utf-8") in contents for contents in stored),
                f"hostobs-mark key {marked_key!r} was not recorded below {event_dir}",
            )
        finally:
            if connection is not None:
                connection.close()
            child.send_signal(signal.SIGTERM)
            self.reap(child)

    def test_observe_events_reads_observer_annotations_with_bounded_cursor(self) -> None:
        self.use_filesystem_socket()
        observer_listener, observer_address = self.listener_address()
        self.addCleanup(observer_listener.close)
        self.write_config(self.tmpfs_dir, self.store_dir, level="observe")
        self.config.write_text(
            self.config.read_text(encoding="utf-8").replace(
                'levels = ["observe"]', 'levels = ["observe", "observer"]'
            ),
            encoding="utf-8",
        )
        child = self.spawn_probe(
            fdnames="observe:observer", extra_listeners=(observer_listener,)
        )
        observe = observer = None
        try:
            observe = Connection.open(
                self.address, "observe", client="m3-b6-events", timeout_s=CHILD_WAIT_S
            )
            observer = Connection.open(
                observer_address, "observer", client="m3-b6-annotate", timeout_s=CHILD_WAIT_S
            )
            self.assertIn("events", observe.verbs)
            self.assertIn("spans", observe.verbs)
            self.assertEqual(observer.verbs, ["hello", "annotate", "resource-limits"])
            status = observe.request("status", {})
            started = status["started_real_ns"]
            key = f"b6-{os.getpid()}-{time.monotonic_ns()}"
            begin = observer.request(
                "annotate",
                {
                    "kind": "begin",
                    "name": "probe.b6.begin",
                    "key": key,
                    "ctx": {},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            point = observer.request(
                "annotate",
                {
                    "kind": "point",
                    "name": "probe.b6.point",
                    "key": key,
                    "ctx": {},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            mapped = observer.request(
                "annotate",
                {
                    "kind": "point",
                    "name": "probe.b6.mapped",
                    "key": key,
                    "ctx": {"run": "b6", "lane": "conformance"},
                    "outcome": None,
                    "code": None,
                    "attrs": {"purpose": "fix1"},
                },
            )
            end = observer.request(
                "annotate",
                {
                    "kind": "end",
                    "name": "probe.b6.end",
                    "key": key,
                    "ctx": {},
                    "outcome": "ok",
                    "code": None,
                    "attrs": {},
                },
            )
            self.assertEqual(end["span"], begin["span"])
            open_begin = observer.request(
                "annotate",
                {
                    "kind": "begin",
                    "name": "probe.b7.open",
                    "key": "b7-open",
                    "ctx": {"run": "b7", "lane": "conformance"},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            span_args = {
                "from_real_ns": started,
                "to_real_ns": 2**63 - 1,
                "names": ["probe.b6.begin"],
                "ctx": {},
                "limit": 10,
                "cursor": None,
            }
            closed = observe.request("spans", span_args)["spans"]
            self.assertEqual(len(closed), 1)
            self.assertEqual(closed[0]["span"], begin["span"])
            self.assertEqual(closed[0]["name"], "probe.b6.begin")
            self.assertEqual(closed[0]["key"], key)
            self.assertIsInstance(closed[0]["duration_ns"], int)
            self.assertGreaterEqual(closed[0]["duration_ns"], 0)
            self.assertIsNotNone(closed[0]["end"])
            self.assertEqual(closed[0]["end"]["outcome"], "ok")
            self.assertEqual(closed[0]["ctx"], {})
            self.assertEqual(closed[0]["attrs"], {})
            self.assertEqual(
                set(closed[0]),
                {"span", "name", "key", "issuer", "peer", "ctx", "attrs", "t_mono_ns", "real_ns", "end", "duration_ns"},
            )
            self.assertEqual(
                set(closed[0]["end"]),
                {"t_mono_ns", "real_ns", "outcome", "code", "attrs", "inferred"},
            )
            open_args = dict(span_args, names=["probe.b7.open"])
            open_spans = observe.request("spans", open_args)["spans"]
            self.assertEqual(len(open_spans), 1)
            self.assertEqual(open_spans[0]["span"], open_begin["span"])
            self.assertIsNone(open_spans[0]["end"])
            self.assertIsNone(open_spans[0]["duration_ns"])
            filtered = observe.request(
                "spans", dict(span_args, names=[], ctx={"run": "b7"})
            )["spans"]
            self.assertEqual([item["span"] for item in filtered], [open_begin["span"]])
            args = {
                "from_real_ns": started,
                "to_real_ns": 2**63 - 1,
                "names": [],
                "limit": 1,
                "cursor": None,
            }
            first = observe.request("events", args)
            self.assertEqual(first["started_real_ns"], started)
            self.assertIsInstance(first["oldest_real_ns"], int)
            cursor = first["next"]
            self.assertIsInstance(cursor, str)
            changed = dict(args, from_real_ns=started + 1, cursor=cursor)
            with self.assertRaises(ServerError) as invalid:
                observe.request("events", changed)
            self.assertEqual(invalid.exception.code, "cursor-invalid")

            pages = [first]
            while cursor is not None:
                args = dict(args, cursor=cursor)
                page = observe.request("events", args)
                pages.append(page)
                cursor = page["next"]
            items = [item for page in pages for item in page["events"]]
            # `spans` is narrowed by name, but `events` lists every annotated event in the
            # window, so the open begin this test annotates for B7 is part of that page too.
            self.assertEqual(
                {item["name"] for item in items},
                {
                    "probe.b6.begin",
                    "probe.b6.point",
                    "probe.b6.mapped",
                    "probe.b6.end",
                    "probe.b7.open",
                },
            )
            by_name = {item["name"]: item for item in items}
            self.assertEqual(by_name["probe.b6.begin"]["span"], begin["span"])
            self.assertEqual(by_name["probe.b6.point"]["span"], point["span"])
            self.assertIsNone(by_name["probe.b6.point"]["span"])
            self.assertIsNone(by_name["probe.b6.mapped"]["span"])
            self.assertEqual(by_name["probe.b6.end"]["span"], end["span"])
            self.assertEqual(by_name["probe.b6.end"]["span"], by_name["probe.b6.begin"]["span"])
            self.assertTrue(
                all(
                    set(item)
                    == {
                        "kind", "name", "key", "ctx", "outcome", "code", "attrs", "t_mono_ns",
                        "real_ns", "issuer", "peer", "span", "inferred",
                    }
                    for item in items
                )
            )
            for name in ("probe.b6.begin", "probe.b6.point", "probe.b6.end"):
                self.assertEqual(by_name[name]["ctx"], {})
                self.assertEqual(by_name[name]["attrs"], {})
            self.assertEqual(by_name["probe.b6.mapped"]["ctx"], {"run": "b6", "lane": "conformance"})
            self.assertEqual(by_name["probe.b6.mapped"]["attrs"], {"purpose": "fix1"})
            self.assertEqual(by_name["probe.b7.open"]["span"], open_begin["span"])
            self.assertEqual(by_name["probe.b7.open"]["ctx"], {"run": "b7", "lane": "conformance"})
            self.assertEqual(by_name["probe.b7.open"]["attrs"], {})
            self.assertIsNone(by_name["probe.b6.begin"]["outcome"])
            self.assertIsNone(by_name["probe.b6.point"]["outcome"])
            self.assertIsNone(by_name["probe.b6.mapped"]["outcome"])
            self.assertEqual(by_name["probe.b6.end"]["outcome"], "ok")
            self.assertIsNone(by_name["probe.b7.open"]["outcome"])
            for item in items:
                self.assertIsNone(item["code"])
                self.assertEqual(item["issuer"], f"uid:{os.geteuid()}")
                self.assertFalse(item["inferred"])
                peer = item["peer"]
                self.assertEqual(set(peer), {"pid", "comm", "cgroup"})
                self.assertTrue(peer["pid"] is None or isinstance(peer["pid"], int))
                self.assertTrue(peer["comm"] is None or isinstance(peer["comm"], str))
                cgroup = peer["cgroup"]
                self.assertTrue(cgroup is None or isinstance(cgroup, dict))
                if cgroup is not None:
                    self.assertEqual(set(cgroup), {"dev", "inode"})
                    self.assertIsInstance(cgroup["dev"], int)
                    self.assertIsInstance(cgroup["inode"], int)
        finally:
            if observe is not None:
                observe.close()
            if observer is not None:
                observer.close()
            child.send_signal(signal.SIGTERM)
            self.reap(child)

    def persisted_events(self) -> list[dict]:
        """Decode every event/1 record the probe wrote below its events tier.

        The `spans` verb reads the process-local ring, so a restarted probe cannot see a
        span the previous process closed; the segment is the persisted record. This helper
        is the store side of the signal-path assertion.

        Each record decodes to the event/1 **code** integers for `kind` and `outcome`
        (`hostobs_wire_ref.EVENT_KIND_NAMES`/`EVENT_OUTCOME_NAMES` name them), never to the
        vocabulary strings a request types; a filter that compares them to `"end"` or
        `"abandoned"` matches nothing. `describe_stored_events` prints the names beside the
        codes so a refused assertion shows what the store actually holds.
        """
        hostobs_segment_ref, hostobs_wire_ref = import_reference()

        events_dir = self.store_dir / "events"
        paths = sorted(
            path
            for path in events_dir.iterdir()
            if path.name.endswith(".seg") or path.name.endswith(".seg.open")
        )
        self.assertTrue(paths, f"the probe wrote no event segment below {events_dir}")
        events: list[dict] = []
        for path in paths:
            decoded = hostobs_segment_ref.decode_segment(path.read_bytes())
            self.assertEqual(
                decoded["tail"]["state"], "complete", f"{path.name}: {decoded['tail']}"
            )
            for record in decoded["records"]:
                frame = bytes.fromhex(record["payload_hex"])
                body = hostobs_wire_ref.event_body_from_frame(frame)
                events.append(hostobs_wire_ref.decode_event_payload(body))
        return events

    def describe_stored_events(self, events: list[dict]) -> str:
        """Every decoded event as `kind`/`name`/`key`/`span`/`outcome`/`inferred`, one per line.

        A failing assertion carries the store's real content instead of a count. `kind` and
        `outcome` arrive as code integers, so the name each code maps to is printed beside it
        (`hostobs_wire_ref.event_kind_name`/`event_outcome_name`).
        """
        _, hostobs_wire_ref = import_reference()

        if not events:
            return "  (the store holds no event/1 record)"
        lines = []
        for event in events:
            outcome = event["outcome"]
            outcome_label = (
                "none"
                if outcome == 0
                else f"{outcome}({hostobs_wire_ref.event_outcome_name(outcome)})"
            )
            kind = f"{event['kind']}({hostobs_wire_ref.event_kind_name(event['kind'])})"
            lines.append(
                f"  kind={kind} name={event['name']!r} key={event['key']!r}"
                f" span={event['span']} outcome={outcome_label} inferred={event['inferred']}"
            )
        return "\n".join(lines)

    def test_sigterm_writes_the_inferred_abandoned_end_to_the_store(self) -> None:
        """The signal path must finish the connection with `connection_closed`, not just exit 0."""
        self.use_filesystem_socket()
        observer_listener, observer_address = self.listener_address()
        self.addCleanup(observer_listener.close)
        self.write_config(self.tmpfs_dir, self.store_dir, level="observe")
        self.config.write_text(
            self.config.read_text(encoding="utf-8").replace(
                'levels = ["observe"]', 'levels = ["observe", "observer"]'
            ),
            encoding="utf-8",
        )
        child = self.spawn_probe(
            fdnames="observe:observer", extra_listeners=(observer_listener,)
        )
        observer = None
        try:
            observer = Connection.open(
                observer_address, "observer", client="sigterm-span", timeout_s=CHILD_WAIT_S
            )
            key = f"sigterm-{os.getpid()}-{time.monotonic_ns()}"
            name = "probe.sigterm.begin"
            begin = observer.request(
                "annotate",
                {
                    "kind": "begin",
                    "name": name,
                    "key": key,
                    "ctx": {},
                    "outcome": None,
                    "code": None,
                    "attrs": {},
                },
            )
            self.assertIsInstance(begin["span"], int)
            child.send_signal(signal.SIGTERM)
            _, stderr = self.reap(child)
            self.assertEqual(child.returncode, 0, stderr)
            observer.close()
            observer = None
            events = self.persisted_events()
            _, hostobs_wire_ref = import_reference()
            ends = [
                event
                for event in events
                if hostobs_wire_ref.event_kind_name(event["kind"]) == "end"
                and event["name"] == name
                and event["key"] == key
            ]
            self.assertEqual(
                len(ends),
                1,
                f"no inferred end for {key!r} below {self.store_dir}\n"
                f"stored events ({len(events)}):\n{self.describe_stored_events(events)}\n"
                f"child stderr: {stderr!r}",
            )
            end = ends[0]
            self.assertEqual(end["span"], begin["span"])
            self.assertEqual(
                hostobs_wire_ref.event_outcome_name(end["outcome"]), "abandoned"
            )
            self.assertTrue(end["inferred"])
        finally:
            if observer is not None:
                observer.close()
            child.send_signal(signal.SIGTERM)
            self.reap(child)

    def test_control_name_is_refused_before_any_client_byte(self) -> None:
        child = self.spawn_probe(fdnames="control")
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            client.settimeout(CHILD_WAIT_S)
            client.connect(self.address)
            # The parent's listening descriptor keeps the queued connection from seeing EOF
            # after the probe exits. Drop it before waiting; the child has its own inherited fd.
            self.listener.close()
            _, stderr = self.reap(child)
            self.assertEqual(child.returncode, 2)
            self.assert_one_stderr_line(stderr)
            self.assertIn("control", stderr)
            try:
                got = client.recv(1)
            except (BrokenPipeError, ConnectionResetError):
                got = b""
            self.assertEqual(got, b"")
        finally:
            client.close()
            self.reap(child)

    def test_disk_backed_store_tmpfs_dir_refuses_before_creating_tiers(self) -> None:
        disk_tmpfs_dir = Path(self.temp.name) / "disk-tiers"
        durable_dir = Path(self.temp.name) / "durable-store"
        self.write_config(disk_tmpfs_dir, durable_dir)
        child = self.spawn_probe()
        _, stderr = self.reap(child)
        self.assertEqual(child.returncode, 2)
        self.assertEqual(
            stderr,
            "hostobs-probe: store.tmpfs_dir must be on tmpfs; "
            "store.dir is durable storage\n",
        )
        self.assertFalse(disk_tmpfs_dir.exists())
        self.assertFalse(durable_dir.exists())

    def test_missing_config_is_refused(self) -> None:
        child = self.spawn_probe(with_config=False)
        _, stderr = self.reap(child)
        self.assertEqual(child.returncode, 2)
        self.assert_one_stderr_line(stderr)
        self.assertIn("--config", stderr)


if __name__ == "__main__":
    unittest.main()
