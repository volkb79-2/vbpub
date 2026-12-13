#!/usr/bin/env python3
"""The live-demo verdict, the recorded-transcript mode, plus an opt-in fixture run."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

HOSTOBS = Path(__file__).resolve().parents[2]
SCRIPT = HOSTOBS / "tools" / "live-demo.py"
FIXTURE_CGROUP = HOSTOBS / "crates" / "kernel" / "tests" / "fixtures" / "cgroupfs"


def load_demo():
    spec = importlib.util.spec_from_file_location("hostobs_live_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DEMO = load_demo()


def transcript(
    ticks: str,
    *,
    operator: str = (
        "tick\tseq=3\tentity=/\tmetric=cpu.usage_usec\tvalue=U64(300)\tquality=ok"
    ),
    status: int = 0,
    probe_stderr: str = "",
    observe_status: int = 0,
    operator_status: int = 0,
    closed_observe: str | None = None,
    closed_operator: str | None = None,
) -> str:
    kind = "graceful SIGTERM" if status == 0 else "SIGTERM" if status == -15 else "exit"
    if closed_observe is None:
        closed_observe = closed(distinct_ticks(ticks))
    if closed_operator is None:
        # `watch` is always run at operator with `--ticks 1`, whatever a fixture prints.
        closed_operator = closed(1)
    return "\n".join(
        [
            DEMO.WATCH_OBSERVE,
            "hello\tlevel=observe\ttick_ms=1000\tmin_interval_ms=1000\tmax_rows=1024"
            "\tmax_block_bytes=1048576\tinterval_ms=1000",
            ticks,
            closed_observe,
            f"watch exit: {observe_status}",
            DEMO.WATCH_OPERATOR,
            operator,
            closed_operator,
            f"watch exit: {operator_status}",
            "=== probe stderr ===",
            probe_stderr,
            "=== probe exit ===",
            f"probe exit: {status} ({kind})",
            "",
        ]
    )


def closed(blocks: int | str, reason: str = "unsubscribed") -> str:
    return f"closed\tblocks={blocks}\treason={reason}"


def distinct_ticks(text: str) -> int:
    seqs = {
        line.split("\t")[1]
        for line in text.splitlines()
        if line.startswith("tick\t") and len(line.split("\t")) > 1
    }
    return len(seqs)


def cpu(seq: int, value: int) -> str:
    return (
        f"tick\tseq={seq}\tentity=/\tmetric=cpu.usage_usec"
        f"\tvalue=U64({value})\tquality=ok"
    )


def row(seq: int, entity: str, metric: str, value: str, quality: str = "ok") -> str:
    return f"tick\tseq={seq}\tentity={entity}\tmetric={metric}\tvalue={value}\tquality={quality}"


def mode(argv: list[str]) -> tuple[int, str, str]:
    """Call the launcher's `main` in-process and capture its stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = DEMO.main(argv)
    return status, out.getvalue(), err.getvalue()


def judged(text: str, ticks: int = 2) -> tuple[int, str, str]:
    """Write `text` to a transcript file and judge it through `--assess-transcript`."""
    with tempfile.TemporaryDirectory(prefix="hostobs-assess-test-") as temporary:
        path = Path(temporary) / "transcript.txt"
        path.write_text(text, encoding="utf-8")
        return mode(["--assess-transcript", str(path), "--ticks", str(ticks)])


