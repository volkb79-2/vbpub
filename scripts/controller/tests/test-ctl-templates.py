"""test-ctl-templates -- the wrapper template bridge (Step 7A, G8).

Exercises `scripts/controller/ctl-templates.py` against the packaged blocks AND the
`lib.sh` fallback helpers (`controller_rules_text`, `controller_yield_block_text`):

  * `rules <role> <workflow>` prints byte-identical text to the flat
    `scripts/controller/<name>.md` for implementer/review/series-reviewer;
  * `yield <run> <prime> <soft> <hard>` prints the flat yield block with its four
    placeholders rendered and no placeholder left;
  * a role/workflow outside the table, and usage errors, exit 2;
  * an absent agctl source exits 3 (the wrapper's cue to fall back);
  * the lib.sh helpers produce the SAME bytes through the helper as from the flat
    files, and when the helper or agctl source is absent (a copied kit with no
    `agctl/src` beside it) the helpers fall back to the flat files unchanged.

Run: python3 -I scripts/controller/tests/test-ctl-templates.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CONTROLLER = SCRIPT_DIR.parent
HELPER = Path(os.environ.get("CTL_TEMPLATES_SCRIPT") or (CONTROLLER / "ctl-templates.py"))
LIB = Path(os.environ.get("LIB_SCRIPT") or (CONTROLLER / "lib.sh"))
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


def run(args: list[str], helper: Path = HELPER, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    clean = {key: value for key, value in os.environ.items() if key != "AGCTL_SRC"}
    clean.update(env or {})
    return subprocess.run(
        [sys.executable, "-I", str(helper), *args],
        capture_output=True, text=True, env=clean,
    )


def main() -> int:
    rules_cases = {
        ("implementer", "implement"): "implementer-prompt-rules.md",
        ("reviewer", "review"): "review-prompt-rules.md",
        ("series-reviewer", "series-review"): "series-review-prompt-rules.md",
    }
    for (role, workflow), source in rules_cases.items():
        result = run(["rules", role, workflow])
        expected = (CONTROLLER / source).read_text(encoding="utf-8")
        check(f"rules-{role}-matches-flat", result.returncode == 0 and result.stdout == expected,
              f"rc={result.returncode} stderr={result.stderr[:200]}")

    yield_args = ["yield", "run-1", "/runs/run-1.prime.md", "220000", "252000"]
    result = run(yield_args)
    flat = (CONTROLLER / "implementer-yield-block.md").read_text(encoding="utf-8")
    for key, value in (("@E021_RUN@", "run-1"), ("@E021_PRIME@", "/runs/run-1.prime.md"),
                       ("@E021_SOFT@", "220000"), ("@E021_HARD@", "252000")):
        flat = flat.replace(key, value)
    check("yield-rendered-matches-flat", result.returncode == 0 and result.stdout == flat
          and "@E021_" not in result.stdout,
          f"rc={result.returncode} stderr={result.stderr[:200]}")

    for label, args in (
        ("unknown-role-refused", ["rules", "boss", "implement"]),
        ("unknown-workflow-refused", ["rules", "implementer", "dance"]),
        ("mismatched-pair-refused", ["rules", "reviewer", "implement"]),
        ("usage-refused", []),
        ("yield-wrong-arity-refused", ["yield", "only", "two"]),
    ):
        result = run(args)
        check(label, result.returncode == 2 and result.stderr.strip() != "", f"rc={result.returncode}")

    with tempfile.TemporaryDirectory(prefix="ctl-templates-test.") as scratch:
        # An agctl source that does not exist: exit 3, the fallback cue.
        missing = run(["rules", "implementer", "implement"], env={"AGCTL_SRC": f"{scratch}/absent"})
        check("absent-source-exits-3", missing.returncode == 3 and missing.stdout == "",
              f"rc={missing.returncode} out={missing.stdout[:80]!r}")

        # A copied kit with NO agctl/src beside it and no helper: the lib.sh fallback.
        kit = Path(scratch) / "kit"
        kit.mkdir()
        shutil.copy2(LIB, kit / "lib.sh")
        for source in rules_cases.values():
            shutil.copy2(CONTROLLER / source, kit / source)
        shutil.copy2(CONTROLLER / "implementer-yield-block.md", kit / "implementer-yield-block.md")
        script = (
            '. "$1/lib.sh"\n'
            'controller_rules_text "$1/review-prompt-rules.md" rt || exit 9\n'
            'controller_yield_block_text "$1/implementer-yield-block.md" r /r.prime.md 10 20 yb || exit 9\n'
            'printf "%s\\0%s" "$rt" "$yb"\n'
        )
        result = subprocess.run(["bash", "-c", script, "_", str(kit)], capture_output=True, text=True,
                                env={k: v for k, v in os.environ.items() if k != "AGCTL_SRC"})
        review = (CONTROLLER / "review-prompt-rules.md").read_text(encoding="utf-8")
        yield_flat = (CONTROLLER / "implementer-yield-block.md").read_text(encoding="utf-8")
        for key, value in (("@E021_RUN@", "r"), ("@E021_PRIME@", "/r.prime.md"),
                           ("@E021_SOFT@", "10"), ("@E021_HARD@", "20")):
            yield_flat = yield_flat.replace(key, value)
        parts = result.stdout.split("\0")
        check(
            "fallback-flat-text-exact",
            result.returncode == 0 and len(parts) == 2
            and parts[0] == review and parts[1] == yield_flat,
            f"rc={result.returncode} stderr={result.stderr[:200]}",
        )

        # A kit WITH the helper beside its lib.sh: the helpers produce the exact flat bytes
        # through the packaged templates too (AGCTL_SRC names the checkout's agctl source).
        helper_kit = Path(scratch) / "helper-kit"
        helper_kit.mkdir()
        shutil.copy2(LIB, helper_kit / "lib.sh")
        if HELPER is not None:
            shutil.copy2(HELPER, helper_kit / "ctl-templates.py")
        result = subprocess.run(
            ["bash", "-c", '. "$1/lib.sh"\n'
                         'controller_rules_text "$1/implementer-prompt-rules.md" rt || exit 9\n'
                         'controller_yield_block_text "$1/implementer-yield-block.md" r /r.prime.md 10 20 yb || exit 9\n'
                         'printf "%s\\0%s" "$rt" "$yb"\n', "_", str(helper_kit)],
            capture_output=True, text=True,
            env={**{k: v for k, v in os.environ.items() if k != "AGCTL_SRC"},
                 "AGCTL_SRC": str(CONTROLLER.parents[1] / "agctl" / "src")},
        )
        impl = (CONTROLLER / "implementer-prompt-rules.md").read_text(encoding="utf-8")
        yield_r = (CONTROLLER / "implementer-yield-block.md").read_text(encoding="utf-8")
        for key, value in (("@E021_RUN@", "r"), ("@E021_PRIME@", "/r.prime.md"),
                           ("@E021_SOFT@", "10"), ("@E021_HARD@", "20")):
            yield_r = yield_r.replace(key, value)
        parts = result.stdout.split("\0")
        check("checkout-helper-equals-flat",
              result.returncode == 0 and len(parts) == 2
              and parts[0] == impl and parts[1] == yield_r,
              f"rc={result.returncode} stderr={result.stderr[:200]}")

    print("FAIL" if failures else "PASS", f"ctl-templates: {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
