"""Render and maintain the NL-70 tester-unified receipt row."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

RECEIPT_ROW_START = "<!-- BEGIN NL-70 TESTER-UNIFIED RECEIPT ROW -->"
RECEIPT_ROW_END = "<!-- END NL-70 TESTER-UNIFIED RECEIPT ROW -->"

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_RECEIPT = (
    PROJECT_DIR
    / "nyxloom-trove"
    / "reports"
    / "nyxloom-NL70-tester-unified-receipt-2026-12-13.json"
)
DEFAULT_REPORT = (
    PROJECT_DIR
    / "nyxloom-trove"
    / "reports"
    / "nyxloom-NL70-series-report-2026-12-13.md"
)


def render_nl70_receipt_row(receipt: Mapping[str, object]) -> str:
    """Render the Markdown cells represented by the committed receipt."""
    try:
        claims = receipt["claims"]
        if not isinstance(claims, list) or len(claims) < 2:
            raise ValueError("receipt claims must contain R0 and R1 entries")
        r0, r1 = claims[0], claims[1]
        if not isinstance(r0, Mapping) or not isinstance(r1, Mapping):
            raise ValueError("receipt R0 and R1 claims must be objects")
        if r0["rigor"] != "R0" or r1["rigor"] != "R1":
            raise ValueError("receipt claims must be ordered R0 then R1")
        coverage = r1["coverage"]
        if not isinstance(coverage, Mapping):
            raise ValueError("receipt R1 coverage must be an object")
        judgment = receipt["judgment"]
        if not isinstance(judgment, Mapping):
            raise ValueError("receipt judgment must be an object")
        r1_judgment = judgment["r1"]
        resolved = judgment["resolved"]
        artifacts = receipt["artifact_paths"]
        if not all(
            isinstance(value, Mapping) for value in (r1_judgment, resolved, artifacts)
        ):
            raise ValueError("receipt judgment and artifact paths must be objects")
        return (
            f"`{receipt['run_id']}` at commit `{receipt['commit']}` on "
            f"`{receipt['host']}`, lane `{receipt['lane']}` | "
            f"`{receipt['outcome']}`, exit "
            f"`{receipt['exit_code']}`; base `{resolved['base']}`; "
            f"R0 `{r0['status']}` / R1 `{r1['status']}`; "
            f"R1 `{r1_judgment['mode']}`: "
            f"{coverage['covered']:,}/{coverage['executable']:,} "
            "changed executable lines, "
            f"{coverage['branches_covered']:,}/{coverage['branches_total']:,} branches "
            f"in that judgment, {coverage['pct']:.1f}% combined line+branch coverage, "
            f"{coverage['considered']} changed source files; "
            f"scope `{receipt['scope']}`; "
            f"slice OOM-kill event delta `{receipt['slice_oom_kill_delta']}` | "
            f"`{artifacts['committed_receipt']}`; `{artifacts['wrapper_log']}`; "
            f"`{artifacts['verdict_json']}`; `{artifacts['controller_artifacts_dir']}`"
        )
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"invalid NL-70 receipt shape: {error}") from error


def replace_receipt_row(report: bytes, row: str) -> bytes:
    """Replace the one marked receipt row while preserving all other bytes."""
    try:
        report.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("report is not valid UTF-8") from error

    start_marker = RECEIPT_ROW_START.encode("ascii")
    end_marker = RECEIPT_ROW_END.encode("ascii")
    if report.count(start_marker) != 1:
        raise ValueError("report must contain exactly one receipt-row BEGIN marker")
    if report.count(end_marker) != 1:
        raise ValueError("report must contain exactly one receipt-row END marker")

    start = report.index(start_marker)
    end = report.index(end_marker)
    if start >= end:
        raise ValueError("receipt-row BEGIN marker must precede its END marker")
    if b"\n" in report[start:end] or b"\r" in report[start:end]:
        raise ValueError("receipt-row markers must be on the same line")
    if "\n" in row or "\r" in row:
        raise ValueError("rendered receipt row must occupy one line")

    return (
        report[: start + len(start_marker)]
        + b" "
        + row.encode("utf-8")
        + b" "
        + report[end:]
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render or update the NL-70 tester-unified receipt row."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="update the marked row")
    mode.add_argument("--check", action="store_true", help="check without writing")
    parser.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        receipt_data = json.loads(args.receipt.read_text(encoding="utf-8"))
        if not isinstance(receipt_data, Mapping):
            raise ValueError("receipt JSON must contain an object")
        report = args.report.read_bytes()
        row = render_nl70_receipt_row(receipt_data)
        updated = replace_receipt_row(report, row)
        if args.check:
            if updated == report:
                print("nl70_receipt_row: report row is current", file=sys.stderr)
                return 0
            print(
                "nl70_receipt_row: report row is stale; "
                "re-run with --write (instead of --check)",
                file=sys.stderr,
            )
            return 1
        if args.write:
            if updated != report:
                args.report.write_bytes(updated)
        else:
            sys.stdout.write(updated.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        print(f"nl70_receipt_row: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