class Verdict(unittest.TestCase):
    def test_demo_config_uses_required_store_table_and_separate_tiers(self):
        text = DEMO.config_text(
            Path("/sys/fs/cgroup"),
            Path("/tmp/hostobs-demo/store"),
            Path("/dev/shm/hostobs-demo-tiers"),
        )
        config = tomllib.loads(text)
        self.assertEqual(
            set(config), {"probe", "limits", "store", "resource_limits"}
        )
        # The shipped parser requires the table, so the demo's own configuration carries it even
        # though the demo never asks `resource-limits`; its values are the deployed shape.
        self.assertEqual(
            config["resource_limits"],
            {
                "authored_fragment_roots": [
                    "/usr/lib/systemd/system",
                    "/etc/systemd/system",
                ],
                "systemctl_path": "/usr/bin/systemctl",
                "facts_max_age_ms": 5000,
                "facts_max_entries": 256,
                "facts_max_bytes": 524288,
            },
        )
        self.assertEqual(
            config["limits"],
            {"max_rows": 1024, "annotate_rate_per_s": 50, "annotate_burst": 64},
        )
        self.assertEqual(
            set(config["store"]),
            {"dir", "tmpfs_dir", "events_cap_bytes", "events_ring_bytes"},
        )
        self.assertEqual(
            config["store"],
            {
                "dir": "/tmp/hostobs-demo/store",
                "tmpfs_dir": "/dev/shm/hostobs-demo-tiers",
                "events_cap_bytes": 67_108_864,
                "events_ring_bytes": 4_194_304,
            },
        )

    def test_pass_needs_ordered_ticks_cpu_change_known_qualities_and_sigterm(self):
        passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}"), 2)
        self.assertTrue(passed)
        self.assertEqual(reason, "PASS")

    def test_the_closed_line_must_be_the_client_contract_form_and_block_count(self):
        """(a) The `closed` line must be the client's exact form, count and a live reason.

        `watch` prints exactly `closed<TAB>blocks=<n><TAB>reason=<reason>`
        (`crates/client/examples/watch.rs:307-317`), and the only live reasons its client accepts
        are `unsubscribed` and `client-eof` (`crates/client/src/client.rs:190-196`). The count is
        an integer lower bound because `unsubscribe` can count blocks received before its reply.
        """
        ticks = f"{cpu(1, 100)}\n{cpu(2, 200)}"
        operator = cpu(3, 300)
        cases = (
            (closed(1), closed(1), "observe closed line says blocks=1, fewer than"),
            (closed("2.5"), closed(1), "closed line has no block count"),
            (closed(2, "complete"), closed(1), "not a reason the client accepts"),
            (closed(2, "bogus"), closed(1), "not a reason the client accepts"),
            (closed(2) + "\textra=1", closed(1), "not the client's contract form"),
            (closed(2).replace("blocks", "block"), closed(1), "not the client's contract form"),
            ("", closed(1), "expected one closed line, found 0"),
            (closed(2) + "\n" + closed(2), closed(1), "expected one closed line, found 2"),
            (closed(2), closed(1, "complete"), "not a reason the client accepts"),
            (closed(2), closed(0), "operator closed line says blocks=0, fewer than"),
        )
        for observe_closed, operator_closed, message in cases:
            with self.subTest(closed=observe_closed + " / " + operator_closed):
                passed, reason = DEMO.assess(
                    transcript(
                        ticks,
                        operator=operator,
                        closed_observe=observe_closed,
                        closed_operator=operator_closed,
                    ),
                    2,
                )
                self.assertFalse(passed)
                self.assertIn(message, reason)
        for reason_name in ("unsubscribed", "client-eof"):
            with self.subTest(reason=reason_name):
                passed, reason = DEMO.assess(
                    transcript(
                        ticks,
                        operator=operator,
                        closed_observe=closed(2, reason_name),
                        closed_operator=closed(1, reason_name),
                    ),
                    2,
                )
                self.assertTrue(passed, reason)

        passed, reason = DEMO.assess(
            transcript(
                ticks,
                operator=operator,
                closed_observe=closed(3),
                closed_operator=closed(2),
            ),
            2,
        )
        self.assertTrue(passed, reason)

    def test_every_tick_must_have_the_first_tick_row_count(self):
        passed, reason = DEMO.assess(
            transcript(
                f"{cpu(1, 100)}\n{cpu(2, 200)}\n"
                f"{cpu(2, 300).replace('entity=/', 'entity=/child')}"
            ),
            2,
        )
        self.assertFalse(passed)
        self.assertIn("rows where the first tick has 1", reason)
        self.assertIn("cgroup created or removed", reason)

    def test_tick_sequence_numbers_must_be_consecutive(self):
        passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{cpu(3, 200)}"), 2)
        self.assertFalse(passed)
        self.assertIn("not consecutive", reason)

    def test_operator_section_requires_a_tick_line(self):
        passed, reason = DEMO.assess(
            transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", operator=""), 2
        )
        self.assertFalse(passed)
        self.assertEqual(reason, "expected 1 operator tick block, got 0")

    def test_operator_section_has_exactly_one_tick_sequence(self):
        operator = f"{cpu(3, 300)}\n{cpu(4, 400)}"
        passed, reason = DEMO.assess(
            transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", operator=operator), 2
        )
        self.assertFalse(passed)
        self.assertEqual(reason, "expected 1 operator tick block, got 2")

    def test_every_tick_line_requires_a_sequence(self):
        observe = cpu(1, 100).replace("seq=1\t", "") + "\n" + cpu(2, 200)
        passed, reason = DEMO.assess(transcript(observe), 2)
        self.assertFalse(passed)
        self.assertEqual(reason, "invalid tick sequence None")

        operator = cpu(3, 300).replace("seq=3\t", "")
        passed, reason = DEMO.assess(
            transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", operator=operator), 2
        )
        self.assertFalse(passed)
        self.assertEqual(reason, "invalid tick sequence None")

    def test_operator_tick_cannot_repeat_an_entity_metric_pair(self):
        operator = f"{cpu(3, 300)}\n{cpu(3, 301)}"
        passed, reason = DEMO.assess(
            transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", operator=operator), 2
        )
        self.assertFalse(passed)
        self.assertIn("operator tick seq=3 repeats entity/metric pair", reason)

    def test_observe_tick_cannot_repeat_an_entity_metric_pair(self):
        ticks = "\n".join(
            (cpu(1, 100), cpu(1, 101), cpu(2, 200), cpu(2, 201))
        )
        passed, reason = DEMO.assess(transcript(ticks), 2)
        self.assertFalse(passed)
        self.assertIn("observe tick seq=1 repeats entity/metric pair", reason)

    def test_every_observe_tick_must_be_a_full_client_row(self):
        ticks = "\n".join(("tick\tseq=1\trows=0\tcolumns=0", cpu(2, 200)))
        passed, reason = DEMO.assess(transcript(ticks), 2)
        self.assertFalse(passed)
        self.assertEqual(reason, "observe tick line is not a client row")

    def test_the_operator_stream_is_held_to_the_observe_quality_rules(self):
        """(d) The operator stream carries the observe stream's quality rules.

        Three operator-only injections, none of which touches the observe section:
        an unknown quality code, a numeric value under a non-`ok` code, and the compact
        empty-block form `watch` prints when a block has no rows
        (`crates/client/examples/watch.rs:232-237`).

        The common quality pass rejects the first two. The full-row check rejects the third:
        it carries no `metric`, so the value/quality rule skips it, and a level that measured
        nothing at all (`rows=0`) must not satisfy the operator stream.
        """
        ticks = f"{cpu(1, 100)}\n{cpu(2, 200)}"
        unknown = cpu(3, 300).replace("quality=ok", "quality=future")
        numeric = cpu(3, 300).replace(
            "value=U64(300)\tquality=ok", "value=U64(0)\tquality=absent"
        )
        for operator, message in (
            (unknown, "unknown quality code 'future'"),
            (numeric, "absent quality shows a value"),
            ("tick\tseq=3\trows=0\tcolumns=0", "operator tick line is not a client row"),
        ):
            with self.subTest(operator=operator):
                passed, reason = DEMO.assess(transcript(ticks, operator=operator), 2)
                self.assertFalse(passed)
                self.assertEqual(reason, message)
        # A compact empty-block line in the operator stream is not a zero-row measurement, and
        # a full client row there is accepted.
        passed, reason = DEMO.assess(transcript(ticks, operator=cpu(3, 300)), 2)
        self.assertTrue(passed, reason)

    def test_tick_count_and_order_are_both_checked(self):
        passed, reason = DEMO.assess(transcript(cpu(1, 100)), 2)
        self.assertFalse(passed)
        self.assertIn("expected 2 ticks, got 1", reason)
        passed, reason = DEMO.assess(transcript(f"{cpu(2, 100)}\n{cpu(1, 200)}"), 2)
        self.assertFalse(passed)
        self.assertIn("not increasing", reason)

    def test_static_cpu_is_no_cpu_change(self):
        passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{cpu(2, 100)}"), 2)
        self.assertFalse(passed)
        self.assertIn("no cpu change", reason)

    def test_an_unknown_quality_code_fails(self):
        bad = cpu(2, 200).replace("quality=ok", "quality=future")
        passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{bad}"), 2)
        self.assertFalse(passed)
        self.assertIn("unknown quality code", reason)

    def test_every_non_ok_quality_must_show_not_measured(self):
        for quality in sorted(DEMO.QUALITY_CODES - {"ok"}):
            with self.subTest(quality=quality):
                bad = cpu(2, 200).replace(
                    "value=U64(200)\tquality=ok", f"value=U64(0)\tquality={quality}"
                )
                passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{bad}"), 2)
                self.assertFalse(passed)
                self.assertIn(f"{quality} quality shows a value", reason)

    def test_probe_must_exit_gracefully_after_sigterm(self):
        for status in (-15, 1, 2):
            with self.subTest(status=status):
                passed, reason = DEMO.assess(
                    transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", status=status), 2
                )
                self.assertFalse(passed)
                self.assertIn("did not exit gracefully after SIGTERM", reason)

    def test_a_panic_fails_even_if_the_probe_was_signalled(self):
        passed, reason = DEMO.assess(
            transcript(
                f"{cpu(1, 100)}\n{cpu(2, 200)}",
                probe_stderr="thread 'main' panicked at src/main.rs:10:5",
            ),
            2,
        )
        self.assertFalse(passed)
        self.assertEqual(reason, "probe panicked")

    def test_each_watch_nonzero_exit_and_a_missing_quality_fail(self):
        for kwargs, reason in (
            ({"observe_status": 1}, "watch observe did not exit 0"),
            ({"operator_status": 1}, "watch operator did not exit 0"),
        ):
            with self.subTest(reason=reason):
                passed, found = DEMO.assess(
                    transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", **kwargs), 2
                )
                self.assertFalse(passed)
                self.assertEqual(found, reason)
        bad = cpu(2, 200).replace("\tquality=ok", "")
        passed, reason = DEMO.assess(transcript(f"{cpu(1, 100)}\n{bad}"), 2)
        self.assertFalse(passed)
        self.assertEqual(reason, "row is missing its value or quality")


