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

Which files a root covers, not where it is listed, is what the two modes share, so order is not
compared. Run `python3 -I tools/check-assay-roots.py` (silent on success, exit 0; 1 = drift or a
self-test mutation accepted; 2 = a declaration this check cannot read) or add `--self-test` to
prove every assertion still refuses (also silent on success).
"""

from __future__ import annotations

import copy
import sys
import tomllib
from pathlib import Path, PurePosixPath

WHOLE_TARGET_MODE = "whole_target"
R1 = "assay-r1"
R2 = "assay-r2"


class ConfigError(RuntimeError):
    """The declaration is not shaped the way this check reads it."""


class SelfTestFailure(RuntimeError):
    """The check accepted a mutation that it must refuse."""


def assay_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assay.toml"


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


def check(data: dict) -> list[str]:
    """Return every refusal. An empty list is the pass, and the pass says nothing."""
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
        for target in judge_targets(data, lane):
            if not any(under(target, root) for root in roots):
                problems.append(
                    f"{lane}: judge.targets entry {target!r} is not under any declared source root"
                )
    return problems


def self_test(data: dict) -> None:
    """Prove the comparisons fail, on a deep copy, with the text a reader needs."""
    baseline = check(data)
    if baseline:
        raise SelfTestFailure(
            "the real declaration is already refused: " + "; ".join(baseline)
        )

    def expect(label: str, mutate, expected: str) -> None:
        case = copy.deepcopy(data)
        try:
            mutate(case)
        except (KeyError, TypeError, ValueError) as exc:
            raise SelfTestFailure(f"{label}: cannot apply the mutation: {exc}") from exc
        refused = check(case)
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
    except ConfigError as exc:
        print(f"check-assay-roots: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"check-assay-roots: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
