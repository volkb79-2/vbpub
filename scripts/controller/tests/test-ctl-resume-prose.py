#!/usr/bin/env python3
"""test-ctl-resume-prose — the CTL-193 verb's refusals, its always-present header, and resolution.

Three measured defects this file exists to stop recurring (all found on the 2026-12-24 migration,
after the verb shipped on main):

1. THE HEADER ITSELF RAISED. `overshoot` was assigned only inside the refit `if`, so a render that
   ALREADY fit the budget -- a generous budget over a short session, the common successor case --
   hit `UnboundLocalError` at the header line. Measured: `--words 400 --budget 9000` on
   `harness-audit` exited with a traceback and rc=1. Every arm below runs with the real CLI, so the
   header is on the path whether or not the refit runs.

2. A NAMESPACED pi ID NEVER RESOLVED. `pi_transcript` required a uuid or a `[0-9a-f]{17,}$` tail;
   `vbpub-assay-20261209T204625Z-573920` matches neither (its tail carries `T` and `-`), so the verb
   REFUSED while two matching transcripts sat in the store. assay's own migration agent hit this.

3. THE OLDEST MATCH WAS SERVED. `sorted(hits)[0]` is chronologically OLDEST-first, because the pi
   store's filename starts with an ISO-UTC stamp. Newest-by-mtime is the right rule, and it is
   load-bearing: a resumed session keeps its ORIGINAL filename while running for days, so the
   lexicographically-earlier name can hold the most recent prose.

Run: python3 -I scripts/controller/tests/test-ctl-resume-prose.py   (also wired into run-suite.sh;
a test the lane never runs is a test that regresses silently -- CTL-192).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

VERB = Path(os.environ.get("CTL_RESUME_PROSE_SCRIPT") or (Path(__file__).resolve().parent.parent / "ctl-resume-prose.py"))
failures = 0


def fail(message: str) -> None:
    global failures
    failures += 1
    print(f"FAIL: {message}", file=sys.stderr)


def check(label: str, condition: bool, why: str) -> None:
    if condition:
        print(f"PASS {label}")
    else:
        fail(f"{label}: {why}")


def run(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(VERB), *args],
        capture_output=True, text=True, env={**os.environ, **(env or {})},
    )


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record) + "\n")


def iso(stamp: str) -> str:
    # a real transcript timestamp, so the module's own readers accept the fixture
    return f"2026-12-{stamp}T12:00:00.000Z"


def claude_records(words: int) -> list[dict]:
    prose = " ".join(f"w{n}" for n in range(words))
    return [
        {"type": "user", "timestamp": iso("10"), "message": {"role": "user", "content": "write it"}},
        {"type": "assistant", "timestamp": iso("11"), "message": {
            "role": "assistant", "content": [{"type": "text", "text": prose}]}},
    ]


def pi_records(words: int) -> list[dict]:
    prose = " ".join(f"p{n}" for n in range(words))
    return [
        {"type": "user", "timestamp": iso("12"), "message": {"role": "user", "content": "next"}},
        {"type": "assistant", "timestamp": iso("13"), "message": {
            "role": "assistant", "content": [{"type": "text", "text": prose}]}},
    ]


def main() -> int:
    # 1. THE CONTRACT: help works and refuses nothing. A verb with a broken import or a bad
    #    argparse default fails HERE, before any fixture can blame the environment.
    help_run = run(["--help"])
    check("help", help_run.returncode == 0 and "resume-prose" in help_run.stdout,
          f"rc={help_run.returncode} stderr={help_run.stderr[:200]}")

    # 2. HEADER ON EVERY PATH (defect 1). A short transcript and a GENEROUS budget: the already-fitted
    #    branch is taken, so the header runs with `overshoot` never assigned by the refit. Before the
    #    fix this exited with UnboundLocalError; the assertion is rc==0, which no overshoot note can fake.
    with tempfile.TemporaryDirectory(prefix="resume-prose-test.") as scratch:
        root = Path(scratch)
        short = root / "short.jsonl"
        write_jsonl(short, claude_records(10))
        # `--transcript` is an OVERRIDE for a NAMED role (`role` is required and labels the header),
        # so every arm passes one. A CLI that silently accepted a transcript with no role would print
        # an unlabelled prose block, which is worse on a resume than a refusal.
        for label, args in (
            ("header-generous-budget", ["harness-audit", "--transcript", str(short), "--words", "400", "--budget", "9000"]),
            ("header-tight-budget", ["harness-audit", "--transcript", str(short), "--words", "400", "--budget", "300"]),
            ("header-no-budget", ["harness-audit", "--transcript", str(short), "--words", "40"]),
        ):
            outcome = run(args)
            check(label, outcome.returncode == 0,
                  f"rc={outcome.returncode} stderr={outcome.stderr.strip().splitlines()[-1:] }")
            check(f"{label}-served", bool(outcome.stdout.strip()),
                  "a successful serve must print prose, not an empty block")
            check(f"{label}-says-size", "B)" in outcome.stderr or "B," in outcome.stderr,
                  f"the header must state the served size: {outcome.stderr.strip().splitlines()[-1:]}")

        # 3. A REFUSAL NAMES WHAT IS MISSING (the module's stated contract). An EMPTY transcript must
        #    refuse with its own reason, never serve a blank block that reads as "nothing to say".
        empty = root / "empty.jsonl"
        write_jsonl(empty, [])
        outcome = run(["harness-audit", "--transcript", str(empty)])
        check("refuse-empty", outcome.returncode != 0, "an empty transcript must not serve as success")
        check("refuse-empty-names-it", "EMPTY" in outcome.stderr.upper(),
              f"the refusal must say EMPTY: {outcome.stderr.strip()[:200]}")

        # 4. A MISSING ROLE ID REFUSES AND NAMES THE FILE. `witness-norole` is not in the index, so a
        #    refusal is correct -- and it must point at the index rather than fail with a bare traceback.
        outcome = run(["witness-norole"])
        check("refuse-unrecorded", outcome.returncode != 0, "an unrecorded role must refuse")
        check("refuse-unrecorded-names-index", "index.tsv" in outcome.stderr,
              f"the refusal must name the index: {outcome.stderr.strip()[:200]}")

        # 5. NON-FILE TRANSCRIPT REFUSES.
        outcome = run(["harness-audit", "--transcript", str(root / "nope.jsonl")])
        check("refuse-missing-transcript", outcome.returncode != 0 and "not a regular file" in outcome.stderr,
              f"a missing transcript path must refuse: {outcome.stderr.strip()[:200]}")

        # 6. RESOLUTION: NAMESPACED pi ID (defect 2) AND NEWEST WINS (defect 3).
        #
        #    Tested through resolve() ITSELF, with a fake store on the module's own seams, rather than
        #    by faking the extract binary: resolve() is where both defects lived, and a fake extract
        #    would make the assertion a size comparison that a different tool version could move.
        #    Both defects are invisible without a store holding TWO matches, so the fixture writes two:
        #    the lexicographically EARLIER name is given the NEWER mtime, which is exactly the
        #    resumed-session shape measured on assay (a session keeps its original filename while it
        #    keeps running -- the 12-09 file was still running on 12-13).
        store = root / "pi-store"
        namespace = "vbpub-witness-20261209T204625Z-573920"
        older = store / f"2026-12-09T20-52-51-818Z_{namespace}.jsonl"
        newer = store / f"2026-12-12T01-22-56-967Z_{namespace}.jsonl"
        write_jsonl(older, pi_records(30))
        write_jsonl(newer, pi_records(90))

        index = root / "index.tsv"
        index.write_text(f"witness-role\t{namespace}\n", encoding="utf-8")
        state_root = root  # CTL_STATE_ROOT: the module looks for <root>/sessions/index.tsv
        (root / "sessions").mkdir()
        (root / "sessions" / "index.tsv").write_text(index.read_text(encoding="utf-8"), encoding="utf-8")

        os.environ["CTL_STATE_ROOT"] = str(state_root)
        os.environ["PI_CTL_SESSION_DIR"] = str(store)

        import importlib.util
        spec = importlib.util.spec_from_file_location("ctl_resume_prose_witness", VERB)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)

        # EXTRACT IS CONFIG, NOT A LITERAL (defect 4, the class test-config-centralized.sh
        # enforces). The default lives in
        # `.env.controller`; the verb must READ it (not carry the literal that
        # `test-config-centralized.sh` fails on), a real env var must WIN, and a defaults file
        # without the key must REFUSE rather than silently invent one. Three directions, so neither
        # "always the shipped literal" nor "ignore the file" nor "guess when absent" can pass.
        shipped = module.DEFAULTS
        saved_env = os.environ.pop("CTL_EXTRACT_BIN", None)
        try:
            from_shipped = module.resolve_extract()
            check("extract-from-config", from_shipped == "nyxloom-harness",
                  f".env.controller must supply the default, got {from_shipped!r}")
            os.environ["CTL_EXTRACT_BIN"] = "/custom/extractor"
            check("extract-env-wins", module.resolve_extract() == "/custom/extractor",
                  "a real environment variable must win over the committed default")
            os.environ.pop("CTL_EXTRACT_BIN", None)
            keyless = state_root.parent / "keyless.env.controller"
            keyless.write_text("SOMETHING_ELSE=1\n")
            module.DEFAULTS = keyless
            try:
                invented = module.resolve_extract()
            except module.Refusal:
                check("extract-missing-key-refuses", True, "")
            else:
                check("extract-missing-key-refuses", False,
                      f"a defaults file without the key must refuse, got {invented!r}")
        finally:
            module.DEFAULTS = shipped
            if saved_env is not None:
                os.environ["CTL_EXTRACT_BIN"] = saved_env

        # NAMESPACED ID (defect 2): before the fix this raised Refusal while both files existed.
        try:
            fmt, served = module.resolve("witness-role")
        except Exception as error:  # noqa: BLE001 - the failure IS the assertion
            fmt, served = None, None
            check("resolve-namespaced", False,
                  f"a namespaced pi id must resolve (defect 2), got {type(error).__name__}: {error}")
        else:
            check("resolve-namespaced", fmt == "pi", f"the namespaced id must resolve to pi, got {fmt!r}")

        # NEWEST BY MTIME, BOTH DIRECTIONS (defect 3). Each arm moves the mtimes and asserts the served
        # path follows -- so neither "always first" nor "always last" nor "oldest name" can pass.
        def served_name() -> str:
            _fmt, path = module.resolve("witness-role")
            return path.name

        os.utime(newer, (1_797_000_000, 1_797_000_000))
        os.utime(older, (1_797_170_000, 1_797_170_000))
        check("resolve-earlier-name-newest-mtime", served_name() == older.name,
              f"mtime, not name order, must decide: served {served_name()!r}, want {older.name!r}")

        os.utime(newer, (1_797_200_000, 1_797_200_000))
        os.utime(older, (1_797_000_000, 1_797_000_000))
        check("resolve-later-name-newest-mtime", served_name() == newer.name,
              f"mtime, not name order, must decide: served {served_name()!r}, want {newer.name!r}")

    if failures:
        print(f"FAIL: ctl-resume-prose ({failures} assertion(s))", file=sys.stderr)
        return 1
    print("PASS ctl-resume-prose")
    return 0


if __name__ == "__main__":
    sys.exit(main())