class TranscriptMode(unittest.TestCase):
    """`--assess-transcript` judges a recording with `assess()`, nothing narrower.

    The guest checker was bash and matched substrings, so a duplicated tick, a tick short
    by rows and a replayed sequence all replayed PASS (HOB-100 gap 1). These fixtures are
    synthetic transcripts that model those three regressions at their smallest size; they are
    not the P-11(b) recordings, which stay outside this repository.
    """

    def test_a_clean_recording_passes(self):
        status, out, err = judged(transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}"))
        self.assertEqual(status, 0, err)
        self.assertEqual(out, "ASSESS PASS\n")
        self.assertEqual(err, "")

    def test_a_duplicated_tick_block_fails(self):
        # seq 2's block printed twice: the same `(entity, metric)` pair in two rows of one
        # block, which the guest checker's distinct-seq count could not see.
        ticks = f"{cpu(1, 100)}\n{cpu(2, 200)}\n{cpu(2, 200)}"
        status, out, err = judged(transcript(ticks))
        self.assertEqual(status, 1, err)
        self.assertIn(
            "ASSESS FAIL observe tick seq=2 repeats entity/metric pair "
            "('/', 'cpu.usage_usec')",
            out,
        )

    def test_a_tick_block_short_by_ten_rows_fails(self):
        # Eleven rows on the first tick and one on the second: the row-count rule.
        first = [cpu(1, 100)] + [
            row(1, f"/child{index}", "mem.current", f"U64({index})") for index in range(10)
        ]
        ticks = "\n".join(first + [cpu(2, 200)])
        status, out, err = judged(transcript(ticks))
        self.assertEqual(status, 1, err)
        self.assertIn(
            "ASSESS FAIL tick seq=2 has 1 rows where the first tick has 11; a cgroup created "
            "or removed during the run changes the row count, so repeat the run on a quiet "
            "target",
            out,
        )

    def test_a_replayed_sequence_fails(self):
        ticks = "\n".join((cpu(2, 200), cpu(3, 300), cpu(2, 210), cpu(4, 400)))
        status, out, err = judged(transcript(ticks), 3)
        self.assertEqual(status, 1, err)
        self.assertIn("ASSESS FAIL observe tick sequence is not increasing: 3 then 2", out)

    def test_a_block_count_above_the_requested_ticks_passes(self):
        status, out, err = judged(
            transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", closed_observe=closed(600))
        )
        self.assertEqual(status, 0, err)
        self.assertEqual(out, "ASSESS PASS\n")

    def test_a_malformed_closed_line_fails(self):
        # The expected text is the message `assess()` prints, verbatim and contiguous: this
        # mode prefixes `assess()`'s own reason with `ASSESS FAIL <label>: `, so an assertion on
        # a fragment the reason containing it only embeds would pass here and fail in the lane
        # (measured: the first version of this test asserted a phrase the reason never prints).
        for closed_observe, message in (
            (
                closed("6x0"),
                # `close_line` prints the line with `repr()`, so its tabs are the two
                # characters backslash-t, not a tab: the expectation is a raw string for that
                # reason, and a real tab here would make the assertion unfindable.
                r"closed line has no block count: 'closed\tblocks=6x0\treason=unsubscribed'",
            ),
            (
                closed(2) + "\textra=1",
                r"closed line is not the client's contract form: "
                r"'closed\tblocks=2\treason=unsubscribed\textra=1'",
            ),
        ):
            with self.subTest(closed=closed_observe):
                status, out, err = judged(
                    transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}", closed_observe=closed_observe)
                )
                self.assertEqual(status, 1, err)
                self.assertIn(f"ASSESS FAIL observe: {message}", out)

    def test_an_unknown_quality_code_fails(self):
        bad = cpu(2, 200).replace("quality=ok", "quality=ok-ish")
        status, out, err = judged(transcript(f"{cpu(1, 100)}\n{bad}"))
        self.assertEqual(status, 1, err)
        self.assertIn("ASSESS FAIL unknown quality code 'ok-ish'", out)

    def test_a_non_ok_quality_with_a_value_fails(self):
        bad = cpu(2, 200).replace("value=U64(200)\tquality=ok", "value=U64(0)\tquality=absent")
        status, out, err = judged(transcript(f"{cpu(1, 100)}\n{bad}"))
        self.assertEqual(status, 1, err)
        self.assertIn("ASSESS FAIL absent quality shows a value", out)

    def test_a_run_argument_beside_the_mode_is_a_usage_refusal(self):
        with tempfile.TemporaryDirectory(prefix="hostobs-assess-test-") as temporary:
            path = Path(temporary) / "transcript.txt"
            path.write_text(transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}"), encoding="utf-8")
            for exclusive in (
                ("--probe", "/bin/true"),
                ("--watch", "/bin/true"),
                ("--cgroup-root", "/sys/fs/cgroup"),
                ("--out", str(Path(temporary) / "out.txt")),
            ):
                with self.subTest(option=exclusive[0]):
                    status, out, err = mode(
                        ["--assess-transcript", str(path), exclusive[0], exclusive[1],
                         "--ticks", "2"]
                    )
                    self.assertEqual(status, 2)
                    self.assertEqual(out, "")
                    self.assertIn(
                        f"{exclusive[0]} cannot be combined with --assess-transcript", err
                    )

    def test_a_missing_transcript_path_is_a_usage_refusal_naming_it(self):
        missing = "/nonexistent/hostobs-transcript.txt"
        status, out, err = mode(["--assess-transcript", missing, "--ticks", "2"])
        self.assertEqual(status, 2)
        self.assertEqual(out, "")
        self.assertIn(f"cannot read --assess-transcript {missing}", err)

    def test_the_mode_requires_a_valid_tick_count(self):
        for argv, message in (
            (["--assess-transcript", "/nonexistent/hostobs-transcript.txt"], "--ticks is required"),
            (
                ["--assess-transcript", "/nonexistent/hostobs-transcript.txt", "--ticks", "0"],
                "--ticks must be greater than zero",
            ),
        ):
            with self.subTest(argv=argv):
                status, out, err = mode(argv)
                self.assertEqual(status, 2)
                self.assertEqual(out, "")
                self.assertIn(message, err)

    def test_a_non_integer_tick_count_is_a_usage_refusal(self):
        status, out, err = mode(
            ["--assess-transcript", "/nonexistent/hostobs-transcript.txt", "--ticks", "two"]
        )
        self.assertEqual(status, 2)
        self.assertEqual(out, "")
        self.assertIn("invalid tick count 'two'", err)

    def test_an_unreadable_transcript_is_a_usage_refusal(self):
        # A directory is the cheap unreadable path: the mode reports the `OSError`, not a FAIL.
        with tempfile.TemporaryDirectory(prefix="hostobs-assess-test-") as temporary:
            status, out, err = mode(["--assess-transcript", temporary, "--ticks", "2"])
        self.assertEqual(status, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read --assess-transcript", err)

    def test_a_refusal_names_the_path_as_typed_and_the_resolved_one_when_they_differ(self):
        # A typed path through a symlink is the case where the two spellings differ; the refusal
        # must name the caller's spelling first and the resolved one only beside it.
        with tempfile.TemporaryDirectory(prefix="hostobs-assess-test-") as temporary:
            target = Path(temporary) / "real.txt"
            target.write_text(transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}"), encoding="utf-8")
            missing_link = Path(temporary) / "dangling.txt"
            missing_link.symlink_to(Path(temporary) / "gone.txt")
            status, out, err = mode(["--assess-transcript", str(missing_link), "--ticks", "2"])
            self.assertEqual(status, 2)
            self.assertEqual(out, "")
            self.assertIn(f"cannot read --assess-transcript {missing_link}", err)
            self.assertIn("(resolved: ", err)
            self.assertIn(f"(resolved: {missing_link.resolve()})", err)
            # When both spellings are the same path, a refusal carries the typed path alone: the
            # suffix is what a caller sees only when the two spellings actually differ.
            directory = Path(temporary) / "a-directory"
            directory.mkdir()
            status, out, err = mode(["--assess-transcript", str(directory), "--ticks", "2"])
            self.assertEqual(status, 2)
            self.assertIn(f"cannot read --assess-transcript {directory}:", err)
            self.assertNotIn("(resolved:", err)
            # And a readable recording at one spelling still passes.
            status, out, err = mode(["--assess-transcript", str(target), "--ticks", "2"])
            self.assertEqual(status, 0, err)
            self.assertEqual(out, "ASSESS PASS\n")

    def test_the_mode_needs_no_container_marker(self):
        # The marker guards the run's `SIGTERM`; judging a recording signals nothing.
        with mock.patch.object(DEMO, "CONTAINER_MARKER", Path("/nonexistent/hostobs-marker")):
            status, out, err = judged(transcript(f"{cpu(1, 100)}\n{cpu(2, 200)}"))
        self.assertEqual(status, 0, err)
        self.assertEqual(out, "ASSESS PASS\n")


@unittest.skipUnless(
    os.environ.get("HOSTOBS_PROBE_BIN") and os.environ.get("HOSTOBS_WATCH_BIN"),
    "live integration needs HOSTOBS_PROBE_BIN and HOSTOBS_WATCH_BIN; the conformance "
    "lane builds only the probe until a lane change for the watch example",
)
class FixtureLiveRun(unittest.TestCase):
    def test_static_fixture_fails_for_no_cpu_change(self):
        with tempfile.TemporaryDirectory(prefix="hostobs-live-test-") as temporary:
            out = Path(temporary) / "transcript.txt"
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(SCRIPT),
                    "--probe",
                    os.environ["HOSTOBS_PROBE_BIN"],
                    "--watch",
                    os.environ["HOSTOBS_WATCH_BIN"],
                    "--ticks",
                    "2",
                    "--cgroup-root",
                    str(FIXTURE_CGROUP),
                    "--out",
                    str(out),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=45,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("FAIL no cpu change", result.stdout)
            self.assertEqual(out.read_text(encoding="utf-8"), result.stdout)


if __name__ == "__main__":
    unittest.main()
