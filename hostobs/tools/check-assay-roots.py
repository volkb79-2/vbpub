#!/usr/bin/env python3
"""Refuse an assay declaration whose two coverage lanes judge different source roots.

`assay.toml` declares one crate-root list twice: `assay-r1` judges every executable line of its
declared targets (`mode = "whole_target"`), and `assay-r2` hands a commit's changed lines
(`mode = "changed_lines"`) to cargo-mutants. A root in one lane and not the other means the two
verdicts describe different trees -- coverage is judged where no mutation is, or mutation where
no coverage target lives -- so the lists are compared here, in both directions.

What each assertion kills (the `--self-test` mode applies exactly these mutations to its own
deep copy of the parsed declaration and asserts the rendered refusal text):

* `source_roots`, `assay-r2` missing a root `assay-r1` declares -- killed by removing
  `bins/probe/src` from `assay-r2`, the real drift this check exists for: the probe's own
  source was outside every changed-line root and no repository check noticed.
* `source_roots`, `assay-r1` missing a root `assay-r2` declares -- killed by removing
  `crates/model/src` from `assay-r1` (the other direction, so a one-way comparison cannot
  pass as an equality).
* every whole-target `judge.targets` entry inside one of that lane's roots -- killed by
  appending `crates/eval/src/lib.rs`, a real workspace source tree that is no declared root.
  A target outside every root is HOB-130's failure mode: assay refuses
  `ERROR/BAD_LANE_CONFIG` before the lane judges anything.
* every `*.rs` file under a whole-target lane's roots is one of that lane's `judge.targets`
  entries or is named in that lane's own entry of [`EXCLUDED_TARGETS`] -- killed by deleting
  `bins/probe/src/hostfacts.rs` from `assay-r1`'s targets. That file existed under a
  declared root and was declared nowhere, so the largest new module of the P-2 package
  was invisible to the lane (F2-1). A root equality is a lane-granularity invariant and
  cannot see this; a per-file check can, and the exclusion table is declared per lane rather
  than a heuristic, so nothing is skipped silently and a lane's excusals cannot bind another
  lane.
* one file is never, in one lane, both a target and an exclusion -- killed by appending an
  excluded file (`crates/client/src/lib.rs`) to `assay-r1`'s targets, which would judge the
  file that lane excuses.
* an exclusion names a file that exists -- killed by declaring
  `crates/eval/src/missing.rs` in `assay-r1`'s exclusions, an excuse that excuses nothing
  because there is nothing there (and a stale entry a later reader would trust).

Both of those refusals were added after `--self-test` was written and had no case of their
own, so deleting either loop left every lane green; the table below is the list the
self-test must keep complete.

Which files a root covers, not where it is listed, is what the two modes share, so order is not
compared. Run `python3 -I tools/check-assay-roots.py` (silent on success, exit 0; 1 = drift or a
self-test mutation accepted; 2 = a declaration or a file this check cannot read) or add
`--self-test` to prove every assertion still refuses (also silent on success).
"""

from __future__ import annotations

import copy
import sys
import tomllib
from pathlib import Path, PurePosixPath

WHOLE_TARGET_MODE = "whole_target"
R1 = "assay-r1"
R2 = "assay-r2"

#: The `*.rs` files, per whole-target lane, that the lane deliberately does not declare in its
#: `judge.targets`, each with the reason a reader can check. This is a DECLARED table, never a
#: heuristic: a file the walk finds and that lane's table does not name is a refusal, so a new
#: module cannot ship unjudged. It is keyed by lane so one lane's excusals bind only that lane:
#: a whole-target lane with no entry here excuses nothing and must declare every file under
#: its roots. For `assay-r1`, the first five entries are the reasoning `assay.toml` already
#: records (module declarations, re-exports and `//!` documentation only: cargo-llvm-cov emits
#: no `SF:` record for them, and assay refuses a declared target with no artifact entry rather
#: than excusing it). The sixth is HOB-130's recorded decision: `crates/act/src/lib.rs` carries
#: `package_name`, so its line IS in the artifact, and it is still not a target of this lane.
EXCLUDED_TARGETS: dict[str, dict[str, str]] = {
    R1: {
        "crates/client/src/lib.rs": (
            "module declarations, re-exports and `//!` documentation only; no `SF:` record"
        ),
        "crates/model/src/lib.rs": (
            "module declarations, re-exports and `//!` documentation only; no `SF:` record"
        ),
        "crates/proto/src/lib.rs": (
            "module declarations, re-exports and `//!` documentation only; no `SF:` record"
        ),
        "crates/serve/src/lib.rs": (
            "module declarations, re-exports and `//!` documentation only; no `SF:` record"
        ),
        "crates/store/src/lib.rs": (
            "module declarations, re-exports and `//!` documentation only; no `SF:` record"
        ),
        "crates/act/src/lib.rs": (
            "carries `package_name`, recorded in the artifact; HOB-130 added the `crates/act/src` "
            "source root and left the target decision where it was (assay.toml's comment)"
        ),
        "crates/serve/src/test_json.rs": (
            "test-only module (`#[cfg(test)] pub(crate)` in `lib.rs`): a JSON reader for two test "
            "modules, so it is exercised by the lane rather than judged for coverage -- the same "
            "decision assay.toml records for the two integration test files"
        ),
    },
}


