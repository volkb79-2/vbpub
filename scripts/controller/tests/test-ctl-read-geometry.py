#!/usr/bin/env python3
"""test-ctl-read-geometry -- the read-geometry helper's subcommands against a fake state tree.

Exercises `scripts/controller/ctl-read-geometry.py` (AGC-84, Step 4 read side): the export-gated
`state-dir` and `handoff` predicates of `resume-read.sh` and the no-argument `derive-topic`
derivation (carriers -> session binding/index/marker -> cwd). Every arm mirrors a bash arm in
`test-resume-read.sh`, which fails through the helper when it is present and keeps its own bash
body as the fallback when it is absent.

Run: python3 -I scripts/controller/tests/test-ctl-read-geometry.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HELPER = Path(os.environ.get("CTL_READ_GEOMETRY_SCRIPT") or (Path(__file__).resolve().parent.parent / "ctl-read-geometry.py"))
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


def run(args: list[str], env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
    clean = {
        key: value for key, value in os.environ.items()
        if key not in ("AGCTL_TOPIC", "CTX_TOPIC", "PI_CTL_NAME", "CTL_SESSION_ID", "CLAUDE_CODE_SESSION_ID",
                       "CTX_ROLE", "CTL_SESSION_DIR", "RESUME_SESSION_DIR", "RESUME_HANDOFF_DIR",
                       "RESUME_READ_STATE", "RESUME_READ_REPO")
    }
    clean.update(env or {})
    return subprocess.run(
        [sys.executable, "-I", str(HELPER), *args],
        capture_output=True, text=True, env=clean, cwd=str(cwd) if cwd else None,
    )


def main() -> int:
    help_run = run(["--help"])
    check("help", help_run.returncode == 0 and "ctl-read-geometry" in help_run.stdout,
          f"rc={help_run.returncode} stderr={help_run.stderr[:200]}")
    check("help-names-subcommands", all(word in help_run.stdout for word in ("state-dir", "handoff", "derive-topic")),
          help_run.stdout[:200])
    bad = run([])
    check("no-args-refused", bad.returncode == 2 and "usage:" in bad.stderr, f"rc={bad.returncode} {bad.stderr[:200]}")
    unknown = run(["nope", "x"])
    check("unknown-subcommand-refused", unknown.returncode == 2 and "usage:" in unknown.stderr,
          f"rc={unknown.returncode}")
    wrong_arity = run(["state-dir", "role"])
    check("wrong-arity-refused", wrong_arity.returncode == 2, f"rc={wrong_arity.returncode}")

    with tempfile.TemporaryDirectory(prefix="read-geometry-test.") as scratch:
        root = Path(scratch)
        state = root / ".controller-state"
        (state / "sessions").mkdir(parents=True)
        (state / "role").mkdir()
        (state / "sessions" / "reg").mkdir()
        (state / "sessions" / "reg" / "STATE.md").write_text("s\n", encoding="utf-8")
        (state / "sessions" / "regh").mkdir()
        (state / "sessions" / "regh" / "HANDOFF.md").write_text("h\n", encoding="utf-8")
        (state / "sessions" / "unowned").mkdir()
        (state / "sessions" / "unowned" / "STATE.md").write_text("s\n", encoding="utf-8")
        (state / "sessions" / "unowned" / "HANDOFF.md").write_text("h\n", encoding="utf-8")
        (state / "sessions" / "index.tsv").write_text("role\treg\nrole\tregh\nother\totherrow\n", encoding="utf-8")

        # state-dir: unregistered export ignored, registered export with STATE served
        out = run(["state-dir", "role", str(state)], {"CTL_SESSION_DIR": str(state / "sessions" / "unowned")})
        check("state-ignores-unowned-export", out.returncode == 0 and out.stdout.strip() == str(state / "sessions" / "reg"),
              f"rc={out.returncode} out={out.stdout!r} err={out.stderr[:200]}")
        out = run(["state-dir", "role", str(state)], {"CTL_SESSION_DIR": str(state / "sessions" / "reg")})
        check("state-serves-owned-export", out.returncode == 0 and out.stdout.strip() == str(state / "sessions" / "reg"),
              out.stdout)
        out = run(["state-dir", "nosuch", str(state)], {})
        check("state-falls-back-to-role-dir", out.returncode == 0 and out.stdout.strip() == str(state / "nosuch"),
              out.stdout)

        # handoff: RESUME_HANDOFF_DIR existence-gated; export ownership-gated; row scan
        empty = root / "emptyoverride"
        empty.mkdir()
        out = run(["handoff", "role", str(state)], {"RESUME_HANDOFF_DIR": str(empty)})
        check("handoff-skips-empty-override", out.returncode == 0 and out.stdout.strip() == str(state / "sessions" / "regh"),
              out.stdout)
        override = root / "override"
        override.mkdir()
        (override / "HANDOFF.md").write_text("h\n", encoding="utf-8")
        out = run(["handoff", "role", str(state)], {"RESUME_HANDOFF_DIR": str(override)})
        check("handoff-serves-explicit-override", out.stdout.strip() == str(override), out.stdout)
        out = run(["handoff", "role", str(state)], {"CTL_SESSION_DIR": str(state / "sessions" / "unowned")})
        check("handoff-ignores-unowned-export", out.stdout.strip() == str(state / "sessions" / "regh"), out.stdout)
        out = run(["handoff", "nosuch", str(state)], {})
        check("handoff-falls-back-to-role-dir", out.stdout.strip() == str(state / "nosuch"), out.stdout)

        # derive-topic: carriers, session evidence, cwd
        (state / "noarg-a").mkdir()
        (state / "noarg-a" / "STATE.md").write_text("a\n", encoding="utf-8")
        (state / "noarg-b").mkdir()
        (state / "noarg-b" / "STATE.md").write_text("b\n", encoding="utf-8")
        sid = state / "sessions" / "sid-topic"
        sid.mkdir()
        (sid / "topic").write_text("noarg-a\n", encoding="utf-8")
        sid_both = state / "sessions" / "sid-both"
        sid_both.mkdir()
        (sid_both / "topic").write_text("noarg-a\n", encoding="utf-8")
        (sid_both / "binding.json").write_text(
            '{"schema": "agctl-session-binding/1", "session_id": "sid-both", "topic": "noarg-b", '
            '"role": "", "harness": "claude"}\n', encoding="utf-8")
        sid_bad = state / "sessions" / "sid-bad"
        sid_bad.mkdir()
        (sid_bad / "topic").write_text("../escape\n", encoding="utf-8")
        sid_main = state / "sessions" / "sid-main"
        sid_main.mkdir()
        (sid_main / "topic").write_text("main\n", encoding="utf-8")
        sid_legacy = state / "sessions" / "sid-legacy"
        sid_legacy.mkdir()
        (sid_legacy / "role").write_text("noarg-b\n", encoding="utf-8")

        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-topic"})
        check("derive-marker", out.returncode == 0 and out.stdout.strip() == "noarg-a",
              f"rc={out.returncode} {out.stdout!r} {out.stderr[:200]}")
        out = run(["derive-topic", str(state)], {"CTL_SESSION_ID": "sid-topic"})
        check("derive-ctl-session-id", out.stdout.strip() == "noarg-a", out.stdout)
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-both"})
        check("derive-conflict-refused", out.returncode == 2 and out.stdout == "",
              f"rc={out.returncode} {out.stdout!r} {out.stderr[:200]}")
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-bad"})
        check("derive-malformed-marker-skipped", out.returncode == 0 and out.stdout == "",
              f"rc={out.returncode} {out.stdout!r}")
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-legacy"})
        check("derive-legacy-role-marker-ignored", out.returncode == 0 and out.stdout == "",
              f"rc={out.returncode} {out.stdout!r}")
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-main"})
        check("derive-main-alias", out.stdout.strip() == "main", out.stdout)
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-topic", "CTX_TOPIC": "noarg-b"})
        check("derive-ctx-topic-beats-marker", out.stdout.strip() == "noarg-b", out.stdout)
        out = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "sid-topic", "CTX_ROLE": "noarg-b"})
        check("derive-ctx-role-ignored", out.stdout.strip() == "noarg-a", out.stdout)
        out = run(["derive-topic", str(state)], {"AGCTL_TOPIC": "noarg-b"})
        check("derive-agctl-topic-carrier", out.stdout.strip() == "noarg-b", out.stdout)
        out = run(["derive-topic", str(state)], {"PI_CTL_NAME": "vbpub-noarg-a"})
        check("derive-pi-alias-carrier", out.stdout.strip() == "noarg-a", out.stdout)
        out = run(["derive-topic", str(state)], {}, cwd=state / "noarg-b")
        check("derive-cwd-topic", out.returncode == 0 and out.stdout.strip() == "noarg-b",
              f"rc={out.returncode} {out.stdout!r} {out.stderr[:200]}")
        out = run(["derive-topic", str(state)], {}, cwd=root)
        check("derive-nothing-empty", out.returncode == 0 and out.stdout == "", f"rc={out.returncode} {out.stdout!r}")
        outside = root / "outside-noarg"
        outside.mkdir()
        out = run(["derive-topic", str(state)], {}, cwd=outside)
        check("derive-cwd-outside-state-empty", out.returncode == 0 and out.stdout == "", out.stdout)
        bad_id = run(["derive-topic", str(state)], {"CLAUDE_CODE_SESSION_ID": "../escape"})
        check("derive-malformed-session-id-skipped", bad_id.returncode == 0 and bad_id.stdout == "",
              f"rc={bad_id.returncode} {bad_id.stdout!r}")

    if failures:
        print(f"FAIL read-geometry: {failures} arm(s) failed", file=sys.stderr)
        return 1
    print("PASS ctl-read-geometry: state-dir, handoff, derive-topic")
    return 0


if __name__ == "__main__":
    sys.exit(main())