class ConfigError(RuntimeError):
    """The declaration is not shaped the way this check reads it."""


class SelfTestFailure(RuntimeError):
    """The check accepted a mutation that it must refuse."""


def assay_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assay.toml"


def project_root() -> Path:
    """The project directory `assay.toml` and the roots it names live in."""
    return assay_path().parent


def files_under(root: str) -> list[str]:
    """Every `*.rs` file under `root`, project-relative, in one order.

    A recursive walk, not a direct listing: a module in `src/<dir>/<file>.rs` is a `*.rs` file
    the lane's roots cover, so it must be a target or be excluded just like a top-level one.
    """
    base = project_root() / root
    if not base.is_dir():
        raise ConfigError(f"source root {root!r} is not a directory: {base}")
    prefix = len(project_root().parts)
    return [
        "/".join(path.parts[prefix:])
        for path in sorted(base.rglob("*.rs"))
    ]


def load(path: Path) -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def lane_judge(data: dict, lane: str) -> dict:
    try:
        judge = data["lanes"][lane]["judge"]
    except KeyError as exc:
        raise ConfigError(f"{lane}: no [lanes.{lane}.judge] table") from exc
    if not isinstance(judge, dict):
        raise ConfigError(f"{lane}: [lanes.{lane}.judge] is not a table")
    return judge


def source_roots(data: dict, lane: str) -> list[str]:
    roots = lane_judge(data, lane).get("source_roots")
    if not isinstance(roots, list) or not all(isinstance(root, str) for root in roots):
        raise ConfigError(f"{lane}: judge.source_roots is not a list of strings")
    return roots


def judge_targets(data: dict, lane: str) -> list[str]:
    targets = lane_judge(data, lane).get("targets")
    if not isinstance(targets, list) or not all(isinstance(target, str) for target in targets):
        raise ConfigError(f"{lane}: judge.targets is not a list of strings")
    return targets


def whole_target_lanes(data: dict) -> list[str]:
    lanes = data.get("lanes")
    if not isinstance(lanes, dict):
        raise ConfigError("no [lanes] table")
    found = [
        name
        for name, lane in lanes.items()
        if isinstance(lane, dict)
        and isinstance(lane.get("judge"), dict)
        and lane["judge"].get("mode") == WHOLE_TARGET_MODE
    ]
    if not found:
        raise ConfigError(f"no lane declares mode = {WHOLE_TARGET_MODE!r}")
    return found


def under(target: str, root: str) -> bool:
    target_path = PurePosixPath(target)
    root_path = PurePosixPath(root)
    return target_path == root_path or root_path in target_path.parents


def check(data: dict, exclusions: dict[str, str] | None = None) -> list[str]:
    """Return every refusal. An empty list is the pass, and the pass says nothing.

    `exclusions` is the per-lane table to compare against, defaulting to [`EXCLUDED_TARGETS`].
    A whole-target lane with no entry in it excuses nothing. The `--self-test` passes its own
    copy so it can prove the stale-exclusion refusal without editing the declaration it sits in.
    """
    excluded_by_lane = EXCLUDED_TARGETS if exclusions is None else exclusions
    r1_roots = source_roots(data, R1)
    r2_roots = source_roots(data, R2)
    problems: list[str] = []
    comparisons = ((R2, R1, r2_roots, r1_roots), (R1, R2, r1_roots, r2_roots))
    for lane, other, roots, other_roots in comparisons:
        for root in sorted(set(other_roots) - set(roots)):
            problems.append(
                f"{lane}: source root {root!r} is missing; {other} declares it "
                "(the two lanes must judge the same roots)"
            )
    for lane in whole_target_lanes(data):
        roots = source_roots(data, lane)
        targets = judge_targets(data, lane)
        # This lane's own excusals only: another lane's table cannot excuse a file here.
        excluded = excluded_by_lane.get(lane, {})
        for target in targets:
            if not any(under(target, root) for root in roots):
                problems.append(
                    f"{lane}: judge.targets entry {target!r} is not under any declared source root"
                )
        # A declared target and a declared exclusion cannot describe one file: the exclusion
        # would be a stale entry, and the lane would judge the file it claims to leave out.
        for target in sorted(set(targets) & set(excluded)):
            problems.append(
                f"{lane}: {target!r} is a judge.targets entry AND a declared exclusion"
            )
        for root in roots:
            for file in files_under(root):
                if file in targets or file in excluded:
                    continue
                problems.append(
                    f"{lane}: {file} exists under a declared source root but is in no "
                    "judge.targets entry and in no declared exclusion"
                )
    for lane, excluded in sorted(excluded_by_lane.items()):
        for file in sorted(excluded):
            if not (project_root() / file).is_file():
                problems.append(
                    f"{lane}: declared exclusion {file} does not exist; the list is stale "
                    "and excuses nothing"
                )
    return problems


def self_test(data: dict) -> None:
    """Prove the comparisons fail, on a deep copy, with the text a reader needs."""
    baseline = check(data)
    if baseline:
        raise SelfTestFailure(
            "the real declaration is already refused: " + "; ".join(baseline)
        )

    def expect(
        label: str,
        mutate,
        expected: str,
        exclusions: dict[str, dict[str, str]] | None = None,
    ) -> None:
        case = copy.deepcopy(data)
        try:
            mutate(case)
        except (KeyError, TypeError, ValueError) as exc:
            raise SelfTestFailure(f"{label}: cannot apply the mutation: {exc}") from exc
        refused = check(case, exclusions)
        if not refused:
            raise SelfTestFailure(f"{label}: the check accepted the mutated declaration")
        if expected not in refused:
            raise SelfTestFailure(
                f"{label}: refused without the expected text {expected!r}: "
                + "; ".join(refused)
            )

    def drop_root(lane: str, root: str):
        def mutate(case: dict) -> None:
            case["lanes"][lane]["judge"]["source_roots"].remove(root)

        return mutate

    def add_target(lane: str, target: str):
        def mutate(case: dict) -> None:
            case["lanes"][lane]["judge"]["targets"].append(target)

        return mutate

    def drop_target(lane: str, target: str):
        def mutate(case: dict) -> None:
            case["lanes"][lane]["judge"]["targets"].remove(target)

        return mutate

    expect(
        "a root removed from assay-r2",
        drop_root(R2, "bins/probe/src"),
        f"{R2}: source root 'bins/probe/src' is missing; {R1} declares it "
        "(the two lanes must judge the same roots)",
    )
    expect(
        "a root removed from assay-r1",
        drop_root(R1, "crates/model/src"),
        f"{R1}: source root 'crates/model/src' is missing; {R2} declares it "
        "(the two lanes must judge the same roots)",
    )
    expect(
        "a target outside every root",
        add_target(R1, "crates/eval/src/lib.rs"),
        f"{R1}: judge.targets entry 'crates/eval/src/lib.rs' is not under any declared source root",
    )
    # The sibling mutation: the file still exists under a root that is still declared, and it is
    # declared nowhere. That is F2-1's exact shape, and the check must name the lane and the file.
    expect(
        "a file under a root that is no target",
        drop_target(R1, "bins/probe/src/hostfacts.rs"),
        f"{R1}: bins/probe/src/hostfacts.rs exists under a declared source root but is in no "
        "judge.targets entry and in no declared exclusion",
    )
    # The two refusals the P-2 package added: one file cannot be judged and excused at once,
    # and an excuse for a file that is not there excuses nothing.
    expect(
        "a target that is also a declared exclusion",
        add_target(R1, "crates/client/src/lib.rs"),
        f"{R1}: 'crates/client/src/lib.rs' is a judge.targets entry AND a declared exclusion",
    )
    expect(
        "an exclusion that names no file",
        lambda _case: None,
        f"{R1}: declared exclusion crates/eval/src/missing.rs does not exist; the list is "
        "stale and excuses nothing",
        exclusions={
            **EXCLUDED_TARGETS,
            R1: {**EXCLUDED_TARGETS[R1], "crates/eval/src/missing.rs": "stale entry"},
        },
    )
    # The table is keyed per lane, so one lane's excusals cannot silence another: a path this
    # lane's own table does not name is still refused, however many other lanes excuse it.
    # Pooling every lane's entries into one set would pass this mutation silently.
    expect(
        "an exclusion declared only for another lane",
        lambda _case: None,
        f"{R1}: crates/client/src/lib.rs exists under a declared source root but is in no "
        "judge.targets entry and in no declared exclusion",
        exclusions={R1: {}, "assay-r9": EXCLUDED_TARGETS[R1]},
    )


def main(argv: list[str]) -> int:
    if argv not in ([], ["--self-test"]):
        print("usage: check-assay-roots.py [--self-test]", file=sys.stderr)
        return 2
    try:
        data = load(assay_path())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"check-assay-roots: cannot read {assay_path()}: {exc}", file=sys.stderr)
        return 2
    if argv == ["--self-test"]:
        try:
            self_test(data)
        except (ConfigError, SelfTestFailure) as exc:
            print(f"check-assay-roots: FAIL: {exc}", file=sys.stderr)
            return 1
        return 0
    try:
        problems = check(data)
    except (ConfigError, OSError) as exc:
        print(f"check-assay-roots: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"check-assay-roots: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
